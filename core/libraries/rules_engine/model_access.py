"""
Lazy accessor for the active swappable rules engine Django model.

Kept separate from ``core/libraries/rules_engine/__init__.py`` so importing
``core.libraries.rules_engine.core`` never requires Django configuration.
"""

from __future__ import annotations

import typing

from django.apps import apps as django_apps
from django.conf import settings

if typing.TYPE_CHECKING:
    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules


def get_rule_model() -> type[AbstractRuleEngineRules]:
    """
    Return the active swappable rule model configured by ``RULES_ENGINE_RULE_MODEL``.

    Returns:
        type[AbstractRuleEngineRules]: Concrete model class.
    """
    # django_apps.get_model() returns type[Model]; cast narrows to our swappable abstract base.
    return typing.cast(
        type["AbstractRuleEngineRules"],
        django_apps.get_model(settings.RULES_ENGINE_RULE_MODEL, require_ready=False),
    )
