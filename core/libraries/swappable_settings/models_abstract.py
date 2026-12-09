"""
Abstract database models for ``core.libraries.swappable_settings``: ``AbstractConfiguration`` and ``AbstractConfigurationSchema``.
"""

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import (
    ImproperlyConfigured,
    ValidationError as DjangoValidationError,
)
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, models
from django_jsonform.validators import JSONSchemaValidator

from core.libraries.swappable_settings.lazy_objects import get_interface_type_choices
from core.utils.models import BaseModel, BaseSemanticVersionModel


class AbstractConfiguration(BaseSemanticVersionModel):
    """
    Abstract versioned JSON configuration store scoped per schema and ``interface_type``.
    """

    name = models.CharField(max_length=124, null=True, blank=True)
    interface_type = models.CharField(
        null=False,
        blank=False,
        choices=get_interface_type_choices,
    )
    details = models.JSONField(blank=True, default=dict, encoder=DjangoJSONEncoder)
    schema = models.ForeignKey(
        settings.SWAPPABLE_SETTINGS_CONFIGURATION_SCHEMA_MODEL,
        on_delete=models.PROTECT,
        related_name="configurations",
        null=True,
        blank=True,
    )

    class Meta:
        abstract = True
        verbose_name = "Configuration"
        verbose_name_plural = "Configurations"

    def __str__(self) -> str:
        return f"{self.name} - {self.version}"

    @classmethod
    def validate_configuration(cls, interface_type: str, details: dict) -> None:
        """
        Validate ``details`` against the latest ``ConfigurationSchema`` row for ``interface_type``.

        Args:
            interface_type (str): Configuration interface key.
            details (dict): JSON configuration payload to validate.

        Raises:
            ValidationError:
            - ``details`` fails JSON Schema validation against the latest stored schema.
        """
        from core.libraries.swappable_settings import (  # noqa: PLC0415
            get_configuration_schema_model,
        )

        SchemaModel = get_configuration_schema_model()
        schema_obj = (
            SchemaModel.objects.filter(interface_type=interface_type, is_removed=False)
            .order_by("-created")
            .first()
        )
        if schema_obj and isinstance(schema_obj.schema, dict) and schema_obj.schema:
            JSONSchemaValidator(schema=schema_obj.schema)(details)

    def clean(self) -> None:
        """
        Validate ``details`` against the latest ``ConfigurationSchema`` before saving.
        """
        super().clean()
        if self.interface_type:
            self.validate_configuration(self.interface_type, self.details or {})

    @classmethod
    def get_cache_key(cls, interface_type: str) -> str:
        """
        Return schema-scoped cache key for ``interface_type``.
        """
        return f"{connection.schema_name}:configurations:{interface_type}"

    @classmethod
    def set_config(
        cls,
        interface_type: str,
        details: dict,
        name: str | None = None,
        set_cache: bool = True,
    ) -> "AbstractConfiguration":
        """
        Create or update a versioned configuration record and refresh cache.
        """
        config_obj, _ = cls.objects.versioned_update_or_create(
            interface_type=interface_type,
            defaults={
                "details": details,
                "name": name,
            },
        )

        cache_key = cls.get_cache_key(interface_type=interface_type)
        cache.delete(cache_key)
        if set_cache:
            cache.set(cache_key, details, timeout=settings.CACHE_LARGE_LARGE_TIMEOUT)

        return config_obj

    @classmethod
    def get_configuration(cls, interface_type: str) -> dict:
        """
        Retrieve configuration ``details`` from cache or database.

        Raises:
            ImproperlyConfigured:
            - No configuration record exists for ``interface_type``.
        """
        cache_key = cls.get_cache_key(interface_type)
        config_details = cache.get(cache_key)

        if config_details is None:
            config = cls.objects.latest_qs(interface_type=interface_type).first()
            if not config:
                raise ImproperlyConfigured(
                    f"Cannot find any configuration for: {interface_type}"
                )

            config_details = config.details or {}
            cache.set(
                cache_key, config_details, timeout=settings.CACHE_LARGE_LARGE_TIMEOUT
            )

        return config_details


class AbstractConfigurationSchema(BaseModel):
    """
    Abstract JSON Schema store for validating ``Configuration`` payloads.
    """

    interface_type = models.CharField(
        null=False,
        blank=False,
        choices=get_interface_type_choices,
    )
    schema = models.JSONField(blank=True, default=dict, encoder=DjangoJSONEncoder)

    class Meta:
        abstract = True
        verbose_name = "Configuration Schema"
        verbose_name_plural = "Configuration Schemas"


__all__ = [
    "AbstractConfiguration",
    "AbstractConfigurationSchema",
    "DjangoValidationError",
]
