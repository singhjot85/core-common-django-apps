"""
Factory-boy factory for the swappable rules engine model.

Resolves the active concrete model dynamically via ``get_rule_model()`` so
host-project substitutions work automatically in tests.
"""

from __future__ import annotations

import factory

from core.libraries.rules_engine.model_access import get_rule_model
from core.libraries.rules_engine.models_abstract import RuleStatus


class RuleEngineRulesFactory(factory.django.DjangoModelFactory):
    """
    Create minimal valid ``draft`` rule records using the active swappable model.
    """

    class Meta:
        model = get_rule_model()

    name = factory.Sequence(lambda n: f"sample-rule-{n}")
    description = "Generated test rule."
    version = "1.0.0"
    version_major = 1
    version_minor = 0
    version_patch = 0
    status = RuleStatus.DRAFT
    input_schema = factory.LazyFunction(
        lambda: {"type": "object", "properties": {}, "additionalProperties": True}
    )
    output_schema = factory.LazyFunction(
        lambda: {"type": "object", "properties": {}, "additionalProperties": True}
    )
    context = factory.LazyFunction(dict)
    rule = factory.LazyFunction(
        lambda: {
            "dsl_version": 1,
            "initial_state": "start",
            "states": {
                "start": {
                    "strategy": "sequential",
                    "terminal": True,
                    "rules": [],
                }
            },
        }
    )
