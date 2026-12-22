"""Shared fixtures and external-boundary fakes for end-to-end API flow tests."""

import pytest


@pytest.fixture(autouse=True)
def locmem_email_backend(settings):
    """Route communications email delivery to Django's locmem backend so mailoutbox captures it."""
    comms = dict(getattr(settings, "CORE_COMMUNICATIONS_SETTINGS", {}))
    comms["EMAIL_BACKEND"] = "django.core.mail.backends.locmem.EmailBackend"
    settings.CORE_COMMUNICATIONS_SETTINGS = comms
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
