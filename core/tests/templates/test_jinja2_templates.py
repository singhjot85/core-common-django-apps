import datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from django.template import TemplateDoesNotExist, engines
from django.template.loader import get_template, render_to_string
from django.test import RequestFactory
from jinja2 import DictLoader, TemplateNotFound
from jinja2.exceptions import SecurityError

from core.utils.jinja2.environment import (
    jinja2_environment,
    jinja2_sandboxed_environment,
)
from core.utils.jinja2.filters import format_currency, format_date, format_datetime
from core.utils.jinja2.loaders import SafeDatabaseLoader
from core.utils.views.labels import resolve_labels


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


class TestCoreAuthComponentsAndViews:
    @pytest.fixture
    def jinja_engine(self):
        for engine in engines.all():
            if engine.__class__.__name__ == "Jinja2":
                return engine
        return engines["jinja2"]

    @pytest.fixture
    def request_obj(self):
        return RequestFactory().get("/login/")

    def test_micro_components_render(self, jinja_engine, request_obj):
        tpl = jinja_engine.from_string(
            """
            {% from "core/components/micros/text_input.jinja" import text_input %}
            {% from "core/components/micros/otp_input.jinja" import otp_input %}
            {% from "core/components/micros/button.jinja" import button %}
            {% from "core/components/micros/checkbox.jinja" import checkbox %}
            {{ text_input(id="u", name="username", label="Username", required=true) }}
            {{ otp_input(id_prefix="otp", name="otp", label="Code") }}
            {{ button(label="Submit", type="submit", variant="primary", full_width=true, icon="arrow_forward") }}
            {{ checkbox(id="terms", name="agree", label="Agree") }}
            """
        )
        rendered = tpl.render({}, request=request_obj)
        assert 'id="u"' in rendered
        assert 'name="username"' in rendered
        assert "data-otp-widget" in rendered
        assert 'id="otp-0"' in rendered
        assert 'id="otp-5"' in rendered
        assert 'class="ui-btn ui-btn-primary ui-btn-full"' in rendered
        assert 'id="terms"' in rendered

    def test_auth_cards_render(self, jinja_engine, request_obj):
        labels = resolve_labels("users_template_label")
        tpl = jinja_engine.from_string(
            """
            {% from "core/components/cards/password_auth_card.jinja" import password_auth_card %}
            {% from "core/components/cards/email_auth_card.jinja" import email_auth_card %}
            {% from "core/components/cards/phone_auth_card.jinja" import phone_auth_card %}
            {{ password_auth_card(labels=labels, login_action="/login/", signup_action="/signup/") }}
            {{ email_auth_card(labels=labels, otp_send_action="/otp/email/send/", otp_verify_action="/otp/email/login/") }}
            {{ phone_auth_card(labels=labels, otp_send_action="/otp/sms/send/", otp_verify_action="/otp/sms/login/") }}
            """
        )
        rendered = tpl.render({"labels": labels}, request=request_obj)
        assert 'data-auth-card="password"' in rendered
        assert 'data-auth-card="email-otp"' in rendered
        assert 'data-auth-card="phone-otp"' in rendered

    def test_auth_view_renders_with_and_without_optional_branding(self, request_obj):
        rendered_minimal = render_to_string(
            "core/views/auth_view.jinja",
            {"PROJECT_LABEL": "CoreApp"},
            request=request_obj,
        )
        assert "CoreApp" in rendered_minimal
        assert "auth-hero-image" not in rendered_minimal
        assert "auth-hero-copyright" not in rendered_minimal
        assert "<script>" not in rendered_minimal
        assert "core/js/views/auth_view.js" in rendered_minimal
        assert "&lt;input" not in rendered_minimal
        assert '<input type="hidden" name="csrfmiddlewaretoken"' in rendered_minimal

        rendered_full = render_to_string(
            "core/views/auth_view.jinja",
            {
                "PROJECT_LABEL": "CoreApp",
                "auth_hero_image_url": "/static/img/hero.jpg",
                "copyright_text": "© 2026 CoreApp Inc.",
                "social_urls": {"google": "/accounts/google/login/"},
            },
            request=request_obj,
        )
        assert 'src="/static/img/hero.jpg"' in rendered_full
        assert "data-hero-image" in rendered_full
        assert "© 2026 CoreApp Inc." in rendered_full
        assert "/accounts/google/login/" in rendered_full

    def test_sample_project_dashboards_render(self, request_obj):
        dash = render_to_string("dashboard.jinja", {}, request=request_obj)
        pub = render_to_string("public_dashboard.jinja", {}, request=request_obj)
        assert "Enterprise Overview" in dash
        assert "All Systems Operational" in pub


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
