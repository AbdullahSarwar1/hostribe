import csv

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .fairness import PROMPT_LIMIT, AgentError, record, report
from .forms import ExpenseForm, GroupForm, InviteForm, SettlementForm
from .models import Expense, Group, Invitation, Membership, Settlement
from .services import balances, log, money, net_balance, suggested_settlements

LOCKED = "This {} includes someone who has left the group, so it is locked."


def member_group(user, pk):
    return get_object_or_404(Group, pk=pk, memberships__user=user, memberships__left_at=None)


def form_page(request, form, title, button, back):
    return render(request, "form.html", {"form": form, "title": title, "button": button, "back": back})


def landing(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "landing.html")


@login_required
def dashboard(request):
    groups = list(
        Group.objects.filter(memberships__user=request.user, memberships__left_at=None).order_by("-created_at")
    )
    owe = owed = 0
    for group in groups:
        group.net = net_balance(group, request.user)
        group.member_count = group.memberships.filter(left_at=None).count()
        if group.net < 0:
            owe -= group.net
        else:
            owed += group.net
    invitations = Invitation.objects.filter(
        email=request.user.email, status=Invitation.Status.PENDING
    ).select_related("group", "inviter")
    context = {"groups": groups, "owe": owe, "owed": owed, "net": owed - owe, "invitations": invitations}
    return render(request, "dashboard.html", context)


@login_required
def group_create(request):
    form = GroupForm(request.POST or None)
    if form.is_valid():
        with transaction.atomic():
            form.instance.created_by = request.user
            group = form.save()
            Membership.objects.create(group=group, user=request.user)
            log(group, request.user, "created the group")
        messages.success(request, "Group created.")
        return redirect("group", group.pk)
    return form_page(request, form, "New group", "Create group", "/dashboard/")


@login_required
def group_detail(request, pk):
    group = member_group(request.user, pk)
    rows = balances(group)
    context = {
        "group": group,
        "members": [m.user for m in group.memberships.filter(left_at=None).select_related("user")],
        "expenses": group.expenses.select_related("paid_by").prefetch_related("splits__user"),
        "balances": rows,
        "settlements": suggested_settlements(rows),
        "total": group.expenses.aggregate(total=Sum("amount"))["total"] or 0,
        "net": net_balance(group, request.user),
    }
    return render(request, "group.html", context)


@login_required
def payment_history(request, pk):
    group = member_group(request.user, pk)
    payments = group.settlements.select_related("payer", "payee").order_by("-id")
    return render(request, "payments.html", {"group": group, "payments": payments})


@login_required
def activity_log(request, pk):
    group = member_group(request.user, pk)
    activities = group.activities.select_related("user")[:50]
    return render(request, "activity.html", {"group": group, "activities": activities})


@login_required
def group_invite(request, pk):
    group = member_group(request.user, pk)
    form = InviteForm(group, request.POST or None)
    if form.is_valid():
        Invitation.objects.create(group=group, inviter=request.user, email=form.cleaned_data["email"])
        log(group, request.user, f"invited {form.cleaned_data['email']}")
        messages.success(request, f"Invitation created for {form.cleaned_data['email']}.")
        return redirect("group", pk)
    return form_page(request, form, f"Invite to {group}", "Send invitation", f"/groups/{pk}/")


@login_required
@require_POST
def group_leave(request, pk):
    group = member_group(request.user, pk)
    net = net_balance(group, request.user)
    if net:
        direction = "you owe" if net < 0 else "you are owed"
        messages.error(request, f"Cannot leave yet: {direction} {abs(net)}. Settle up first.")
        return redirect("group", pk)
    with transaction.atomic():
        group.memberships.filter(user=request.user).update(left_at=timezone.now())
        log(group, request.user, "left the group")
        if not group.memberships.filter(left_at=None).exists():
            group.invitations.filter(status=Invitation.Status.PENDING).update(status=Invitation.Status.IGNORED)
    messages.success(request, "You have left the group.")
    return redirect("dashboard")


@login_required
@require_POST
def invite_respond(request, pk, action):
    with transaction.atomic():
        invitation = get_object_or_404(
            Invitation.objects.select_for_update(),
            pk=pk,
            email=request.user.email,
            status=Invitation.Status.PENDING,
        )
        if action == "accept":
            Membership.objects.update_or_create(
                group=invitation.group, user=request.user, defaults={"left_at": None}
            )
            invitation.status = Invitation.Status.ACCEPTED
            log(invitation.group, request.user, "joined the group")
        else:
            invitation.status = Invitation.Status.IGNORED
        invitation.save()
    if action == "accept":
        messages.success(request, "Invitation accepted.")
        return redirect("group", invitation.group_id)
    messages.success(request, "Invitation dismissed.")
    return redirect("dashboard")


