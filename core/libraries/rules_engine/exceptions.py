"""
Typed exceptions for the Django integration layer of ``core.libraries.rules_engine``.

All exceptions inherit from ``RuleEngineError`` so callers can handle both
pure-Python execution failures and Django persistence/authoring errors through
one exception hierarchy.
"""

from __future__ import annotations

from core.libraries.rules_engine.core.exceptions import RuleEngineError


class RuleTenantContextError(RuleEngineError):
    """
    Raised when rule access occurs without an active non-public tenant schema.
    """

    default_code = "rule_tenant_context_error"


class RuleImmutabilityError(RuleEngineError):
    """
    Raised when code attempts to mutate a published or retired rule in place.
    """

    default_code = "rule_immutability_error"


class RuleConcurrencyError(RuleEngineError):
    """
    Raised when a stale revision token or version collision prevents a write.
    """

    default_code = "rule_concurrency_error"


class RuleLifecycleError(RuleEngineError):
    """
    Raised when a requested rule status transition is not permitted.
    """

    default_code = "rule_lifecycle_error"


class RulePermissionError(RuleEngineError):
    """
    Raised when a user lacks the server-side permission for a rule operation.
    """

    default_code = "rule_permission_error"


class RulePayloadLimitError(RuleEngineError):
    """
    Raised when a rule snapshot or dry-run payload exceeds configured byte caps.
    """

    default_code = "rule_payload_limit_error"


class RuleRegistryError(RuleEngineError):
    """
    Raised when rule registries are modified after freeze or misconfigured.
    """

    default_code = "rule_registry_error"
