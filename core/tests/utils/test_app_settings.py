"""
Unit tests for ``core.utils.app_settings`` descriptor resolution and types.
"""

import pytest
from django.test import override_settings

from core.exceptions import InvalidTypeError
from core.libraries.swappable_settings import (
    AppSettingException,
    BaseSettings,
    Settings,
    SettingsType,
)
from core.services.base import BaseService, BaseServiceContract


class _DummyService:
    """Test double class used to verify DEFERRED_IMPORT and SINGLETON_IMPORT."""


class _AlternateDummyService:
    """Alternate test double class used to verify override_settings switching."""


class _SampleAppSettings(BaseSettings):
    """Minimal BaseSettings container covering import descriptor variants."""

    SETTINGS_KEY = "CORE_TEST_APP_SETTINGS"

    LAZY_CLASS = Settings(
        default="core.tests.utils.test_app_settings._DummyService",
        data_type=SettingsType.DEFERRED_IMPORT.value,
        help_text="Class resolved lazily on access.",
    )
    SINGLETON_OBJ = Settings(
        default="core.tests.utils.test_app_settings._DummyService",
        data_type=SettingsType.SINGLETON_IMPORT.value,
        help_text="Singleton instance cached per resolved class.",
    )


class TestAppSettingsTypes:
    """Tests covering IMPORT, DEFERRED_IMPORT, and SINGLETON_IMPORT behavior."""

    def test_deferred_import_returns_imported_class(self):
        """
        DEFERRED_IMPORT resolves lazily to the imported class itself.
        """
        instance = _SampleAppSettings()

        assert instance.LAZY_CLASS is _DummyService

    def test_singleton_import_caches_single_instance(self):
        """
        SINGLETON_IMPORT instantiates the class once and returns the same instance.
        """
        instance = _SampleAppSettings()

        first = instance.SINGLETON_OBJ
        second = instance.SINGLETON_OBJ

        assert isinstance(first, _DummyService)
        assert first is second

    def test_singleton_import_respects_override_settings(self):
        """
        override_settings swaps SINGLETON_IMPORT to the overridden class singleton and restores cleanly.
        """
        instance = _SampleAppSettings()
        original = instance.SINGLETON_OBJ

        with override_settings(
            CORE_TEST_APP_SETTINGS={"SINGLETON_OBJ": _AlternateDummyService}
        ):
            overridden = instance.SINGLETON_OBJ
            assert isinstance(overridden, _AlternateDummyService)
            assert overridden is instance.SINGLETON_OBJ

        assert instance.SINGLETON_OBJ is original

    def test_invalid_dotted_path_raises_app_setting_exception(self):
        """
        Malformed import strings fail fast during descriptor validation.
        """
        with pytest.raises(AppSettingException, match="Invalid dotted import path"):
            Settings(
                default="not_a_dotted_path",
                data_type=SettingsType.SINGLETON_IMPORT.value,
            )

    def test_none_only_allowed_for_import_settings(self):
        """
        None is permitted for IMPORT variants and rejected for concrete or MODEL_IMPORT types.
        """
        opt_import = Settings(default=None, data_type=SettingsType.IMPORT.value)
        assert opt_import.default is None

        with pytest.raises(InvalidTypeError):
            Settings(default=None, data_type=bool)

        with pytest.raises(InvalidTypeError):
            Settings(default=None, data_type=SettingsType.MODEL_IMPORT.value)

    def test_model_import_validation(self):
        """
        MODEL_IMPORT validates registered model labels and rejects invalid ones.
        """
        valid = Settings(
            default="users.User", data_type=SettingsType.MODEL_IMPORT.value
        )
        assert valid.default == "users.User"

        with pytest.raises(AppSettingException):
            Settings(
                default="nonexistent.MissingModel",
                data_type=SettingsType.MODEL_IMPORT.value,
            )

        with pytest.raises(InvalidTypeError):
            valid.validate(object())

    def test_import_rejects_primitive_non_string_values(self):
        """
        IMPORT settings reject non-string primitive values like integers.
        """
        with pytest.raises(InvalidTypeError):
            Settings(default=123, data_type=SettingsType.IMPORT.value)


class TestCoreServicesBaseExports:
    """Sanity checks for BaseService and BaseServiceContract."""

    def test_base_service_contract_runs_clean_and_normalizes(self):
        """BaseServiceContract invokes field _clean_ hooks and normalizes to JSON-safe dict."""
        import dataclasses  # noqa: PLC0415
        from enum import Enum  # noqa: PLC0415

        class _Color(Enum):
            RED = "red"

        @dataclasses.dataclass
        class _Contract(BaseServiceContract):
            name: str
            color: _Color = _Color.RED

            def _clean_name(self, value: str) -> str:
                return value.strip()

        contract = _Contract(name="  alice  ")
        assert contract.name == "alice"
        assert contract.to_dict() == {"name": "alice", "color": "red"}

    def test_base_service_accepts_no_integration(self):
        """Concrete BaseService subclass sets _integration to None when omitted."""

        class _ConcreteService(BaseService):
            pass

        service = _ConcreteService()
        assert service._integration is None
