"""Reusable black-box API step helpers for end-to-end flow tests."""

import re

from django.urls import reverse


def password_signup(client, *, username: str, password: str, first_name: str, **extra):
    """Register a user with username/password, assert 201, and return JSON payload."""
    url = reverse("auth-password-signup")
    payload = {
        "username": username,
        "password": password,
        "first_name": first_name,
        **extra,
    }
    response = client.post(url, payload, format="json")
    assert response.status_code == 201, response.content
    return response.json()


def password_login(client, *, username: str, password: str, expected_status: int = 200):
    """Log in with username/password, assert expected status, and return JSON payload."""
    url = reverse("auth-password-login")
    response = client.post(
        url,
        {"username": username, "password": password},
        format="json",
    )
    assert response.status_code == expected_status, response.content
    return response.json()


def refresh_access_token(client, *, refresh: str, expected_status: int = 200):
    """Exchange a refresh token for a new access token and assert expected status."""
    url = reverse("token-refresh")
    response = client.post(url, {"refresh": refresh}, format="json")
    assert response.status_code == expected_status, response.content
    return response.json()


def logout_with_refresh_token(client, *, refresh: str, expected_status: int = 200):
    """Blacklist a refresh token via logout and assert expected status."""
    url = reverse("token-blacklist")
    response = client.post(url, {"refresh": refresh}, format="json")
    assert response.status_code == expected_status, response.content
    return response.json()


def get_current_user(client, *, access_token: str, expected_status: int = 200):
    """Fetch the authenticated user profile using a Bearer access token."""
    url = reverse("user-details")
    response = client.get(
        url,
        HTTP_AUTHORIZATION=f"Bearer {access_token}",
    )
    assert response.status_code == expected_status, response.content
    return response.json()


def send_email_otp(client, *, email: str, purpose: str = "login"):
    """Request an email OTP code and assert 202 Accepted."""
    url = reverse("auth-otp-email-send")
    response = client.post(
        url,
        {"email": email, "purpose": purpose},
        format="json",
    )
    assert response.status_code == 202, response.content
    return response.json()


def login_with_email_otp(
    client, *, email: str, otp_code: str, expected_status: int = 200
):
    """Authenticate using an email OTP code and assert expected status."""
    url = reverse("auth-otp-email-login")
    response = client.post(
        url,
        {"email": email, "otp_code": otp_code},
        format="json",
    )
    assert response.status_code == expected_status, response.content
    return response.json()


def unlock_account(client, *, token: str, expected_status: int = 200):
    """Verify an account unlock token and assert expected status."""
    url = reverse("user-unlock")
    response = client.get(url, {"token": token})
    assert response.status_code == expected_status, response.content
    return response.json()


def extract_otp_from_email(email_message) -> str:
    """Extract a 6-digit OTP code from a captured locmem email message."""
    body = f"{email_message.subject}\n{email_message.body}"
    match = re.search(r"\b(\d{6})\b", body)
    assert match is not None, f"No 6-digit OTP found in email body: {body!r}"
    return match.group(1)


def extract_unlock_token_from_email(email_message) -> str:
    """Extract the unlock token query parameter from a captured lockout email."""
    body = email_message.body
    match = re.search(r"token=([A-Za-z0-9._-]+)", body)
    assert match is not None, f"No unlock token found in email body: {body!r}"
    return match.group(1)


def create_customer(client, **overrides):
    """Create a customer through the tenant API and return its response."""
    response = client.post(
        reverse("customer-list"),
        {"first_name": "Ada", "last_name": "Lovelace", **overrides},
        format="json",
    )
    assert response.status_code == 201, response.content
    return response.json()


def create_customer_child(client, resource, customer_id, payload):
    """Create a nested customer resource under its URL parent."""
    response = client.post(
        reverse(f"{resource}-list", kwargs={"customer_pk": customer_id}),
        payload,
        format="json",
    )
    assert response.status_code == 201, response.content
    return response.json()


def create_invoice_resource(client, basename, payload):
    """Create an invoice resource through the mounted invoice API."""
    response = client.post(reverse(f"{basename}-list"), payload, format="json")
    assert response.status_code == 201, response.content
    return response.json()


def get_detail(client, basename, object_id, *, expected_status=200, **kwargs):
    """Fetch one API resource and check its status before returning JSON."""
    response = client.get(
        reverse(f"{basename}-detail", kwargs={"pk": object_id, **kwargs})
    )
    assert response.status_code == expected_status, response.content
    return response.json()
