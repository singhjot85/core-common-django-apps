"""
Concrete swappable database models for ``core.libraries.swappable_settings``.
"""

from core.libraries.swappable_settings.models_abstract import (
    AbstractConfiguration,
    AbstractConfigurationSchema,
)


class Configuration(AbstractConfiguration):
    """
    Concrete swappable Configuration model.
    """

    class Meta(AbstractConfiguration.Meta):
        swappable = "SWAPPABLE_SETTINGS_CONFIGURATION_MODEL"


class ConfigurationSchema(AbstractConfigurationSchema):
    """
    Concrete swappable ConfigurationSchema model.
    """

    class Meta(AbstractConfigurationSchema.Meta):
        swappable = "SWAPPABLE_SETTINGS_CONFIGURATION_SCHEMA_MODEL"
