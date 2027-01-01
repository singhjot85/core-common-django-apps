"""
Transition policy contracts, built-ins, and default registry exports.
"""

from core.libraries.rules_engine.core.transitions.base import BaseTransitionPolicy
from core.libraries.rules_engine.core.transitions.policies import (
    DEFAULT_TRANSITION_POLICY,
    OrderedFirstMatchPolicy,
    build_default_transition_registry,
)

__all__ = [
    "BaseTransitionPolicy",
    "DEFAULT_TRANSITION_POLICY",
    "OrderedFirstMatchPolicy",
    "build_default_transition_registry",
]
