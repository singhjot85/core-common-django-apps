"""
Core UI template URL patterns.

Exposes the default authentication, logout, and language-switching template
views used when ``ENABLE_PROJECT_TEMPLATES`` is enabled.
"""

from django.urls import path

from core.apps.users.api.template_views import (
    ForgotPasswordView,
    LoginView,
    LogoutView,
    RegisterView,
    SignupView,
)
from core.utils.views import SetLanguageView

urlpatterns = [
    path("login/", LoginView.as_view(), name="ui-login"),
    path("signup/", SignupView.as_view(), name="ui-signup"),
    path("register/", RegisterView.as_view(), name="ui-register"),
    path("forgot-password/", ForgotPasswordView.as_view(), name="ui-forgot-password"),
    path("logout/", LogoutView.as_view(), name="ui-logout"),
    path("set-language/", SetLanguageView.as_view(), name="set-language"),
]
