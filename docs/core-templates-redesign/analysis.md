# Core Templates Redesign — Analysis

## Summary
Tear down all legacy UI Jinja templates (`core/templates/core/`, `core/apps/crm/templates/`, `core/apps/tenants/templates/`) and legacy UI static assets while keeping admin templates (`core/libraries/swappable_settings/templates/admin/...`). Rebuild the core authentication UI cleanly from `local_data/ux_mockups/main.html` using modular Jinja2 micro-components (`micros/`), auth method cards (`cards/`), externalized CSS tokens (`variables.css`, `style.css`), and externalized JS (`auth_view.js`).

## Analysis

- **Input and output:**
  - Input: `BaseAuthTemplateView` and subclasses (`core/apps/users/api/template_views.py`) context (`auth_urls`, `otp_urls`, `social_urls`, `legal_urls`, `branding`, `labels`, `redirect_url`, `initial_tab`, `initial_method`, `auth_mode`).
  - Output: Rendered `core/views/auth_view.jinja` page implementing the split-screen Workspace authentication UI from `local_data/ux_mockups/main.html` (Password, Email OTP, Phone OTP tabs; Sign In / Sign Up segmented toggle; Social SSO buttons; i18n labels).
- **Reuse vs new:**
  - Reuse: `BaseAuthTemplateView` / `CoreTemplateView`, `resolve_labels`, `variables.css` (updated with mockup palette & typography tokens), `core/libraries/swappable_settings/templates/admin/swappable_settings/constance_change_list.html`.
  - Remove: all legacy templates in `core/templates/core/`, `core/apps/crm/templates/`, `core/apps/tenants/templates/`, and legacy CSS/JS (`components.css`, `base.css`, `core.js`, `service.js`); update `sample_project/templates/` (`dashboard.jinja`, `public_dashboard.jinja`) or remove legacy macro imports if they depend on torn-out macros.
  - New:
    - `core/static/core/css/variables.css`, `core/static/core/css/style.css`
    - `core/static/core/js/views/auth_view.js`
    - `core/templates/core/components/micros/` (`text_input.jinja`, `otp_input.jinja`, `button.jinja`, `checkbox.jinja`)
    - `core/templates/core/components/cards/` (`password_auth_card.jinja`, `email_auth_card.jinja`, `phone_auth_card.jinja`)
    - `core/templates/core/views/auth_view.jinja` (and `core/templates/core/base.jinja` minimal HTML shell if shared, or self-contained `auth_view.jinja`)
- **Database:** None.
- **Caching, async, cron:** None.
- **Failure policy:** API calls from `auth_view.js` handle non-2xx responses with inline error banners without exposing stack traces; CSRF token read from cookie/hidden `csrf_token`.
- **Logging:** None added.
- **Tenancy:** Works identically in both `public` and tenant schemas (`branding` and `labels` come from `CoreTemplateContextMixin`).
- **Data:** Uses existing `users_template_label` labels & `branding` context.
- **Settings:** No new settings; `BaseAuthTemplateView.template_name` updates to `"core/views/auth_view.jinja"`.
- **Libraries vs utils:** Template/static assets only.
- **Backup need:** Not needed (no DB migrations or data mutations).
- **Docs impact:** Update `core/templates/Readme.md`, `core/apps/users/Readme.md`, and `AGENTS.md` (if legacy template notes in section 9 change).

## Open Points & Recommendations
1. **`core/static/core/...` vs `core/static/...` namespace:**
   - *Recommendation:* Keep `core/static/core/css/...` and `core/static/core/js/views/...` (matching Django staticfiles app-namespacing so `static('core/css/style.css')` doesn't collide with host `static/css/style.css`).
2. **Micro-component JS vs strict no-inline-JS rule (`AGENTS.md` rule 14):**
   - *Recommendation:* Keep all JS externalized in `core/static/core/js/views/auth_view.js` (or `core/static/core/js/micros/*.js`) using `data-*` attributes on micro-components so zero inline `<script>` tags exist, complying with `AGENTS.md` rule 14 and CSP best practices. (Alternatively, embed small `<script>` blocks inside micro-components if preferred.)
3. **`login.jinja` vs `auth_view.jinja` & Phone OTP card:**
   - *Recommendation:* Use `core/templates/core/views/auth_view.jinja` as the main view template (matching `views/auth_view.jinja` in the tree and `BaseAuthTemplateView`), and split OTP into `email_auth_card.jinja` and `phone_auth_card.jinja` (plus `password_auth_card.jinja`), all wired into `auth_view.jinja`. (If you also want a `login.jinja` wrapper/alias, let me know.)
4. **`sample_project/templates/` (`dashboard.jinja`, `public_dashboard.jinja`) & legacy template tests:**
   - *Recommendation:* Remove/rewrite `core/tests/templates/test_jinja2_templates.py` tests for torn-out legacy templates (replacing with tests for the new `micros/`, `cards/`, and `auth_view.jinja`), and update `sample_project/templates/dashboard.jinja` & `public_dashboard.jinja` so they don't fail referencing removed `core/components/common/*` macros.
