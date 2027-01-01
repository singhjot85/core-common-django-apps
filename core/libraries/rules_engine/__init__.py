"""
Rules engine library package.

Provides a lazy ``get_rule_model()`` accessor for the active swappable Django
rule model while keeping ``core.libraries.rules_engine.core`` importable without
Django configuration.
"""

from __future__ import annotations

import typing

if typing.TYPE_CHECKING:
    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules


def get_rule_model() -> type[AbstractRuleEngineRules]:
    """
    Return the active swappable rule model configured by ``RULES_ENGINE_RULE_MODEL``.

    Imports Django lazily inside the function body so importing
    ``core.libraries.rules_engine.core`` never requires Django configuration.

    Returns:
        type[AbstractRuleEngineRules]: Concrete model class.
    """
    from django.apps import apps as django_apps  # noqa: PLC0415
    from django.conf import settings  # noqa: PLC0415

    # django_apps.get_model() returns type[Model]; cast narrows to our swappable abstract base.
    return typing.cast(
        type["AbstractRuleEngineRules"],
        django_apps.get_model(settings.RULES_ENGINE_RULE_MODEL, require_ready=False),
    )


__all__ = ["get_rule_model"]
