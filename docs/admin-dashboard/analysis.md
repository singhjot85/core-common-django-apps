# Admin dashboard contributions

## Decisions

- The admin settings library owns the public contracts, dashboard assembly, cache reads and writes, and presentation. Apps and hosts own stat definitions, query scopes, permissions, and destinations. The library uses Django and the existing `core.utils.registry.ClassRegistry` infrastructure. Domain dependencies point from providers to the admin library.
- Register provider classes under explicit namespaced keys through separate public and tenant `ClassRegistry` instances. Each concrete provider declares at least one site scope. `AppConfig.ready()` imports the classes without running queries. Each dashboard resolves its scoped providers and evaluates stats during a request. A future dedicated dashboard can select from the same providers without changing their query or cache contracts.
- `BaseAdminStats` contains a namespaced `key`, `label`, `output_type`, `admin_order`, and a `BaseStatsQueryBuilder` subclass. `COUNT` is the first output type. The renderer receives a validated count and its timestamp after the library resolves the stat. A COUNT query uses `.count()` and validates the aggregate; it never serializes every matching row.
- Orders must be unique within each composed dashboard. The library raises a configuration error identifying both stats when orders collide. Validate the layout before evaluating queries or filtering stats for a particular user. Separate public, tenant, or dedicated dashboards can reuse an order.

## Query and cache design

- A `BaseStatsQueryBuilder` describes the model, manager, and `Q` predicate and can override `execute_query()` for request-scoped visibility. Its serializer validates the aggregate output. Keep query construction lazy. Where the changelist applies request-dependent row scoping, the provider must use the same authorized base queryset instead of rebuilding its restrictions with a manager and predicate.
- Resolve and check provider permissions before accessing the cache. The provider owns the filter semantics and uses the same row visibility as the drill-down. The library evaluates `.count()` on a miss or after expiry, then caches the integer and the time it was computed. A zero count is a valid cached value.
- Use Django's configured cache, keyed by site, schema, stat ID, and user ID. This conservative scope prevents cross-user and cross-tenant reuse. A 60-second TTL bounds staleness. A provider may override the cache key if it can prove a different scope safe.
- The per-stat refresh control submits a CSRF-protected POST to the current admin site with the stat ID. Resolve the stat again through the registry, recheck access, recompute only the selected count, and replace its cache entry. Redirect back to the dashboard so the refreshed value appears without querying other cached stats. Failed recomputations leave the last successful cached value available until expiry and follow normal Django error handling.
- Stats are evaluated only by the permitted dashboard and refresh views. The context signal continues to supply site and tenant identity. There are no model changes, seed data, migrations, settings, retries, background tasks, or scheduled polling in this phase. Cache refresh does not mutate database rows, so no database backup is needed. Errors raise; no PII or secrets are logged.

## Shortcuts

- `AdminShortcut` has three fields: `admin_url`, `name`, and `order`. The provider uses the active site's permission-filtered links and supplies entries only for destinations visible to the current user. The dashboard sorts by `order` and renders ordinary links.
- The template phase derives default shortcuts from `dashboard_shortcut_order` on registered model admins. A host can supply authorized `AdminShortcut` values through admin context. Later stats providers can contribute shortcuts using the same contract.

## Quick actions

- Use separate public and tenant `ClassRegistry` instances for action classes. Each exposes a namespaced `key`, a user-facing `label`, and `action_sub_type` (`SEARCH_BAR` or `ACTION_BUTTON`). `BaseQuickAction.__init_subclass__` registers concrete classes in their declared scopes. The dashboard selects registered keys for that site and checks availability before rendering the control. The owning app or host defines the hooks and their authorization.
- `action_type` is the request method (`GET` or `POST`). A search bar exposes `get` and `post`; an action button exposes `post`. The GET hook returns bounded choices with a selection ID and display label. The POST hook rechecks a submitted selection in its current scope.
- One `quick-actions/<key>/execute/` endpoint accepts an envelope with `action_key`, `action_type`, `action_sub_type`, and `data`. The view in `quick_actions/views.py` is wrapped by the active site's admin access and CSRF checks, then checks the action's permission before dispatching to `get` or `post`. A GET hook reads data. A POST hook owns its operation and transaction or task dispatch.
- Hooks raise a documented exception with a user-safe message for expected failures. The library executor translates it into an admin error message. Form and redirect responses use Django messages. An asynchronous search response carries the same message for inline display. Unexpected errors use Django's normal error handling.
- A POST action can return an optional success message or redirect to a server-resolved same-host URL. A Fixture Management action button can return its owning app's page URL, which retains its own view permissions. The admin library depends on the response contract and registered key.
- The bundled `Fixture Management` action (`admin_settings.fixture_management`, both site scopes, superusers only) redirects to the seeder library's `fixture_management` admin page. The seeder library owns the page and contributes it through the `admin_urls_ready` signal, which `CoreAdminSite.get_urls()` sends; receivers return URL patterns already wrapped with `site.admin_view()`. The page is a placeholder until real fixture controls land and raises `PermissionDenied` for non-superusers.
- `CoreAdminSite._get_quick_actions()` must pass the site to `has_permission(request, site)`; a refactor dropped the argument and broke dashboard rendering for every registered action. Stat and action selection use `get_admin_stat_keys(request)` and `get_quick_action_keys(request)`; there are no class-level key attributes.
- The bundled cache actions are `Invalidate Cache` (search and delete one key) and `Flush Cache` (confirmed, current-schema key deletion). They require a superuser and a cache backend with tenant-aware key generation and scoped pattern operations. The client uses `actionService.js` for all API requests.

## Template phase

- Use a single namespaced Django index template for the public and tenant dashboards. Keep the model directory in the dashboard's left column with its own filter and Django's native Add and Change icons. Other admin pages retain Django's standard navigation. Keep dashboard styling scoped to the index.
- The template provides blocks for stats and quick actions. COUNT cards render above the two-column layout when the site selects registered providers; quick actions stay in the right column. The dashboard works when no stats are selected.

## Stats phase

1. Publish `BaseAdminStats`, `BaseStatsQueryBuilder`, and the provider registry. Render count cards above the dashboard columns. Validate zero counts, cache hits, refresh, permissions, and duplicate order errors.
2. Later, add the tenants provider for `tenants.failed_setups` in the owning app. Match its public changelist visibility and failure filter; verify drill-down consistency and tenant isolation with real schema data.

## Follow-up slices

1. Add the Quick Action registry, executor, and controls. Verify that a search action can return a scoped selection, action buttons can redirect, and permissions, errors, invalid action keys, and direct endpoint requests behave consistently. This slice lives in `core/libraries/admin_settings/quick_actions/`.
2. Wire individual Quick Actions from the apps that own them. Choose per-action confirmation rules with the owner when adding destructive operations.
