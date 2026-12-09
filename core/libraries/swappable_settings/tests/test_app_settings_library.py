"""
Unit tests for ``core.libraries.swappable_settings``:
- LazyDynamicChoices and interface_types autodiscovery
- ErrorCodes, ErrorDefinition, LazyErrorCodes, CoreException, CoreValidationException, and handle_core_exception
- Configuration JSON schema validation via django-jsonform
"""

import types
from unittest.mock import MagicMock, patch

import pytest
from django.db.models import TextChoices
from django.test import override_settings

from core.config.api_exception_handler import api_exception_handler
from core.exceptions import CoreException, CoreValidationException
from core.libraries.swappable_settings import (
    AppSettingException,
    BaseSettings,
    Configuration,
    ErrorCodes,
    ErrorDefinition,
    Settings,
    SettingsType,
    TupleEnum,
)


class _SampleInterfaceChoices(TextChoices):
    SAMPLE_INTERFACE = "sample_interface", "Sample Interface"


class _SampleTupleChoices(TupleEnum):
    ALPHA = ("alpha", "Alpha")


class _SampleErrorCodes(ErrorCodes):
    PWD001 = ErrorDefinition(
        display_msg="Something went wrong",
        tech_msg="User is not valid",
    )
    PWD002 = ErrorDefinition(display_msg="", tech_msg="Internal only")


class TestLazyDynamicChoices:
    """Tests for LazyDynamicChoices and interface_types.py autodiscovery."""

    def test_contribute_text_choices_and_tuple_enum(self, lazy_choices):
        """LazyDynamicChoices accepts TextChoices, TupleEnum, and dict."""
        lazy_choices.contribute(_SampleInterfaceChoices)
        lazy_choices.contribute(_SampleTupleChoices)
        lazy_choices.contribute({"custom_key": "Custom Label"})

        assert lazy_choices.SAMPLE_INTERFACE == "sample_interface"
        assert lazy_choices.ALPHA == "alpha"
        assert lazy_choices.custom_key == "custom_key"
        assert ("sample_interface", "Sample Interface") in lazy_choices.choices
        assert "sample_interface" in lazy_choices.values

    def test_base_settings_loads_interface_types_module(
        self, clean_interface_type_choices
    ):
        """BaseSettings.load_interface_types contributes TextChoices from interface_types.py."""
        fake_module = types.ModuleType("fake_interface_types")
        fake_module._SampleInterfaceChoices = _SampleInterfaceChoices

        class DummySettings(BaseSettings):
            SETTINGS_KEY = "DUMMY_INTERFACE_SETTINGS"
            FLAG = Settings(default=True, data_type=bool)

        with patch(
            "core.libraries.swappable_settings.base_settings.load_file_from_package",
            side_effect=lambda name, target_class=None: (
                fake_module if name == "interface_types" else None
            ),
        ):
            DummySettings()

        assert clean_interface_type_choices.SAMPLE_INTERFACE == "sample_interface"


