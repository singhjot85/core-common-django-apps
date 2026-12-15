# Issue #69: Persist Authenticated User Language Preference to DB — Analysis

**Branch:** `feature/69-persist-language-preference`
**Issue:** https://github.com/singhjot85/core-common-django-apps/issues/69

> **Design decision (approved):** Reuse `UserCustomerAdapter` (`core.apps.users.app_settings.CUSTOMER_ADAPTER`) instead of Django signals. Add `UserCustomerAdapter.set_preference(user, code, value)` in `core/apps/crm/adapters/user_creation_adapter.py` and call it from `SetLanguageView._handle()` when authenticated, alongside the existing `settings.LANGUAGE_COOKIE_NAME` cookie.

## 2. Phase 1 Analysis

- **Input and output:**
  - *Input:* `POST` or `GET /set-language/` (`SetLanguageView._handle`) with valid `lang` in `SUPPORTED_LANGUAGES` and `request.user`.
  - *Output:* Sets `settings.LANGUAGE_COOKIE_NAME` cookie and redirects (existing behavior). When `request.user` is authenticated, emits `ui_language_changed` signal; `crm` receiver upserts `CustomerPreference(customer, preference_type=<code="language">, value=lang)` in the active tenant schema.
- **Reuse vs new:**
  - Reuse `SetLanguageView`, `Customer`, `CustomerPreference`, `CustomerPreferenceType`, and existing fixture `core/apps/crm/fixtures/customer_preference_type/language.json`.
  - New: `ui_language_changed` signal in `core/utils/views/template.py` (or `signals.py`), and `core/apps/crm/receivers.py` connected in `CrmConfig.ready()`.
- **Database:** No new models or migrations. Upserts `CustomerPreference` (`unique_together = [("customer", "preference_type")]`).
- **Caching, async, cron:** N/A (lightweight synchronous DB upsert on explicit user action; no network I/O).
- **Failure policy per case:**
  - Unauthenticated user: cookie-only; signal not emitted (or no-op).
  - Public schema (`connection.schema_name == get_public_schema_name()`): CRM receiver returns early without querying tenant-only CRM tables.
  - Missing `Customer` for user or missing `CustomerPreferenceType(code="language")`: receiver logs at `debug` and returns without breaking the `/set-language/` redirect.
- **Retries / Logging:** Log `debug` when skipped (missing customer/preference type) or `info` on preference update (user/customer IDs, language, schema name — no PII).
- **Tenancy:** `crm` is a `TENANT_APPS` app. Receiver guards against `public` schema before querying `Customer` / `CustomerPreference`.
- **Data:** Reuses existing `core/apps/crm/fixtures/customer_preference_type/language.json` (`is_fixture=True`).
- **Settings:** No new required settings.
- **Libraries vs utils:** Signal lives in `core/utils/views/`; receiver lives in `core/apps/crm/receivers.py`.
- **Backup need:** N/A (no migrations or data commands).
- **Docs impact:** Update `core/utils/Readme.md` (signal emitted by `SetLanguageView`) and `core/apps/crm/Readme.md` (language preference receiver).

## 3. Open Points & Recommendations

1. **Missing `CustomerPreferenceType(code="language")` in a tenant:**
   - *Recommendation:* Return early and log at `debug` instead of auto-creating `CustomerPreferenceType`, because preference types are production fixtures managed by `CustomerPreferenceTypeSeeder`.
2. **`_resolve_language()` DB fallback when neither `?lang=` nor cookie is present:**
   - *Recommendation:* Keep `_resolve_language()` cookie/query/`LANGUAGE_CODE`-based for now to stay strictly within #69's acceptance criteria and avoid an extra DB query on every uncookied template request (can be added later via a `ui_language_resolve` signal if needed).
