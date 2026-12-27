"""
Class registries for pluggable security providers, algorithms, and admin widgets.

Uses ``core.utils.registry.ClassRegistry`` so providers, encryption algorithms,
and encrypted field widgets register themselves via ``@auto_register`` without
circular imports or hard-coded mapping dicts.
"""

from core.utils.registry import ClassRegistry

key_provider_registry: ClassRegistry = ClassRegistry()
encryption_algorithm_registry: ClassRegistry = ClassRegistry()
encrypted_field_widget_registry: ClassRegistry = ClassRegistry()

__all__ = [
    "encrypted_field_widget_registry",
    "encryption_algorithm_registry",
    "key_provider_registry",
]
