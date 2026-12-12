"""
Expose contracts and registration for reusable admin dashboard stats.
"""

from ..registry import admin_stat_public_registry, admin_stat_tenant_registry
from .contracts import (
    AdminStatsInput,
    AdminStatsOutput,
    CountStatSerializer,
    StatOutputType,
)
from .executor import BaseAdminStats, BaseStatsQueryBuilder

__all__ = [
    "AdminStatsInput",
    "AdminStatsOutput",
    "BaseAdminStats",
    "BaseStatsQueryBuilder",
    "CountStatSerializer",
    "StatOutputType",
    "admin_stat_public_registry",
    "admin_stat_tenant_registry",
]