def involves_former_member(expense):
    former = set(expense.group.memberships.exclude(left_at=None).values_list("user_id", flat=True))
    involved = {expense.paid_by_id, *expense.splits.values_list("user_id", flat=True)}
    return bool(former & involved)


def edit_expense(request, group, expense, title):
    initial = None if expense else {"paid_by": request.user}
    form = ExpenseForm(group, request.POST or None, instance=expense, initial=initial)
    if form.is_valid():
        saved = form.save()
        verb = "edited" if expense else "added"
        log(group, request.user, f"{verb} expense {saved.description} ({money(saved.amount)})")
        messages.success(request, "Expense saved.")
        return redirect("group", group.pk)
    return render(request, "expense.html", {"form": form, "group": group, "title": title})


def editable_expense(user, pk):
    expense = get_object_or_404(Expense, pk=pk)
    member_group(user, expense.group_id)
    return expense


@login_required
def expense_create(request, pk):
    return edit_expense(request, member_group(request.user, pk), None, "Add expense")


@login_required
def expense_update(request, pk):
    expense = editable_expense(request.user, pk)
    if involves_former_member(expense):
        messages.error(request, LOCKED.format("expense"))
        return redirect("group", expense.group_id)
    return edit_expense(request, expense.group, expense, "Edit expense")


@login_required
@require_POST
def expense_delete(request, pk):
    expense = editable_expense(request.user, pk)
    if involves_former_member(expense):
        messages.error(request, LOCKED.format("expense"))
    else:
        log(expense.group, request.user, f"deleted expense {expense.description} ({money(expense.amount)})")
        expense.delete()
        messages.success(request, "Expense deleted.")
    return redirect("group", expense.group_id)


@login_required
def settle(request, pk):
    group = member_group(request.user, pk)
    initial = {"payer": request.user.pk}
    initial.update({key: request.GET[key] for key in ("payer", "payee", "amount") if request.GET.get(key)})
    form = SettlementForm(group, request.POST or None, initial=initial)
    if form.is_valid():
        payment = form.save()
        log(group, request.user, f"recorded {money(payment.amount)} paid by {payment.payer.name} to {payment.payee.name}")
        messages.success(request, "Payment recorded.")
        return redirect("group", pk)
    return form_page(request, form, "Record payment", "Record", f"/groups/{pk}/")


@login_required
@require_POST
def payment_delete(request, pk):
    payment = get_object_or_404(Settlement, pk=pk)
    group = member_group(request.user, payment.group_id)
    if group.memberships.filter(user__in=[payment.payer, payment.payee]).exclude(left_at=None).exists():
        messages.error(request, LOCKED.format("payment"))
    else:
        text = f"deleted the payment of {money(payment.amount)} from {payment.payer.name} to {payment.payee.name}"
        log(group, request.user, text)
        payment.delete()
        messages.success(request, "Payment deleted.")
    return redirect("payments", group.pk)


def safe_cell(value):
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


@login_required
def group_export(request, pk):
    group = member_group(request.user, pk)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="group_{group.pk}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Date", "Type", "Description", "Paid by", "Shared with or paid to", "Amount"])
    for expense in group.expenses.select_related("paid_by").prefetch_related("splits__user"):
        shares = "; ".join(f"{split.user.name}: {split.amount}" for split in expense.splits.all())
        row = ["Expense", expense.description, expense.paid_by.name, shares]
        writer.writerow([expense.date.strftime("%d %b %Y"), *map(safe_cell, row), expense.amount])
    for payment in group.settlements.select_related("payer", "payee").order_by("-id"):
        row = ["Payment", payment.notes, payment.payer.name, payment.payee.name]
        date = timezone.localtime(payment.created_at).strftime("%d %b %Y")
        writer.writerow([date, *map(safe_cell, row), payment.amount])
    return response


@login_required
def fairness(request, pk):
    group = member_group(request.user, pk)
    note = ""
    if request.method == "POST":
        note = request.POST.get("note", "")
        try:
            added = record(group, request.user, note)
        except AgentError as error:
            messages.error(request, str(error))
        else:
            for chore in added:
                log(group, request.user, f"added work for {chore.user.name}: {chore.title} ({chore.effort} points)")
            summary = ", ".join(f"{c.user.name}: {c.title} +{c.effort}" for c in added)
            messages.success(request, summary)
            return redirect("fairness", pk)
    return render(request, "fairness.html", {"group": group, "rows": report(group), "note": note[:PROMPT_LIMIT]})
