import logging

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

try:
    from google.auth.transport._http_client import Request as GoogleAuthRequest
    from google.oauth2 import id_token as google_id_token
except ImportError:
    GoogleAuthRequest = None
    google_id_token = None

from core.apps.integrations import get_integration_model
from core.apps.users.constants import (
    SocialProviderChoices,
    UsersIntegrationKeyChoices,
)
from core.apps.users.services.social.base import BaseSocialAuthService

LOGGER = logging.getLogger(__name__)


def _get_google_client_id() -> str:
    """
    Fetch the Google OAuth ``client_id`` from the active tenant integration.

    Raises:
        ValidationError: Integration is missing, expired, or lacks ``client_id``.
    """
    Integration = get_integration_model()
    try:
        integration = Integration.objects.get(
            integration_key=UsersIntegrationKeyChoices.GOOGLE_AUTH,
            is_active=True,
        )
        credentials = integration.get_credentials()
    except Exception as exc:
        LOGGER.error("Google auth credentials lookup failed: %s", exc)
        raise ValidationError(_("Google authentication is not configured.")) from exc

    client_id = credentials.get("client_id")
    if not isinstance(client_id, str) or not client_id:
        raise ValidationError(_("Google authentication is not configured."))
    return client_id


class GoogleAuthService(BaseSocialAuthService):
    """
    Google social authentication provider implementing the BaseSocialAuthService template.
    """

    provider = SocialProviderChoices.GOOGLE

    def verify_token(self, token_str: str) -> dict:
        """
        Verify a Google OAuth2 / OIDC ID token using tenant integration credentials.

        Args:
            token_str (str): Google ID token supplied by the client.

        Returns:
            dict: Decoded Google token claims payload.

        Raises:
            ValidationError: Credentials are unavailable or token verification fails.
        """
        client_id = _get_google_client_id()
        try:
            request = GoogleAuthRequest()
            payload = google_id_token.verify_oauth2_token(token_str, request, client_id)
            return payload
        except Exception as e:
            LOGGER.error(f"Google ID token verification failed: {e}")
            raise ValidationError(_("Invalid Google authentication token.")) from e

    def extract_user_claims(self, payload: dict) -> tuple[str, str, str, str, dict]:
        """Extract Google profile claims."""
        uid = payload.get("sub", "")
        email = payload.get("email", "")
        first_name = payload.get("given_name", "")
        last_name = payload.get("family_name", "")
        extra_data = {
            "email": email,
            "name": payload.get("name"),
            "picture": payload.get("picture"),
        }
        return uid, email, first_name, last_name, extra_data
