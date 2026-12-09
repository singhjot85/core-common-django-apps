"""
Model factories for ``core.libraries.swappable_settings``.
"""

import factory

from core.libraries.swappable_settings import (
    get_configuration_model,
    get_configuration_schema_model,
)

Configuration = get_configuration_model()
ConfigurationSchema = get_configuration_schema_model()


class ConfigurationSchemaFactory(factory.django.DjangoModelFactory):
    """
    Factory for generating ``ConfigurationSchema`` instances.
    """

    class Meta:
        model = ConfigurationSchema

    interface_type = "ui_configuration"
    schema = factory.LazyFunction(lambda: {"type": "object", "properties": {}})


class ConfigurationFactory(factory.django.DjangoModelFactory):
    """
    Factory for generating ``Configuration`` instances.
    """

    class Meta:
        model = Configuration

    name = factory.Sequence(lambda n: f"config_{n}")
    interface_type = "ui_configuration"
    details = factory.LazyFunction(dict)
    version = "1.0.0"
