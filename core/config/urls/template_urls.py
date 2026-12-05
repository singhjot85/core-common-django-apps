"""
Core UI template URL patterns.

Exposes the default authentication template views used when
``ENABLE_PROJECT_TEMPLATES`` is enabled.
"""

from django.urls import path

from core.apps.users.api.template_views import (
    ForgotPasswordView,
    LoginView,
    RegisterView,
    SignupView,
)

urlpatterns = [
    path("login/", LoginView.as_view(), name="ui-login"),
    path("signup/", SignupView.as_view(), name="ui-signup"),
    path("register/", RegisterView.as_view(), name="ui-register"),
    path("forgot-password/", ForgotPasswordView.as_view(), name="ui-forgot-password"),
]
