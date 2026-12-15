from django.contrib.auth import views as auth_views
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import path, reverse_lazy

from . import views
from .forms import LoginForm


class ResetRequest(SuccessMessageMixin, auth_views.PasswordResetView):
    template_name = "form.html"
    success_url = reverse_lazy("login")
    success_message = "If that account exists, a reset link has been sent."
    extra_context = {"title": "Reset password", "button": "Send reset link"}


class ResetConfirm(SuccessMessageMixin, auth_views.PasswordResetConfirmView):
    template_name = "form.html"
    success_url = reverse_lazy("login")
    success_message = "Password reset. You can now log in."
    reset_url_token = "choose"
    extra_context = {"title": "Choose a new password", "button": "Save password"}


urlpatterns = [
    path("signup/", views.signup, name="signup"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            authentication_form=LoginForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("reset/", ResetRequest.as_view(), name="password_reset"),
    path("reset/<uidb64>/<token>/", ResetConfirm.as_view(), name="password_reset_confirm"),
]
