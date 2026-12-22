import datetime
from decimal import Decimal

import pytest
from django.db import connection
from django.template import TemplateDoesNotExist, engines
from django.template.loader import get_template
from jinja2 import TemplateNotFound
from jinja2.exceptions import SecurityError

from core.utils.jinja2.environment import (
    environment_for_model,
    jinja2_environment,
)
from core.utils.jinja2.filters import format_currency, format_date, format_datetime
from core.utils.jinja2.loaders import ModelTemplateLoader


class _DummyTemplateModel:
    """Minimal template model stub for ModelTemplateLoader and environment_for_model."""

    TEMPLATE_FIELDS = {"template": "txt", "html_template": "html"}

    class _meta:
        label_lower = "communications.dummytemplate"

    @classmethod
    def get_template_source(cls, interface_type: str, field: str) -> str | None:
        if interface_type == "otp_send" and field == "template":
            return "Hello {{ name }}"
        return None

    @classmethod
    def additional_jinja_filters(cls) -> dict:
        return {}


class TestJinja2EnvironmentAndFilters:
    def test_environment_initialization(self):
        env = jinja2_environment()
        assert "static" in env.globals
        assert "url" in env.globals
        assert "resolve_labels" in env.globals
        assert "format_date" in env.filters
        assert "format_datetime" in env.filters
        assert "format_currency" in env.filters

    def test_format_date_filter(self):
        d = datetime.date(2026, 10, 5)
        assert format_date(d) == "Oct 05, 2026"
        assert format_date(d, fmt="%Y-%m-%d") == "2026-10-05"
        assert format_date(None) == "-"
        assert format_date("") == "-"
        assert format_date("2026-10-05") == "Oct 05, 2026"

    def test_format_datetime_filter(self):
        dt = datetime.datetime(2026, 10, 5, 14, 30)
        assert format_datetime(dt) == "Oct 05, 2026, 02:30 PM"
        assert format_datetime(None) == "-"

    def test_format_currency_filter(self):
        assert format_currency(Decimal("1250.50")) == "$1,250.50"
        assert format_currency(100) == "$100.00"
        assert format_currency(None) == "$0.00"
        assert format_currency(0) == "$0.00"
        assert format_currency(50, symbol="€") == "€50.00"


class TestModelTemplateLoaderAndSandboxedEnvironment:
    def test_model_template_loader_resolves_db_template(self):
        """ModelTemplateLoader loads matching schema::interface_type::field.ext entries."""
        loader = ModelTemplateLoader(_DummyTemplateModel)
        name = f"{connection.schema_name}::otp_send::template.txt"

        source, filename, uptodate = loader.get_source(None, name)

        assert source == "Hello {{ name }}"
        assert filename == f"db://communications.dummytemplate/{name}"
        assert uptodate() is True

    def test_model_template_loader_rejects_wrong_schema_and_extension(self):
        """ModelTemplateLoader raises TemplateNotFound for cross-schema, unknown field, or bad format."""
        loader = ModelTemplateLoader(_DummyTemplateModel)
        with pytest.raises(TemplateNotFound):
            loader.get_source(None, "other_schema::otp_send::template.txt")
        with pytest.raises(TemplateNotFound):
            loader.get_source(
                None, f"{connection.schema_name}::otp_send::template.html"
            )
        with pytest.raises(TemplateNotFound):
            loader.get_source(None, "malformed")

    def test_environment_for_model_is_sandboxed_and_cached(self):
        """environment_for_model returns a cached sandbox blocking internal attribute access."""
        env = environment_for_model(_DummyTemplateModel)
        assert environment_for_model(_DummyTemplateModel) is env
        tmpl = env.from_string("Hello {{ name }}")
        assert tmpl.render({"name": "Alice"}) == "Hello Alice"

        with pytest.raises(SecurityError):
            env.from_string("{{ ''.__class__.__mro__[1].__subclasses__() }}").render()

    def test_environment_for_model_join_path_preserves_schema(self):
        """ModelTemplateEnvironment.join_path qualifies relative references with parent schema."""
        env = environment_for_model(_DummyTemplateModel)
        assert env.join_path(
            "base::html_template.html", "t1::otp_send::template.txt"
        ) == ("t1::base::html_template.html")
        with pytest.raises(TemplateNotFound):
            env.join_path("invalid", "t1::otp_send::template.txt")

    def test_jinja2_backend_ignores_non_jinja_extension(self):
        """Verify Jinja2Backend raises TemplateDoesNotExist for non-jinja files (e.g. admin/login.html)."""
        jinja_backend = engines["jinja2"]
        with pytest.raises(TemplateDoesNotExist):
            jinja_backend.get_template("admin/login.html")

    def test_admin_login_resolves_via_dtl(self):
        """Verify admin/login.html resolves successfully using the DjangoTemplates engine."""
        template = get_template("admin/login.html")
        assert template is not None
        assert template.backend.name == "django"
