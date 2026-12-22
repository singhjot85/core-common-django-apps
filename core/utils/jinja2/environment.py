"""
Jinja2 Environment factories and rendering routines.

Provides an application UI environment and a cached, model-bound sandbox for
database template fields.
"""

from functools import lru_cache

from jinja2 import Environment, StrictUndefined, TemplateNotFound, select_autoescape
from jinja2.sandbox import ImmutableSandboxedEnvironment

from core.utils.jinja2.globals import (
    CORE_FILTERS,
    CORE_SANDBOX_FILTERS,
    CORE_URL_SANDBOX,
    CORE_URLS,
)
from core.utils.jinja2.loaders import ModelTemplateLoader


def jinja2_environment(**options) -> Environment:
    """
    Factory function for initializing the Jinja2 template Environment.

    Configured in Django settings `TEMPLATES[0]["OPTIONS"]["environment"]`.
    Registers core global functions (`url`, `static`) and format filters
    (`format_date`, `format_currency`).

    Args:
        **options: Keyword options passed from Django's TEMPLATES configuration,
            such as `loader`, `autoescape`, `auto_reload`, and `undefined`.

    Returns:
        A fully configured Jinja2 Environment instance for application UI rendering.
    """
    env = Environment(**options)

    # Register global functions & filters from modular subpackages
    env.globals.update(CORE_URLS)
    env.filters.update(CORE_FILTERS)
    return env


class ModelTemplateEnvironment(ImmutableSandboxedEnvironment):
    """
    Keep relative includes and inheritance inside the parent tenant schema.
    """

    def join_path(self, template: str, parent: str) -> str:
        """
        Qualify a field reference with the parent template's schema.
        """
        if template.count("::") != 1 or parent.count("::") != 2:
            raise TemplateNotFound(template)
        schema = parent.split("::", 1)[0]
        return f"{schema}::{template}"


@lru_cache(maxsize=32)
def environment_for_model(model) -> ModelTemplateEnvironment:
    """
    Return one cached sandbox and loader for a concrete template model.
    """
    env = ModelTemplateEnvironment(
        loader=ModelTemplateLoader(model),
        autoescape=select_autoescape(
            enabled_extensions=("html",),
            default=False,
        ),
        undefined=StrictUndefined,
        auto_reload=True,
    )
    env.filters.update(CORE_SANDBOX_FILTERS)
    env.globals.update(CORE_URL_SANDBOX)
    extra_filters = model.additional_jinja_filters()
    if extra_filters:
        env.filters.update(extra_filters)
    return env
