# Issue #72: Auth Login Validator & Post-Auth Redirect Resolver — Analysis

**Branch:** `feature/72-auth-validator-and-redirect-resolver`
**Issue:** https://github.com/singhjot85/core-common-django-apps/issues/72

## 1. Neutrality Check
- Issue is host-neutral (no host product names, domain terms, host paths, or secrets).
- Adds generic callable extension hooks (`AUTH_LOGIN_VALIDATOR`, `AUTH_REDIRECT_RESOLVER`) on `UsersSettings` defaulting to `None`.

## 2. Phase 1 Analysis

- **Input and output:**
  - *Inputs:* `CORE_USERS_SETTINGS["AUTH_LOGIN_VALIDATOR"]` and `CORE_USERS_SETTINGS["AUTH_REDIRECT_RESOLVER"]` (dotted import paths or callables, default `None`); `request` and `user` in `_build_auth_response()` and `BaseAuthTemplateView.dispatch()`.
  - *Outputs:*
    - When `AUTH_LOGIN_VALIDATOR` is set, `_build_auth_response(request, user)` invokes `AUTH_LOGIN_VALIDATOR(request, user)` **before** `login()` and `get_jwt_tokens_for_user(user)`. If it raises `PermissionDenied` / `AuthenticationFailed` / `APIException`, DRF returns the error response without creating a session or issuing JWTs.
    - `get_auth_redirect_url(request, *, only_in_app=True, user=None, resolver=None)` checks explicit safe `next` first, then `resolver(request, user)` (validated via `is_safe_redirect_url`), then `settings.LOGIN_REDIRECT_URL` / `"/"`.
    - Both `_build_auth_response()` and `BaseAuthTemplateView.dispatch()` pass `user` and `app_settings.AUTH_REDIRECT_RESOLVER` to `get_auth_redirect_url()`.
- **Reuse vs new:**
  - Reuse `UsersSettings` (`SettingsType.IMPORT`), `_build_auth_response()`, `BaseAuthTemplateView.dispatch()`, `get_auth_redirect_url()`, and `is_safe_redirect_url()`.
- **Database / Caching / Async / Cron / Tenancy / Data:** N/A (no models, migrations, tasks, or fixtures).
- **Failure policy per case:**
  - `AUTH_LOGIN_VALIDATOR` raises `APIException` (`PermissionDenied`, `AuthenticationFailed`, etc.) -> propagates to DRF exception handler; no session/tokens created.
  - `AUTH_REDIRECT_RESOLVER` returns `None`, `""`, or an unsafe URL (fails `is_safe_redirect_url`) -> falls back to `LOGIN_REDIRECT_URL` / `"/"`.
- **Settings:** `AUTH_LOGIN_VALIDATOR` and `AUTH_REDIRECT_RESOLVER` in `core/apps/users/app_settings.py` (`SettingsType.IMPORT`, `default=None`).
- **Libraries vs utils:** `get_auth_redirect_url()` stays in `core/utils/views/template.py`; `UsersSettings` hooks stay in `core/apps/users/`.
- **Backup need:** N/A.
- **Docs impact:** Update `core/apps/users/Readme.md` and `core/utils/Readme.md`.

## 3. Open Points & Recommendations

1. **`AUTH_LOGIN_VALIDATOR` in `BaseAuthTemplateView.dispatch()`:**
   - `BaseAuthTemplateView` is a Django `TemplateView` (not a DRF `APIView`), so an uncaught DRF `PermissionDenied` / `APIException` in `dispatch()` would produce a 500 instead of a 403.
   - *Recommendation:* Invoke `AUTH_LOGIN_VALIDATOR` in `_build_auth_response()` (covers all API login/signup/OTP/social flows) as required by #72's acceptance criteria, and leave `BaseAuthTemplateView.dispatch()` focused on `AUTH_REDIRECT_RESOLVER` (or let hosts subclass `BaseAuthTemplateView` if they need custom template-level 403 rendering).
2. **`get_auth_redirect_url()` signature:**
   - *Recommendation:* Add optional keyword-only `user: typing.Any = None` and `resolver: typing.Callable[..., str | None] | None = None` to `get_auth_redirect_url()` so `core/utils/views/template.py` stays decoupled from `core.apps.users` and remains 100% backward-compatible.
