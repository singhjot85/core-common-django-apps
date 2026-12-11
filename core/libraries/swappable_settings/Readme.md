# App Settings Library (`core.libraries.swappable_settings`)

Location: [`core/libraries/swappable_settings/`](./__init__.py)

## Purpose
`core.libraries.swappable_settings` provides declarative per-app settings (`Settings`, `Constance`, `Configuration`), runtime choice registries (`LazyDynamicChoices`), declarative error codes (`ErrorCodes`, `ErrorDefinition`, `CoreException`), and database-backed versioned JSON configuration storage (`Configuration`, `ConfigurationSchema`).

## Models
- `AbstractConfiguration` / `Configuration` (`SWAPPABLE_SETTINGS_CONFIGURATION_MODEL`): Versioned JSON payload store scoped by schema and `interface_type`, validated against `ConfigurationSchema` via `validate_configuration()`.
- `AbstractConfigurationSchema` / `ConfigurationSchema` (`SWAPPABLE_SETTINGS_CONFIGURATION_SCHEMA_MODEL`): JSON Schema specifications used for `django-jsonform` admin forms and validation.

## Settings (`core/config/settings/base.py` & `base_models.py`)

| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `SWAPPABLE_SETTINGS_CONFIGURATION_MODEL` | `"swappable_settings.Configuration"` | Swappable configuration model |
| `SWAPPABLE_SETTINGS_CONFIGURATION_SCHEMA_MODEL` | `"swappable_settings.ConfigurationSchema"` | Swappable schema model |
| `DEFAULT_ERROR_CODE` | `"UNKWN0001"` | Fallback error code for `CoreException` |
| `DEFAULT_ERROR_MSG` | `"An unexpected error occurred."` | Fallback message for `CoreException` |
| `DEFAULT_VALIDATION_ERROR_MSG` | `"Validation failed."` | Fallback message for `CoreValidationException` |

## Public API
- `BaseSettings`: Metaclass-backed container; autodiscovers `interface_types.py` (`TextChoices` -> `InterfaceTypeChoices`) and `error_codes.py` (`ErrorCodes` -> `error_codes`) on init.
- `Settings`, `SettingsType`, `Constance`, `Configuration(requires_validation=..., schema=...)`: Descriptor types (`Configuration` validates against `schema` via `django-jsonform` at startup when `requires_validation=True`).
- `LazyDynamicChoices`, `InterfaceTypeChoices`, `get_interface_type_choices()`: Lazy choice registry.
- `ErrorCodes`, `ErrorDefinition`, `error_codes`, `CoreException`, `CoreValidationException(status_code=404)`, `handle_core_exception()`: Structured domain errors.
- `get_configuration_model()`, `get_configuration_schema_model()`: Dynamic model getters.

## Gotchas
- `Configuration.clean()` and `Configuration(BaseDescriptor).resolve()` both call `Configuration.validate_configuration(interface_type, details)`, which validates against the latest active `ConfigurationSchema` row in the database.
- `Configuration.autodiscovery()` only validates default values locally; initial `Configuration` rows are seeded idempotently via `ConfigurationSeeder` (`seed_fixtures`).
