import datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from django.template import TemplateDoesNotExist, engines
from django.template.loader import get_template
from jinja2 import DictLoader, TemplateNotFound
from jinja2.exceptions import SecurityError

from core.utils.jinja2.environment import (
    jinja2_environment,
    jinja2_sandboxed_environment,
)
from core.utils.jinja2.filters import format_currency, format_date, format_datetime
from core.utils.jinja2.loaders import SafeDatabaseLoader


class TestJinja2EnvironmentAndFilters:
    def test_environment_initialization(self):
        env = jinja2_environment()
        assert "static" in env.globals
        assert "url" in env.globals
        assert "format_date" in env.globals
        assert "format_datetime" in env.globals
        assert "format_currency" in env.globals
        assert "format_date" in env.filters
        assert "format_datetime" in env.filters
        assert "currency" in env.filters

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


class TestSafeDatabaseLoaderAndSandboxedEnvironment:
    def test_safe_database_loader_delegates_to_fallback(self):
        fallback = DictLoader({"test.jinja": "Hello {{ name }}"})
        loader = SafeDatabaseLoader(fallback_loader=fallback)

        source, filename, uptodate = loader.get_source(None, "test.jinja")
        assert source == "Hello {{ name }}"
        assert filename is None
        assert uptodate() is True

    def test_safe_database_loader_resolves_db_template(self):
        loader = SafeDatabaseLoader()
        mock_model = MagicMock()
        mock_model.get_template_source.return_value = "<h1>Hello from DB</h1>"
        mock_model.get_cache_key.return_value = (
            "public:invoices:invoicetemplate:standard"
        )

        with patch.object(loader, "get_template_model", return_value=mock_model):
            source, filename, uptodate = loader.get_source(
                None, "invoices:invoicetemplate:standard"
            )
            assert source == "<h1>Hello from DB</h1>"
            assert filename == "db://invoices/invoicetemplate/standard"
            assert callable(uptodate)

    def test_safe_database_loader_raises_template_not_found(self):
        loader = SafeDatabaseLoader()
        with pytest.raises(TemplateNotFound):
            loader.get_source(None, "nonexistent_file.jinja")

    def test_sandboxed_environment_security(self):
        env = jinja2_sandboxed_environment()
        tmpl = env.from_string("Hello {{ name }}")
        assert tmpl.render({"name": "Alice"}) == "Hello Alice"

        # Verify sandbox prevents access to dangerous internal attributes
        with pytest.raises(SecurityError):
            env.from_string("{{ ''.__class__.__mro__[1].__subclasses__() }}").render()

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
