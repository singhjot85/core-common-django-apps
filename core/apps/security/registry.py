"""
Class registries for pluggable security key providers and encryption backends.

Uses ``core.utils.registry.ClassRegistry`` so providers and encryption
algorithms register themselves via ``@auto_register`` without circular imports
or hard-coded mapping dicts.
"""

from core.utils.registry import ClassRegistry

key_provider_registry: ClassRegistry = ClassRegistry()
encryption_algorithm_registry: ClassRegistry = ClassRegistry()

__all__ = [
    "encryption_algorithm_registry",
    "key_provider_registry",
]
