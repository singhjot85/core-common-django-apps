"""
Conflict resolution contracts, built-in policies, and default registry.
"""

from core.libraries.rules_engine.core.conflicts.base import (
    MISSING,
    BaseConflictPolicy,
    Mutation,
    MutationDecision,
    paths_overlap,
)
from core.libraries.rules_engine.core.conflicts.policies import (
    DEFAULT_CONFLICT_POLICY,
    FirstWriteWinPolicy,
    LastWriteWinPolicy,
    RaiseOnConflictPolicy,
    build_default_conflict_policy_registry,
)

__all__ = [
    "BaseConflictPolicy",
    "DEFAULT_CONFLICT_POLICY",
    "FirstWriteWinPolicy",
    "LastWriteWinPolicy",
    "MISSING",
    "Mutation",
    "MutationDecision",
    "RaiseOnConflictPolicy",
    "build_default_conflict_policy_registry",
    "paths_overlap",
]
