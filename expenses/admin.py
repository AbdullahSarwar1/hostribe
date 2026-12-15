from django.contrib import admin

from .models import Activity, Chore, Expense, Group, Invitation, Membership, Settlement, Split


class SplitInline(admin.TabularInline):
    model = Split
    extra = 0


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ["description", "group", "paid_by", "amount", "date"]
    inlines = [SplitInline]


admin.site.register([Group, Membership, Invitation, Settlement, Activity, Chore])
