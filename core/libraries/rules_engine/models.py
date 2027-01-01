"""
Concrete swappable database model for ``core.libraries.rules_engine``.
"""

from __future__ import annotations

from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules


class RuleEngineRules(AbstractRuleEngineRules):
    """
    Concrete swappable tenant-local model storing versioned rules.

    Host projects may substitute this model by setting
    ``RULES_ENGINE_RULE_MODEL`` in Django settings.
    """

    class Meta(AbstractRuleEngineRules.Meta):
        swappable = "RULES_ENGINE_RULE_MODEL"
