"""
Abstract base models and upload path generators for integrations and credentials.
"""

from typing import Any

from django.conf import settings
from django.db import connection, models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.apps.integrations.constants import (
    DefaultCredentialsNameChoices,
    get_credentials_name_choices,
    get_integration_key_choices,
)
from core.apps.integrations.validators import validate_credential_pem_file
from core.apps.security.database.fields import EncryptedJSONField
from core.apps.security.database.mixin import EncryptedFieldModelMixin
from core.utils.models import BaseModel


def get_credentials_file_path(
    instance: "AbstractCredentialsManager", filename: str
) -> str:
    """
    Generate dynamic schema-aware upload path for credentials files.

    Args:
        instance (AbstractCredentialsManager): Instance owning the uploaded credential file.
        filename (str): Base name of the uploaded credential file.

    Returns:
        str: Schema-prefixed storage path for file uploads.
    """
    name = instance.name or "credentials"
    return f"{connection.schema_name}/credentials/{name}_{filename}"


class AbstractCredentialsManager(EncryptedFieldModelMixin, BaseModel):
    """
    Manage provider credentials, secrets, tokens, or configuration key files.

    Provides tenant-scoped envelope-encrypted credential storage with optional
    expiration tracking and validated schema-isolated PEM file attachments.

    Relations:
        security_key (ForeignKey): Schema-local DEK protecting ``details``.
        integrations (ReverseForeignKey): Integration records referencing these credentials.

    Attributes:
        name (str): Provider choice name from ``CredentialsNameChoices``.
        details (dict): Encrypted JSON dictionary containing API secrets and keys.
        file (FieldFile): Optional validated PEM key or certificate file.
        expires_on (datetime): Optional expiration timestamp for the credential.
    """

    CREDENTIAL_FILE_CALLABLE = get_credentials_file_path

    name = models.CharField(
        max_length=64,
        choices=get_credentials_name_choices,
        default=DefaultCredentialsNameChoices.TEST,
        verbose_name=_("Provider Name"),
    )
    details = EncryptedJSONField(
        default=dict,
        blank=True,
        verbose_name=_("Credential Details"),
        help_text=_(
            "Encrypted JSON payload containing API credentials (key-by-key default)."
        ),
    )
    file = models.FileField(
        upload_to=CREDENTIAL_FILE_CALLABLE,
        null=True,
        blank=True,
        validators=[validate_credential_pem_file],
        verbose_name=_("Credential File"),
        help_text=_("Optional validated PEM key or certificate file."),
    )
    expires_on = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Expires On"),
        help_text=_("Optional expiration timestamp for the credential/token."),
    )

    class Meta:
        abstract = True
        verbose_name = _("Credentials Manager")
        verbose_name_plural = _("Credentials Managers")

    def __str__(self) -> str:
        """
        Return the display label and primary key without exposing decrypted secrets.

        Returns:
            str: Formatted provider name display with primary key.
        """
        return f"{self.get_name_display()} ({self.pk})"

    def get_credentials(self) -> dict[str, Any]:
        """
        Return the decrypted credential dictionary from ``details``.

        Returns:
            dict[str, Any]: Shallow copy of the decrypted credentials dict, or
            an empty dict when ``details`` is ``None``.

        Raises:
            TypeError: Decrypted ``details`` payload is not a dictionary.
        """
        value = self.details
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise TypeError("Credential details must decrypt to a dictionary.")
        return dict(value)

    def set_credentials(self, data: dict[str, Any]) -> None:
        """
        Assign a plaintext credential dictionary and persist it encrypted via ``save()``.

        Side effects:
            Replaces ``details`` and calls ``self.save()`` under the schema's
            shared advisory lock, encrypting with the active primary DEK.

        Args:
            data (dict[str, Any]): Plaintext credentials mapping to persist.

        Raises:
            TypeError: ``data`` is not a dictionary.
        """
        if not isinstance(data, dict):
            raise TypeError("Credentials data must be a dictionary.")
        self.details = dict(data)
        self.save()


class AbstractIntegration(BaseModel):
    """
    Manage provider activation, credentials, and mock routing.

    Each record identifies a provider capability, such as Twilio SMS, for the
    current tenant. Credentials remain linked through ``CredentialsManager``.

    Relations:
        credentials (ForeignKey): CredentialsManager instance providing API keys or certs.

    Attributes:
        integration_key (str): Provider and capability choice from ``IntegrationKeyChoices``.
        label (str): Human-friendly name for this integration configuration.
        is_active (bool): Whether communications can select this integration.
        has_webhooks (bool): Indicates if the integration handles inbound webhooks.
        mock (bool): When True, bypasses third-party APIs and routes to mock services.
    """

    integration_key = models.CharField(
        max_length=64,
        null=False,
        blank=False,
        choices=get_integration_key_choices,
        verbose_name=_("Integration Key"),
    )
    label = models.CharField(
        max_length=128,
        verbose_name=_("Label"),
        help_text=_("User-friendly identifier for this service configuration."),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name=_("Is Active"),
        help_text=_("Controls whether this integration is active for operations."),
    )
    has_webhooks = models.BooleanField(
        default=False,
        verbose_name=_("Has Webhooks"),
        help_text=_("Indicates whether this service accepts webhook callbacks."),
    )
    credentials = models.ForeignKey(
        settings.INTEGRATIONS_CREDENTIALS_MANAGER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="integrations",
        verbose_name=_("Credentials"),
    )
    mock = models.BooleanField(
        default=False,
        verbose_name=_("Mock Mode"),
        help_text=_(
            "When enabled, requests route to mock services instead of external endpoints."
        ),
    )

    class Meta:
        abstract = True
        verbose_name = _("Integration")
        verbose_name_plural = _("Integrations")

    def __str__(self) -> str:
        """
        Return the human-readable label and integration category.

        Returns:
            str: Formatted label with category display name.
        """
        return f"{self.label} ({self.get_integration_key_display()})"

    def get_credentials(self) -> dict[str, Any]:
        """
        Fetch and decrypt credentials from the linked ``CredentialsManager`` on demand.

        Always re-reads the ``CredentialsManager`` row from the database so
        neither Django's FK cache nor ``_encrypted_plain_cache`` can serve stale
        or revoked credentials to callers.

        Returns:
            dict[str, Any]: Freshly decrypted credential mapping.

        Raises:
            ValueError:
            - No ``CredentialsManager`` is linked to this integration.
            - Linked credentials have passed ``expires_on``.
            SecurityError: Decryption failed or the backing key is revoked.
        """
        if self.credentials_id is None:
            raise ValueError(
                f"Integration '{self.label}' ({self.integration_key}) has no linked credentials."
            )

        credentials_model = self._meta.get_field("credentials").related_model
        creds = credentials_model.objects.select_related("security_key").get(
            pk=self.credentials_id
        )

        if creds.expires_on is not None and creds.expires_on <= timezone.now():
            raise ValueError(
                f"Credentials for integration '{self.label}' ({self.integration_key}) "
                f"expired on {creds.expires_on.isoformat()}."
            )

        return creds.get_credentials()
