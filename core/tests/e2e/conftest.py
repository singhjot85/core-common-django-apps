"""Shared fixtures and external-boundary fakes for end-to-end API flow tests."""

import pytest
from django.core.mail.backends.locmem import EmailBackend as LocMemEmailBackend

from core.services.email.service import MockEmailService


@pytest.fixture(autouse=True)
def locmem_email_backend(monkeypatch):
    """Route mock email delivery to Django's locmem backend so mailoutbox captures it."""
    monkeypatch.setattr(MockEmailService, "MOCK_BACKEND_CLASS", LocMemEmailBackend)