class TestErrorCodesAndCoreException:
    """Tests for ErrorCodes, ErrorDefinition, CoreException, CoreValidationException, and handler."""

    def test_error_definition_formats_message_and_preserves_tech_msg(self):
        """CoreException formats '{code} - {display_msg}' and retains tech_msg."""
        exc = CoreException(_SampleErrorCodes.PWD001, status_code=422)

        assert str(exc) == "PWD001 - Something went wrong"
        assert exc.error_code == "PWD001"
        assert exc.display_msg == "Something went wrong"
        assert exc.tech_msg == "User is not valid"
        assert exc.status_code == 422

    @override_settings(
        DEFAULT_ERROR_CODE="UNKWN0001",
        DEFAULT_ERROR_MSG="An unexpected error occurred.",
    )
    def test_error_definition_without_display_msg_uses_default_error_msg(self):
        """Empty display_msg falls back to DEFAULT_ERROR_MSG."""
        exc = CoreException(_SampleErrorCodes.PWD002)

        assert str(exc) == "PWD002 - An unexpected error occurred."
        assert exc.tech_msg == "Internal only"

    @override_settings(
        DEFAULT_ERROR_CODE="UNKWN0001",
        DEFAULT_ERROR_MSG="An unexpected error occurred.",
        DEFAULT_VALIDATION_ERROR_MSG="Validation failed.",
    )
    def test_core_validation_exception_defaults_to_404_and_validation_msg(self):
        """CoreValidationException defaults to status_code=404 and DEFAULT_VALIDATION_ERROR_MSG."""
        exc = CoreValidationException(tech_msg="Missing record")

        assert exc.status_code == 404
        assert exc.error_code == "UNKWN0001"
        assert str(exc) == "UNKWN0001 - Validation failed."
        assert exc.tech_msg == "Missing record"

    def test_lazy_error_codes_contribute_and_autodiscovery(
        self, lazy_error_codes, clean_global_error_codes
    ):
        """BaseSettings.load_error_codes contributes ErrorCodes subclasses to error_codes."""
        lazy_error_codes.contribute(_SampleErrorCodes)
        assert lazy_error_codes.PWD001.display_msg == "Something went wrong"

        fake_module = types.ModuleType("fake_error_codes")
        fake_module.ERROR_CODES = _SampleErrorCodes

        class DummyErrSettings(BaseSettings):
            SETTINGS_KEY = "DUMMY_ERR_SETTINGS"
            FLAG = Settings(default=True, data_type=bool)

        with patch(
            "core.libraries.swappable_settings.base_settings.load_file_from_package",
            side_effect=lambda name, target_class=None: (
                fake_module if name == "error_codes" else None
            ),
        ):
            DummyErrSettings()

        assert clean_global_error_codes.PWD001.tech_msg == "User is not valid"

    def test_api_exception_handler_delegates_to_handle_core_exception(self):
        """api_exception_handler returns code + display detail and logs tech_msg."""
        exc = CoreException(_SampleErrorCodes.PWD001, status_code=403)
        with patch("core.libraries.swappable_settings.errors.LOGGER.error") as mock_log:
            response = api_exception_handler(exc, context={"view": MagicMock()})

        assert response.status_code == 403
        assert response.data == {
            "detail": "PWD001 - Something went wrong",
            "code": "PWD001",
        }
        mock_log.assert_called_once()


class TestConfigurationSchemaValidation:
    """Tests for Configuration JSON schema validation via django-jsonform."""

    def test_requires_validation_without_schema_raises(self):
        """Configuration(requires_validation=True) without schema fails fast."""
        with pytest.raises(AppSettingException, match="schema"):
            Configuration(
                default={"a": 1},
                interface_type="sample_interface",
                data_type=dict,
                requires_validation=True,
                schema=None,
            )

    def test_valid_and_invalid_payloads_against_schema(self):
        """Validates default and overridden raw values at startup against JSON schema."""
        schema = {
            "type": "object",
            "properties": {
                "retries": {"type": "integer", "minimum": 1},
            },
            "required": ["retries"],
        }

        class ValidSchemaSettings(BaseSettings):
            SETTINGS_KEY = "VALID_SCHEMA_SETTINGS"
            RETRY_CFG = Configuration(
                default={"retries": 3},
                interface_type="sample_interface",
                data_type=dict,
                requires_validation=True,
                schema=schema,
            )

        with patch(
            "core.libraries.swappable_settings.get_configuration_model",
            return_value=MagicMock(),
        ):
            ValidSchemaSettings()

            with (
                override_settings(VALID_SCHEMA_SETTINGS={"RETRY_CFG": {"retries": 0}}),
                pytest.raises(
                    AppSettingException, match="JSON schema validation failed"
                ),
            ):
                ValidSchemaSettings()

    def test_settings_type_import_still_works(self):
        """Basic Settings descriptor works from core.libraries.swappable_settings."""

        class BasicLibSettings(BaseSettings):
            SETTINGS_KEY = "BASIC_LIB_SETTINGS"
            CLS = Settings(
                default="core.libraries.swappable_settings.lazy_objects.error_codes.ErrorDefinition",
                data_type=SettingsType.IMPORT.value,
            )

        assert BasicLibSettings().CLS is ErrorDefinition
