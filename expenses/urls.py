from django.urls import path, re_path

from . import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("groups/new/", views.group_create, name="group_create"),
    path("groups/<int:pk>/", views.group_detail, name="group"),
    path("groups/<int:pk>/invite/", views.group_invite, name="group_invite"),
    path("groups/<int:pk>/leave/", views.group_leave, name="group_leave"),
    path("groups/<int:pk>/expenses/new/", views.expense_create, name="expense_create"),
    path("groups/<int:pk>/settle/", views.settle, name="settle"),
    path("groups/<int:pk>/payments/", views.payment_history, name="payments"),
    path("groups/<int:pk>/activity/", views.activity_log, name="activity"),
    path("groups/<int:pk>/fairness/", views.fairness, name="fairness"),
    path("groups/<int:pk>/export/", views.group_export, name="group_export"),
    path("payments/<int:pk>/delete/", views.payment_delete, name="payment_delete"),
    path("expenses/<int:pk>/edit/", views.expense_update, name="expense_update"),
    path("expenses/<int:pk>/delete/", views.expense_delete, name="expense_delete"),
    re_path(r"^invites/(?P<pk>[0-9]+)/(?P<action>accept|ignore)/$", views.invite_respond, name="invite_respond"),
]
