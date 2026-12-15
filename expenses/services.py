from decimal import ROUND_DOWN, Decimal

from django.db.models import Sum
from django.utils.formats import number_format

CENT = Decimal("0.01")


def money(amount):
    return number_format(amount, 2, force_grouping=True)


def log(group, user, text):
    group.activities.create(user=user, text=text[:400])


def equal_shares(amount, count):
    base = (amount / count).quantize(CENT, rounding=ROUND_DOWN)
    shares = [base] * count
    shares[0] += amount - base * count
    return shares


def totals(queryset, key):
    rows = queryset.values(key).annotate(total=Sum("amount")).order_by()
    return {row[key]: row["total"].quantize(CENT) for row in rows}


def balances(group):
    from .models import Split

    paid = totals(group.expenses.all(), "paid_by")
    share = totals(Split.objects.filter(expense__group=group), "user")
    sent = totals(group.settlements.all(), "payer")
    received = totals(group.settlements.all(), "payee")
    zero = Decimal("0.00")
    result = []
    for membership in group.memberships.select_related("user").order_by("user__name"):
        uid = membership.user_id
        row = {
            "user": membership.user,
            "paid": paid.get(uid, zero),
            "share": share.get(uid, zero),
        }
        row["net"] = row["paid"] - row["share"] + sent.get(uid, zero) - received.get(uid, zero)
        result.append(row)
    return result


def net_balance(group, user):
    return next((row["net"] for row in balances(group) if row["user"] == user), Decimal("0.00"))


def suggested_settlements(rows):
    debtors = [[-r["net"], r["user"]] for r in rows if r["net"] < 0]
    creditors = [[r["net"], r["user"]] for r in rows if r["net"] > 0]
    debtors.sort(key=lambda d: d[0], reverse=True)
    creditors.sort(key=lambda c: c[0], reverse=True)
    result = []
    while debtors and creditors:
        amount = min(debtors[0][0], creditors[0][0])
        result.append({"payer": debtors[0][1], "payee": creditors[0][1], "amount": amount})
        debtors[0][0] -= amount
        creditors[0][0] -= amount
        if not debtors[0][0]:
            debtors.pop(0)
        if not creditors[0][0]:
            creditors.pop(0)
    return result
