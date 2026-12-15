from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render

from .forms import EmailForm, SignupForm


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignupForm(request.POST or None)
    if form.is_valid():
        login(request, form.save())
        messages.success(request, "Account created. Welcome to Hostribe.")
        return redirect("dashboard")
    return render(request, "form.html", {"form": form, "title": "Create account", "button": "Sign up"})


@login_required
def profile(request):
    action = request.POST.get("action")
    email_form = EmailForm(request.POST if action == "email" else None, instance=request.user)
    password_form = PasswordChangeForm(request.user, request.POST if action == "password" else None)

    if action == "email" and email_form.is_valid():
        email_form.save()
        messages.success(request, "Email updated.")
        return redirect("profile")
    if action == "password" and password_form.is_valid():
        update_session_auth_hash(request, password_form.save())
        messages.success(request, "Password changed.")
        return redirect("profile")

    if action == "email":
        request.user.refresh_from_db()
    return render(request, "profile.html", {"email_form": email_form, "password_form": password_form})
