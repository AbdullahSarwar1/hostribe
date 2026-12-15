from decimal import Decimal

from django import forms
from django.db import transaction

from accounts.models import User

from .models import Expense, Group, Invitation, Settlement, Split
from .services import balances, equal_shares, money


def active_members(group):
    return User.objects.filter(memberships__group=group, memberships__left_at=None).order_by("name")


class GroupForm(forms.ModelForm):
    class Meta:
        model = Group
        fields = ["name"]


class InviteForm(forms.Form):
    email = forms.EmailField()

    def __init__(self, group, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.group = group

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if active_members(self.group).filter(email=email).exists():
            raise forms.ValidationError("This user is already a member of this group.")
        if self.group.invitations.filter(email=email, status=Invitation.Status.PENDING).exists():
            raise forms.ValidationError("An invitation is already pending for this email.")
        return email


class SettlementForm(forms.ModelForm):
    payer = forms.ModelChoiceField(queryset=None, empty_label=None)
    payee = forms.ModelChoiceField(queryset=None, empty_label=None)

    class Meta:
        model = Settlement
        fields = ["payer", "payee", "amount", "notes"]

    def __init__(self, group, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.group = group
        self.instance.group = group
        self.fields["payer"].queryset = self.fields["payee"].queryset = active_members(group)

    def clean(self):
        data = super().clean()
        if data.get("payer") and data.get("payer") == data.get("payee"):
            raise forms.ValidationError("Payer and payee cannot be the same member.")
        payer, payee, amount = data.get("payer"), data.get("payee"), data.get("amount")
        if payer and payee and amount:
            net = {row["user"]: row["net"] for row in balances(self.group)}
            if net[payer] >= 0:
                raise forms.ValidationError(f"{payer.name} does not owe anything.")
            if net[payee] <= 0:
                raise forms.ValidationError(f"{payee.name} is not owed anything.")
            limit = min(-net[payer], net[payee])
            if amount > limit:
                raise forms.ValidationError(f"The most {payer.name} can pay {payee.name} is {money(limit)}.")
        return data


class ExpenseForm(forms.ModelForm):
    paid_by = forms.ModelChoiceField(queryset=None, empty_label=None)

    class Meta:
        model = Expense
        fields = ["description", "amount", "date", "paid_by", "split_type"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "split_type": forms.RadioSelect,
        }

    def __init__(self, group, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.group = group
        self.members = list(active_members(group))
        self.fields["paid_by"].queryset = active_members(group)
        current = dict(self.instance.splits.values_list("user_id", "amount")) if self.instance.pk else {}
        for member in self.members:
            self.fields[f"use_{member.pk}"] = forms.BooleanField(
                required=False,
                label=member.name,
                initial=member.pk in current if current else True,
            )
            self.fields[f"share_{member.pk}"] = forms.DecimalField(
                required=False,
                label=f"Amount for {member.name}",
                min_value=Decimal("0.01"),
                max_digits=12,
                decimal_places=2,
                initial=current.get(member.pk),
            )

    def rows(self):
        return [(self[f"use_{m.pk}"], self[f"share_{m.pk}"]) for m in self.members]

    def clean(self):
        data = super().clean()
        amount = data.get("amount")
        chosen = [m for m in self.members if data.get(f"use_{m.pk}")]
        if not chosen:
            raise forms.ValidationError("Select at least one member for the split.")
        if amount is None or self.errors:
            return data
        if data.get("split_type") == Expense.SplitType.EQUAL:
            shares = equal_shares(amount, len(chosen))
        else:
            shares = [data.get(f"share_{m.pk}") for m in chosen]
            if None in shares or sum(shares) != amount:
                raise forms.ValidationError("Exact amounts must add up to the total expense amount.")
        if min(shares) <= 0:
            raise forms.ValidationError("Amount is too small to split between the selected members.")
        self.shares = list(zip(chosen, shares))
        return data

    @transaction.atomic
    def save(self):
        expense = super().save()
        expense.splits.all().delete()
        Split.objects.bulk_create(Split(expense=expense, user=user, amount=share) for user, share in self.shares)
        return expense
