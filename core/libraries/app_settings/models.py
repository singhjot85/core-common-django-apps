"""
Concrete swappable database models for ``core.libraries.app_settings``.
"""

from core.libraries.app_settings.models_abstract import (
    AbstractConfiguration,
    AbstractConfigurationSchema,
)


class Configuration(AbstractConfiguration):
    """
    Concrete swappable Configuration model.
    """

    class Meta(AbstractConfiguration.Meta):
        swappable = "APP_SETTINGS_CONFIGURATION_MODEL"


class ConfigurationSchema(AbstractConfigurationSchema):
    """
    Concrete swappable ConfigurationSchema model.
    """

    class Meta(AbstractConfigurationSchema.Meta):
        swappable = "APP_SETTINGS_CONFIGURATION_SCHEMA_MODEL"
