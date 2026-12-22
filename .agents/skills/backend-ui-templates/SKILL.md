---
name: backend-ui-templates
description: Load before creating or changing any server-rendered UI - Jinja templates, page CSS/JS, label JSON, static assets, or frontend API helpers. Defines scope limits, layout, small reviewable units, labels/i18n, no fictional data, tracing UI choices through the backend, map/geolocation workflows, caching safety, and the review handoff. Not for API design or Python view logic.
---

# Backend-served UI (Jinja)

The UI is a thin shell over the API, served by the backend until a later move to a SPA. Keep logic in the API and keep the shell easy to replace. In Tier M/L tasks (`backend-feature-lifecycle`), the planner runs Step 0 and backend tracing during planning; the implementer builds the UI and writes review-guide notes into `Handoff notes`; the tester/finisher follows the Testing rules below.

## Scope (hard limits)
- UI work changes `.jinja` templates, CSS, JS, label JSON and static assets. It does **not** change Python services, serializers, models or API contracts. If the UI needs a backend change, stop, say what and why, and ask — that becomes its own approved plan. Optional UI inputs (for example a filter) must not leak into existing serializers or services.
- Edit only the namespace of the repo you are in. A host never edits core's templates; extend core's base or views instead.
- A design screenshot is a visual reference only. Do not ship its names, copy, data or branding.

## Step 0: Inspect before writing
Read, in this order, and reuse what exists:
1. `core/templates/Readme.md` and the template/layout you will extend (for example `core/templates/core/views/auth_view.jinja`).
2. The label mechanism: `core/utils/views/labels.py`, `CoreTemplateContextMixin.template_label_interface_type`, `settings.TEMPLATE_LABELS_FILES`, and an existing label JSON file (for example `core/apps/users/fixtures/configuration/users_template_label.json`).
3. `variables.css` tokens and existing JS controllers (for example `core/static/core/js/views/auth_view.js`).
4. The API contracts the page will call (serializers, routes, OpenAPI).
5. One existing, similar view as the pattern to copy.

Before generating markup (Tier S) or before finalizing `handoff.md` (Tier M/L), tell the user in 3-5 lines what you will reuse and what is genuinely new. If you are about to build something an existing mechanism already does (labels, routing, API helpers), stop and use the existing one.

## Layout & CSS segregation
```
templates/<namespace>/              # namespace = "core", "<app>", or host namespace
  components/                       # reusable macros
  views/<view-name>/
    <name>_view.jinja               # full page (extends a base/view)
    <name>_page.jinja               # page-level section/state (included)
static/<namespace>/
  css/variables.css                 # design tokens (no per-view overrides)
  css/<view-name>/
    common.css                      # shared base rules, tokens, components
    mobile.css                      # media="(max-width: 1023px)"
    desktop.css                     # media="(min-width: 1024px)"
  js/
    services/                       # API fetch/CSRF/error helpers (when present)
    views/<page>.js                 # page controller: DOM and UI state only
```
- Segregate CSS into `common.css`, `mobile.css` (`max-width: 1023px`), and `desktop.css` (`min-width: 1024px`) for all Jinja2 UI templates (exception: Django Admin templates).

## Small, reviewable units
- One template file per UI state or section; a page file composes them with `{% include %}`. Soft cap ~150 lines per template; split before it grows.
- Hooks between template and JS are `data-` attributes, never styling classes. Keep them stable and listed in a comment at the top of the page controller.
- One concern per change: do not mix a new section, a refactor and a style pass in one diff.

## Content rules
- **No fictional data.** No mock addresses, trips, names, prices or success messages. Every data area has loading, empty and error states driven by the API.
- **All user-visible text through the label system,** including JS-generated text, placeholders, `aria-label`s and error messages. One label file per feature with every language configured in `SUPPORTED_LANGUAGES` / the feature's label JSON. Brand name comes from branding or labels, never typed in a template.
- Audit new copy against the label file before finishing: every key present in every configured language.
- TODO comments state a generic extension point (for example "pluggable search adapter"), never product names.

## Styling and scripts
- Tokens only: `var(--color-*)`, `var(--spacing-*)`. No hex colors, no inline `style`, no inline JS. Data handed to JS goes in `data-` attributes only (no `<script>` data islands).
- Reuse existing components and macros before adding CSS.
- API calls go through dedicated JS service/fetch helpers; templates never contain hardcoded API URLs or fetch logic (URLs arrive via `data-` attributes built with `url()`).
- Third-party libraries are vendored in the project's static folder, never loaded from a CDN. (Known legacy exception: Google Fonts links in `core/templates/core/views/auth_view.jinja`.)

## Trace every UI choice through the backend
Before building, write one line per interactive element: **UI action -> API call -> what is saved -> where that value is used next.**
- If a choice changes what is saved or which ID is used, ask the user with the downstream consequence spelled out, not as a visual option.
- A control that only changes the screen (a marker, a toggle) must be called out as visual-only.

## Workflow checklists for interactive widgets
- **Maps and geolocation:** permission states (prompt, granted, denied), default or locked mode, unlock action, pin confirmation (a provisional marker is not an address), saved address ID, matching radius, tile-load failure text, touch behaviour on mobile.
- **Forms:** validation errors from the API shown per field, submit disabled while loading, double-submit blocked, empty and error states.
- **Lists:** loading, empty, error, pagination.

## Caching and deployment
- Static assets are served with long cache lifetimes, so asset URLs must be versioned (hash or version in the URL) when served behind caching proxies. Template and JS ship together; stale cached JS against new markup breaks the hooks contract.
- Rendered HTML is per-user, per-tenant and per-language (CSRF, auth state, branding, labels). It must not be cached shared: `Cache-Control: private` or `no-store`.
- Never put tenant-specific values in a shared cached static file. If tokens vary per tenant, they come from a per-tenant source (rendered with the page or a tenant-scoped URL), not a shared `variables.css`.

## Testing
- Do not assert rendered HTML or layout in tests. Visual review is the validation.
- Do test the API contracts the UI depends on (`backend-pytest`, `backend-e2e-test`), including tenant isolation and any new endpoint behaviour the flow needs.
- Optional: one smoke test confirming the page view renders without a template error.

## Verification and handoff
You cannot see the page (do not run headless screenshots). Never write that a layout "works", "looks right" or "is fixed". What you can claim: files render, hooks exist, strings are in the label file, tokens are used.

Finish with a **review guide** for the user (or in `Handoff notes` for Tier M/L):
- URL(s) and prerequisites (user, tenant, data).
- States to check: loading, empty, error, populated; each language.
- Widths: 375, 768, 1280.
- Interactions to try, including permission denied and network or tile failure.
- Browser console clean.

Then report: files changed grouped by slice, the backend contract assumed, what was **not** verified, and TODOs added.

## Commits
Follow `vcs-workflow`. Each commit is a working slice (a section with its template, CSS, JS and labels together), not "all CSS" or "all JS".

## Checklist
- [ ] No Python contract changed; backend needs raised, not patched
- [ ] Existing label, base, token and JS patterns reused
- [ ] Small units; stable `data-` attribute hooks
- [ ] No fictional data; loading, empty and error states exist
- [ ] Every string in the label file, all configured languages
- [ ] Tokens only; no inline JS or style; `data-` attributes only; libraries vendored
- [ ] UI choices traced to saved data and confirmed with the user
- [ ] Review guide written; unverified items stated
