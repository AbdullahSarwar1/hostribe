import json
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .fairness import report
from .models import Group, Invitation, Membership
from .services import equal_shares, net_balance


@override_settings(GEMINI_API_KEY="")
class ExpenseFlowTests(TestCase):
    def setUp(self):
        self.ali = User.objects.create_user("ali@example.com", "secret123", name="Ali")
        self.sara = User.objects.create_user("sara@example.com", "secret123", name="Sara")
        self.group = Group.objects.create(name="Trip", created_by=self.ali)
        Membership.objects.create(group=self.group, user=self.ali)
        self.client.force_login(self.ali)

    def join(self):
        Membership.objects.create(group=self.group, user=self.sara)

    def add_expense(self, amount, split_type="equal", **extra):
        data = {
            "description": "Hotel",
            "amount": amount,
            "date": "2026-01-01",
            "paid_by": self.ali.pk,
            "split_type": split_type,
            f"use_{self.ali.pk}": "on",
            f"use_{self.sara.pk}": "on",
            **extra,
        }
        return self.client.post(reverse("expense_create", args=[self.group.pk]), data)

    def test_equal_shares_keep_the_total(self):
        self.assertEqual(sum(equal_shares(Decimal("100.00"), 3)), Decimal("100.00"))

    def test_expense_then_settlement_clears_balance(self):
        self.join()
        self.add_expense("100.00")
        self.assertEqual(net_balance(self.group, self.sara), Decimal("-50.00"))
        self.client.post(
            reverse("settle", args=[self.group.pk]),
            {"payer": self.sara.pk, "payee": self.ali.pk, "amount": "50.00"},
        )
        self.assertEqual(net_balance(self.group, self.sara), 0)

    def test_exact_split_must_match_total(self):
        self.join()
        response = self.add_expense(
            "100.00", "exact", **{f"share_{self.ali.pk}": "10", f"share_{self.sara.pk}": "20"}
        )
        self.assertContains(response, "must add up")
        self.assertEqual(self.group.expenses.count(), 0)

    def test_cannot_leave_with_open_balance(self):
        self.join()
        self.add_expense("100.00")
        self.client.post(reverse("group_leave", args=[self.group.pk]))
        self.assertIsNone(self.group.memberships.get(user=self.ali).left_at)

    def test_invitation_accept_adds_member(self):
        self.client.post(reverse("group_invite", args=[self.group.pk]), {"email": "sara@example.com"})
        self.client.force_login(self.sara)
        invitation = Invitation.objects.get()
        self.client.post(reverse("invite_respond", args=[invitation.pk, "accept"]))
        self.assertTrue(self.group.memberships.filter(user=self.sara, left_at=None).exists())

    def test_outsider_cannot_open_group(self):
        self.client.force_login(self.sara)
        response = self.client.get(reverse("group", args=[self.group.pk]))
        self.assertEqual(response.status_code, 404)

    def test_password_reset_link_works(self):
        self.client.logout()
        self.client.post(reverse("password_reset"), {"email": "ali@example.com"})
        link = next(word for word in mail.outbox[0].body.split() if "/reset/" in word)
        response = self.client.get(link, follow=True)
        self.client.post(response.redirect_chain[-1][0], {"new_password1": "changed123", "new_password2": "changed123"})
        self.assertTrue(self.client.login(username="ali@example.com", password="changed123"))

    def test_pages_render(self):
        self.join()
        self.add_expense("100.00")
        expense = self.group.expenses.get()
        pages = [
            reverse("dashboard"),
            reverse("profile"),
            reverse("group_create"),
            reverse("group", args=[self.group.pk]),
            reverse("group_invite", args=[self.group.pk]),
            reverse("settle", args=[self.group.pk]),
            reverse("payments", args=[self.group.pk]),
            reverse("activity", args=[self.group.pk]),
            reverse("fairness", args=[self.group.pk]),
            reverse("expense_update", args=[expense.pk]),
            "/admin/login/",
        ]
        for page in pages:
            self.assertEqual(self.client.get(page, follow=True).status_code, 200, page)

    def pay(self, amount):
        data = {"payer": self.sara.pk, "payee": self.ali.pk, "amount": amount}
        return self.client.post(reverse("settle", args=[self.group.pk]), data)

    def test_email_is_stored_in_lowercase(self):
        user = User.objects.create(email="Zed@Example.com", name="Zed")
        self.assertEqual(user.email, "zed@example.com")

    def test_abandoned_group_cannot_be_joined(self):
        self.client.post(reverse("group_invite", args=[self.group.pk]), {"email": "sara@example.com"})
        self.client.post(reverse("group_leave", args=[self.group.pk]))
        self.client.force_login(self.sara)
        response = self.client.post(reverse("invite_respond", args=[Invitation.objects.get().pk, "accept"]))
        self.assertEqual(response.status_code, 404)

    def test_overpayment_is_rejected(self):
        self.join()
        self.add_expense("100.00")
        self.assertContains(self.pay("50.01"), "can pay")
        self.assertEqual(self.group.settlements.count(), 0)

    def test_payment_can_be_deleted(self):
        self.join()
        self.add_expense("100.00")
        self.pay("50.00")
        self.client.post(reverse("payment_delete", args=[self.group.settlements.get().pk]))
        self.assertEqual(net_balance(self.group, self.sara), Decimal("-50.00"))

    def test_activity_is_shown(self):
        self.join()
        self.add_expense("100.00")
        response = self.client.get(reverse("activity", args=[self.group.pk]))
        self.assertContains(response, "added expense Hotel (100.00)")

    def test_csv_export_is_safe_and_private(self):
        self.join()
        self.add_expense("100.00", description="=1+1")
        response = self.client.get(reverse("group_export", args=[self.group.pk]))
        self.assertIn("'=1+1", response.content.decode("utf-8-sig"))
        self.client.force_login(User.objects.create_user("out@example.com", "secret123", name="Out"))
        response = self.client.get(reverse("group_export", args=[self.group.pk]))
        self.assertEqual(response.status_code, 404)

    def prompt(self, note, entries=()):
        cache.clear()
        reply = {"candidates": [{"content": {"parts": [{"text": json.dumps({"entries": list(entries)})}]}}]}
        with patch("expenses.fairness.urlopen", return_value=BytesIO(json.dumps(reply).encode())) as call:
            self.client.post(reverse("fairness", args=[self.group.pk]), {"note": note})
        return call

    def points(self):
        return list(self.group.chores.order_by("id").values_list("user__name", "effort"))

    @override_settings(GEMINI_API_KEY="test")
    def test_prompt_updates_graph(self):
        self.join()
        self.client.force_login(self.ali)
        self.prompt("Sara cooked", [{"member": self.sara.pk, "title": "Cooked dinner", "points": 5}])
        self.assertEqual(self.points(), [("Sara", 5)])
        self.assertEqual(report(self.group)[0]["share"], 100)

    @override_settings(GEMINI_API_KEY="test")
    def test_guardrails_limit_what_ai_can_save(self):
        self.join()
        self.client.force_login(self.ali)
        me = self.ali.pk
        bad = [{"member": 999, "title": "Mop", "points": 5}, {"member": me, "title": "", "points": 5},
               {"member": me, "title": "Mop", "points": "lots"}, {"member": me, "title": "Rest", "points": 0}, "junk"]
        self.prompt("x", bad)
        self.assertEqual(self.points(), [])
        self.prompt("x", [{"member": me, "title": "Mop", "points": 7}])
        self.prompt("x", [{"member": me, "title": "mop", "points": 5}])
        self.assertEqual(self.points(), [("Ali", 7)])

    @override_settings(GEMINI_API_KEY="test")
    def test_long_note_and_daily_limit_never_reach_ai(self):
        self.client.force_login(self.ali)
        self.prompt("x" * 301).assert_not_called()
        cache.set(f"prompts:{self.group.pk}:{self.ali.pk}:{timezone.localdate()}", 20)
        with patch("expenses.fairness.urlopen") as call:
            self.client.post(reverse("fairness", args=[self.group.pk]), {"note": "cooked"})
        call.assert_not_called()

    @override_settings(GEMINI_API_KEY="test")
    def test_ai_failure_saves_nothing(self):
        cache.clear()
        self.client.force_login(self.ali)
        url = reverse("fairness", args=[self.group.pk])
        with patch("expenses.fairness.urlopen", side_effect=OSError), self.assertLogs("expenses.fairness"):
            response = self.client.post(url, {"note": "cooked"}, follow=True)
        self.assertContains(response, "could not read")
        self.assertEqual(self.points(), [])
