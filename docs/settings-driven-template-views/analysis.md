# Settings-Driven Template Views, Logout, & i18n (#44)

## Analysis

- **Input and output:**
  - `core/utils/views/labels.py`:
    - `LabelDict(backend_labels=None, defaults=None, lang=None)` accepts flat strings or language-keyed dicts (`{"label_name": {"en": "...", "es": "...", "hi": "..."}}`) and resolves `.get(key)` / `[key]` / `.key` for `self.lang` (falling back to `"en"`, then humanized title-case).
    - `resolve_labels(interface_type, backend_labels=None, language=None, file_path=None)` returns a `LabelDict` configured for the resolved language.
  - `core/utils/views/template.py`:
    - `BaseTemplateView` resolves request language (`?lang=` -> language cookie -> `settings.LANGUAGE_CODE`), exposes `current_lang` and `supported_languages`, injects `logout_url`, `landing_page_url`, and `redirect_url` in `add_routing_context()`, passes resolved `lang` to `resolve_labels()`, and persists `?lang=` in a cookie on the response when valid.
    - `SetLanguageView` (`GET`/`POST` `lang`) validates against `SUPPORTED_LANGUAGES`, sets language cookie(s), and redirects safely to `next` / `HTTP_REFERER` / `"/"`.
  - `core/apps/users/api/template_views.py`:
    - `BaseAuthTemplateView` derives `initial_method` (`"otp"` when `ENABLE_PASSWORD_LOGIN=False` and `ENABLE_OTP_LOGIN=True`), gates `social_urls` on `app_settings.ENABLE_SOCIAL_LOGIN`, and handles authenticated-user redirects via `redirect_authenticated_user = True` (disabled on `ForgotPasswordView` if desired, enabled on `LoginView`, `SignupView`, `RegisterView`).
    - `LogoutView` calls `django.contrib.auth.logout(request)`, clears auth cookies via `JWTCookieAuthenticationMiddleware.clear_auth_cookies(response)`, and redirects safely to `next` or `ui-login`.
  - `core/config/urls/template_urls.py`: registers `logout/` (`ui-logout`) and `set-language/` (`set-language`).
- **Reuse vs new:**
  - Reuses `JWTCookieAuthenticationMiddleware.clear_auth_cookies`, `get_auth_redirect_url`, `app_settings.ENABLE_PASSWORD_LOGIN` / `ENABLE_OTP_LOGIN` / `ENABLE_SOCIAL_LOGIN`, `Configuration.get_configuration`, and `url_has_allowed_host_and_scheme`.
  - Moves `core/utils/views.py` -> `core/utils/views/template.py` (with `core/utils/views/__init__.py` re-exporting `BaseTemplateView`) and `core/utils/labels.py` -> `core/utils/views/labels.py`.
- **Database:** No schema changes or migrations. Reads existing `Configuration` (`<module>_template_label`) via `get_configuration_model().get_configuration()`.
- **Caching, async, cron:** N/A — synchronous view rendering; `Configuration.get_configuration()` already handles its own caching.
- **Failure policy per case:**
  - Invalid/unsupported `lang` in `?lang=` or `SetLanguageView`: ignore and fall back to cookie / `LANGUAGE_CODE` (do not crash or set invalid cookie).
  - Unsafe `next` / `HTTP_REFERER` redirect: reject via `url_has_allowed_host_and_scheme` and fall back to safe default (`"/"` or `ui-login`).
  - Missing DB/file labels: `get_db_template_labels` logs debug and returns `{}` so `LabelDict` falls back to humanized keys.
- **Retries:** N/A (no external I/O or queued tasks).
- **Logging:** Debug/info only (e.g., missing configuration); never log PII or secrets.
- **Tenancy:** Public and tenant-aware (`BaseTemplateView` and `template_urls.py` run in whichever schema handles the request; `Configuration` is tenant-scoped when on a tenant schema). No Celery tasks dispatched.
- **Data:** N/A (no new fixtures or seed JSON required).
- **Settings:**
  - Project-wide in `core/config/settings/base.py`: `SUPPORTED_LANGUAGES` (e.g. `[("en", "English"), ...]`), `LANGUAGE_COOKIE_NAME` (e.g. `"django_language"`), `TEMPLATE_LABELS_FILE` (optional JSON path, default `None`).
  - App-level in `core/apps/users/app_settings.py`: `ENABLE_PASSWORD_LOGIN`, `ENABLE_OTP_LOGIN`, `ENABLE_SOCIAL_LOGIN` already exist.
- **Libraries vs utils:** Stays in `core/utils/views/` (`template.py`, `labels.py`) as explicitly requested by the user.
- **Backup need:** No — no migrations or data mutations.
- **Docs impact:** Update `core/utils/Readme.md`, `core/apps/users/Readme.md`, `core/templates/Readme.md`, and `core/config/urls/Readme.md` if documented paths/URLs/settings change.

## Approved Decisions

1. **Cleanup:** Remove `core/utils/views.py` and `core/utils/labels.py` after moving all logic to `core/utils/views/template.py` and `core/utils/views/labels.py`; update all internal callers.
2. **Empty translation fallback:** `extract_label_for_language` treats empty string `""` as missing and falls back to `"en"` (`value.get(language) or value.get("en")`).
3. **DB vs JSON precedence:** Add `USE_DB_TEMPLATE_LABELS` flag in `ConfigurationsSettings` (`core/apps/configurations/app_settings.py`, default `True`). A JSON label file is always required; when `USE_DB_TEMPLATE_LABELS` is `True`, DB `Configuration` takes precedence per-key and falls back to JSON for missing keys. When `False`, only JSON + backend overrides are used.
4. **Cookie & redirect security:** Use `settings.LANGUAGE_COOKIE_NAME` (default `"django_language"`) and validate `next` / `HTTP_REFERER` with `url_has_allowed_host_and_scheme`.
5. **Authenticated redirect scope:** `redirect_authenticated_user = True` on `BaseAuthTemplateView` (`LoginView`, `SignupView`, `RegisterView`); `False` on `ForgotPasswordView`.
6. **Logout cookies:** Call `django.contrib.auth.logout(request)` and `JWTCookieAuthenticationMiddleware.clear_auth_cookies(response)`.
