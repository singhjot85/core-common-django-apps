"""
Keep public and tenant dashboard contributions in separate registries.
"""

from core.utils.registry import ClassRegistry

admin_stat_tenant_registry: ClassRegistry = ClassRegistry()
admin_stat_public_registry: ClassRegistry = ClassRegistry()
admin_quick_action_public_registry: ClassRegistry = ClassRegistry()
admin_quick_action_tenant_registry: ClassRegistry = ClassRegistry()
