# Admin dashboard contributions

## Decisions

- The admin settings library owns the public contracts, dashboard assembly, cache reads and writes, and presentation. Apps and hosts own stat definitions, query scopes, permissions, and destinations. The library uses Django and the existing `core.utils.registry.ClassRegistry` infrastructure. Domain dependencies point from providers to the admin library.
- Register provider classes under explicit namespaced keys through `ClassRegistry`. `AppConfig.ready()` registers the classes. The dashboard resolves the providers it needs and evaluates stats during a request. A future dedicated dashboard can select from the same providers without changing their query or cache contracts.
- `AdminStat` contains `stat_type`, `label`, `output_type`, `order`, a `QueryBuilder`, and an optional drill-down URL. `stat_type` is a stable namespaced ID. `COUNT` is the first output type. The renderer receives an evaluated value and its timestamp after the library resolves the stat.
- Orders must be unique within each composed dashboard. The library raises a configuration error identifying both stats when orders collide. Validate the layout before evaluating queries or filtering stats for a particular user. Separate public, tenant, or dedicated dashboards can reuse an order.

## Query and cache design

- A `QueryBuilder` describes the model, manager, and query predicate. Start with an explicitly named Django manager and a `Q` predicate. Keep query construction lazy. Where the changelist applies request-dependent row scoping, the provider supplies that authorized base queryset for the builder rather than reconstructing its restrictions with a manager and predicate.
- Resolve and check provider permissions before accessing the cache. The provider owns the filter semantics and uses the same row visibility as the drill-down. The library evaluates `.count()` on a miss or after expiry, then caches the integer and the time it was computed. A zero count is a valid cached value.
- Use Django's configured cache, keyed by site, dashboard, schema, stat ID, and effective visibility scope. A cache entry may be shared only where the provider guarantees that authorized users see the same rows. For request-scoped results, use a visibility key that changes when the rules determining access change. A stat without a safe visibility key can still run without caching. A short configurable TTL bounds staleness. Start by evaluating a 60-second default.
- The per-stat refresh control submits a CSRF-protected POST to the current admin site with the dashboard and stat ID. Resolve the stat again through the registry, recheck access, recompute only the selected count, and replace its cache entry. Update that card's value and timestamp after success. Failed recomputations leave the last successful cached value available until expiry. Return the failure for the requested refresh so the UI can report it.
- Stats are evaluated only by the permitted dashboard and refresh views. The context signal continues to supply site and tenant identity. There are no model changes, seed data, migrations, or scheduled polling in this phase.

## Shortcuts

- `AdminShortcut` has three fields: `admin_url`, `name`, and `order`. The provider uses the active site's permission-filtered links and supplies entries only for destinations visible to the current user. The dashboard sorts by `order` and renders ordinary links.
- The template phase derives default shortcuts from `dashboard_shortcut_order` on registered model admins. A host can supply authorized `AdminShortcut` values through admin context. Later stats providers can contribute shortcuts using the same contract.

## Quick actions

- Use a separate `ClassRegistry` for action classes. Each exposes a namespaced `key`, a user-facing `label`, and `action_sub_type` (`SEARCH_BAR` or `ACTION_BUTTON`). `BaseQuickAction.__init_subclass__` registers concrete classes. The dashboard selects registered keys for that site and checks availability before rendering the control. The owning app or host defines the hooks and their authorization.
- `action_type` is the request method (`GET` or `POST`). A search bar exposes `get` and `post`; an action button exposes `post`. The GET hook returns bounded choices with a selection ID and display label. The POST hook rechecks a submitted selection in its current scope.
- One `quick-actions/<key>/execute/` endpoint accepts an envelope with `action_key`, `action_type`, `action_sub_type`, and `data`. The view in `quick_actions/views.py` is wrapped by the active site's admin access and CSRF checks, then checks the action's permission before dispatching to `get` or `post`. A GET hook reads data. A POST hook owns its operation and transaction or task dispatch.
- Hooks raise a documented exception with a user-safe message for expected failures. The library executor translates it into an admin error message. Form and redirect responses use Django messages. An asynchronous search response carries the same message for inline display. Unexpected errors use Django's normal error handling.
- A POST action can return an optional success message or redirect to a server-resolved same-host URL. A Fixture Management action button can return its owning app's page URL, which retains its own view permissions. The admin library depends on the response contract and registered key.
- The bundled cache actions are `Invalidate Cache` (search and delete one key) and `Flush Cache` (confirmed, current-schema key deletion). They require a superuser and a cache backend with tenant-aware key generation and scoped pattern operations. The client uses `actionService.js` for all API requests.

## Template phase

- Use a single namespaced Django index template for the public and tenant dashboards. Keep the model directory in the dashboard's left column with its own filter and Django's native Add and Change icons. Other admin pages retain Django's standard navigation. Keep dashboard styling scoped to the index.
- The template provides blocks for stats and quick actions. They render when a host supplies content. The dashboard works independently of their backend.

## Stats phase

1. Publish `AdminStat`, `QueryBuilder`, and the provider registry. Render count cards in the dashboard's stats block.
2. Add the tenants provider for `tenants.failed_setups`. Match the public tenant changelist's visibility and failure filter. Validate permissions, drill-down consistency, zero counts, cache hits and expiry, targeted refresh, and duplicate order errors.
3. Verify that site, schema, and visibility scopes stay isolated, and that opening other admin pages does not evaluate dashboard queries. Document the provider and query contracts in the admin settings Readme.

## Follow-up slices

1. Add the Quick Action registry, executor, and controls. Verify that a search action can return a scoped selection, action buttons can redirect, and permissions, errors, invalid action keys, and direct endpoint requests behave consistently. This slice lives in `core/libraries/admin_settings/quick_actions/`.
2. Wire individual Quick Actions from the apps that own them. Choose per-action confirmation rules with the owner when adding destructive operations.
