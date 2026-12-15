# Issue #68: `auth_view.jinja` Blocks & `CoreTemplateView` Language/Label Support — Analysis

**Branch:** `feature/68-auth-template-blocks-and-lang-context`
**Issue:** https://github.com/singhjot85/core-common-django-apps/issues/68

> **Scope decision (approved):** Fulfill only the `core/views/auth_view.jinja` modularization and Jinja2 extension blocks (`meta`, `title`, `favicon`, `fonts`, `styles`, `extra_head`, `auth_desktop`, `auth_mobile`, `authentication_card`, `authentication_navbar`, `authentication_form`, `authentication_footer`, `scripts`, `extra_scripts`), moving `navbar.jinja`, `form.jinja`, and `footer.jinja` to `core/templates/core/components/auth/`, adding the mobile brand chip (and hiding `.auth-hero-panel` on `< 1024px`) per `local_data/ux_mockups/login-mobile.html`, and removing template rendering tests from `test_jinja2_templates.py`. Reject `CoreTemplateView` language cookie / `labels_by_lang` changes and per-language JSON resolution in `labels.py`.

## 1. Neutrality Check
- Issue is host-neutral (no host product names, domain terms, host paths, or secrets).
- Proposed extension points (`{% block %}` hooks, `persist_language_cookie`, `include_all_language_labels`, per-language JSON files) are generic to any Django + Jinja2 host.

## 2. Phase 1 Analysis

- **Input and output:**
  - *Inputs:*
    1. `core/templates/core/views/auth_view.jinja` (extended by host templates via `{% extends "core/views/auth_view.jinja" %}`).
    2. `CoreTemplateView` / `CoreTemplateContextMixin` (`?lang=`, `LANGUAGE_COOKIE_NAME` / `django_language` cookies, `SUPPORTED_LANGUAGES`, `include_labels`, `include_all_language_labels`, `persist_language_cookie`).
    3. `TEMPLATE_LABELS_FILES[interface_type]` (single JSON file path, directory of `<lang>.json` files, or `{lang: path}` mapping).
  - *Outputs:*
    1. Identical default HTML output for `auth_view.jinja` when no blocks are overridden, plus 7 named Jinja2 blocks: `extra_head`, `extra_scripts`, `auth_mobile`, `authentication_card`, `authentication_navbar`, `authentication_form`, `authentication_footer`.
    2. Opt-in `persist_language_cookie: bool = True` in `CoreTemplateView.render_to_response()`, writing `settings.LANGUAGE_COOKIE_NAME` (and `"django_language"` if distinct), plus fallback read of `"django_language"` in `_resolve_language()`.
    3. Opt-in `include_all_language_labels: bool = False` in `CoreTemplateContextMixin`, injecting `labels_by_lang: dict[str, LabelDict]` for all codes in `SUPPORTED_LANGUAGES`.
    4. Cached JSON label loading via `functools.lru_cache` supporting single-file, directory (`<lang>.json`), and per-language dict (`{lang: path}`).
- **Reuse vs new:**
  - Reuse existing `CoreTemplateContextMixin`, `CoreTemplateView`, `LabelDict`, `resolve_labels`, and `get_json_template_labels`. No new classes or apps needed.
- **Database:** N/A (no model or migration changes; `USE_DB_TEMPLATE_LABELS` behavior unchanged).
- **Caching, async, cron:**
  - Use `functools.lru_cache` for reading JSON label files from disk (`_read_json_file(path_str)`) so repeated requests across languages do not re-read/re-parse JSON files on every request. (Keep `get_json_template_labels` signature backward-compatible.)
- **Failure policy per case:**
  - Missing `TEMPLATE_LABELS_FILES[interface_type]` or missing file continues to raise `FileNotFoundError` (existing contract).
  - Invalid JSON or non-dict payload continues to raise `ValueError`.
  - Invalid `?lang=` not in `SUPPORTED_LANGUAGES` is ignored (falls back to cookie / `LANGUAGE_CODE`, no cookie written).
- **Retries / Logging:** N/A.
- **Tenancy:** N/A (template views and label resolution run in the active request schema; `TenantBranding` lookup in `get_branding_context()` is unchanged).
- **Data:** N/A (no fixtures or dev seed JSON).
- **Settings:** No new Django settings keys. Uses existing `LANGUAGE_COOKIE_NAME`, `SUPPORTED_LANGUAGES`, `LANGUAGE_CODE`, `TEMPLATE_LABELS_FILES`, `USE_DB_TEMPLATE_LABELS`.
- **Libraries vs utils:** Stays in `core/utils/views/template.py`, `core/utils/views/labels.py`, and `core/templates/core/views/auth_view.jinja`.
- **Backup need:** N/A (no migrations or DB mutations).
- **Docs impact:**
  - Update `core/templates/Readme.md` and `AGENTS.md` rule 14 (document `auth_view.jinja` extension blocks and the `common.css` / `mobile.css` / `desktop.css` CSS convention).
  - Update `core/utils/Readme.md` (document `persist_language_cookie`, `include_all_language_labels`, `labels_by_lang`, and per-language JSON support).

## 3. Open Points & Recommendations

1. **Placement of `{% block auth_mobile %}` and `{% block authentication_card %}` in `auth_view.jinja`:**
   - *Recommendation:* Place `{% block auth_mobile %}{% endblock auth_mobile %}` inside `<main class="auth-layout">` before/around the panels (or at the top of `<section id="auth-gateway">`), and wrap `<header class="auth-nav-header">`, `<div class="auth-card">`, and `<footer class="auth-footer-links">` inside `{% block authentication_card %}` (keeping `<section id="auth-gateway" ...>` outside so JS `data-*` attributes stay intact even if `authentication_card` is overridden).
2. **`auth_view.jinja` `{% set ... %}` scope with Jinja2 `{% extends %}`:**
   - In Jinja2, top-level `{% set %}` statements in a parent template are evaluated, so `labels`, `project_label`, `active_method`, `active_tab`, `current_auth_mode` remain available inside overridden blocks (`authentication_card`, `authentication_form`, etc.) as long as `auth_view.jinja` keeps them at top level (outside blocks).
   - *Recommendation:* Keep all top-level `{% set %}` declarations above `<!DOCTYPE html>` and `{% block authentication_card %}` so child templates overriding any block can reference `labels`, `project_label`, etc.
3. **`get_json_template_labels()` with per-language JSON files:**
   - *Recommendation:* Add an optional `language: str | None = None` parameter to `get_json_template_labels(interface_type, file_path=None, language=None)` (default `None` preserves 100% backward compatibility). When `TEMPLATE_LABELS_FILES[interface_type]` is a `dict` (mapping `lang -> path`) or a directory path (`<dir>/<lang>.json`), load the target language file (falling back to `"en"` if that language file is missing); when it's a single JSON file, return its dict as before. Cache file reads with `@functools.lru_cache(maxsize=64)`.
