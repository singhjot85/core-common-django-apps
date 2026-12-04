"""
Unit tests for ``core.utils.app_settings`` descriptor resolution and types.
"""

import pytest
from django.test import override_settings

from core.services.base import BaseService, BaseServiceLogAdapter
from core.utils.app_settings import BaseSettings, Settings, SettingsType
from core.utils.app_settings.base import AppSettingException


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


class TestCoreServicesBaseExports:
    """Sanity checks for BaseService and BaseServiceLogAdapter."""

    def test_base_log_adapter_cannot_be_instantiated_directly(self):
        """
        BaseServiceLogAdapter requires concrete ``record`` implementation.
        """
        with pytest.raises(TypeError):
            BaseServiceLogAdapter()

    def test_base_service_cannot_be_instantiated_directly_or_accepts_adapter(self):
        """
        Concrete BaseService subclass stores injected log_adapter.
        """

        class _ConcreteAdapter(BaseServiceLogAdapter):
            def record(self, *args, **kwargs):
                return "recorded"

        class _ConcreteService(BaseService):
            pass

        adapter = _ConcreteAdapter()
        service = _ConcreteService(log_adapter=adapter)
        assert service.log_adapter is adapter
