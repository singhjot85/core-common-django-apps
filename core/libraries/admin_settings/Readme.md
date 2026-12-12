# Admin settings

This library owns the public and tenant admin sites, the reusable model admin base, and database-backed admin settings. Admin classes opt into individual features.

## Model

`AdminSettings` stores one row per Django content type in the active schema. Hosts can swap the model using `ADMIN_SETTINGS_ADMIN_SETTINGS_MODEL` and resolve it with `get_admin_settings_model()`.

| Field | Purpose |
| --- | --- |
| `content_type` | Identifies the admin model, including proxy models. |
| `read_only` | Enables view-only forms and blocks ordinary writes for opted-in admins. Defaults to false. |
| `post_search_enabled` | Reserved for future search behavior. Defaults to false. |

Authorized staff can manage and disable policies from either core admin site. Consumers add `admin_settings` to their host migration routing and migrate the public and tenant schemas. The sample project includes the reference migration.

## Opt in to read-only mode

```python
from core.libraries.admin_settings.utils import CoreAdminBase

class OrderAdmin(CoreAdminBase):
    pass
```

Enable `read_only` for the model's content type on the relevant site. A missing or disabled setting uses the admin's normal permissions. When enabled, staff with view access can browse the changelist, object details and inlines. Forms, list edits, direct add/change/delete requests, and Django's built-in bulk delete are blocked. Custom actions remain available under their declared permissions and may write as part of the action. Custom admin views should use the permission hooks before writing.

Use `core.libraries.admin_settings.mixins.ReadOnlyMixin` first in the inheritance list when composing it with a different Django admin base. Import site instances from `core.libraries.admin_settings.sites`. Legacy `core.utils.admin` imports forward to the moved helpers. `ReadOnlyAdmin` lives under `core.libraries.admin_settings.deprecated` for compatibility.

## Dashboard

Both sites use `admin_settings/index.html` for shortcuts, a permission-filtered model directory, quick actions, and the signed-in user's recent activity. The model directory sits in the dashboard's left column; quick actions share one dark panel above recent activity in the right column. The model directory uses Django's native Add and Change links and can be filtered by model name. Other admin pages retain Django's standard navigation.

An admin can opt into the shortcut row with `dashboard_shortcut_order`. The link and model name come from the active site's available models. `CoreAdminSite._dashboard_shortcuts()` returns links sorted by order and can be overridden by a host site. Hosts can provide `dashboard_title` through admin context. Set `CoreAdminSite.index_template` on a subclass to use a different template.

## Quick actions

Create a concrete `BaseQuickAction` subclass in `core.libraries.admin_settings.quick_actions` and import its module from the owning app's `AppConfig.ready()`. Defining the class registers its namespaced `key` in `action_registry` without running hooks or queries. Declare a `label` and `ActionSubType.SEARCH_BAR` or `ActionSubType.ACTION_BUTTON`. Implement `has_permission(request, site)` and `post(PostActionRequest)`; search bars also implement `get(GetActionRequest)`. Return `GetActionResponse(data)` or `PostActionResponse(data, message, redirect_url)`. Hooks may raise `QuickActionError` with a user-safe message. Search results use `data={"results": [{"id": ..., "label": ...}]}`.

The host selects keys in order through `CoreAdminSite.quick_action_keys` or `get_quick_action_keys(request)`. The dashboard and the single `quick-actions/<key>/execute/` admin endpoint recheck the action permission. The client sends `action_key`, `action_type` (`GET` or `POST`), `action_sub_type`, and `data`. GET is read-only; POST is CSRF-protected and reports messages through Django admin. A POST hook must recheck any selected ID in its current schema. Redirect URLs must stay on the current host. The bundled `Invalidate Cache` search action and `Flush Cache` action button appear for superusers when the active cache uses Django Tenants' forward and reverse key functions and supports scoped pattern operations. Flush requires confirmation and deletes only keys in the active schema's cache namespace. Hooks needing external work should use `queue_task()`.

## Customize admin site context

Both core sites send `core.libraries.admin_settings.signals.admin_context_ready` after building Django's `each_context()`. The sender is the site class. The signal also provides `site`, `request`, and the current `context` dictionary.

Connect a receiver from the host app's `AppConfig.ready()`. Return a mapping to override context values, or return `None` to leave them as they are. The site merges returned values after all receivers run, so they take precedence over the [tenant defaults](../../apps/tenants/Readme.md#admin-site-context). If several receivers return the same key, the last returned value wins.

```python
def admin_context_overrides(sender, *, site, request, context, **kwargs):
    return {"site_header": "Operations console"}
```
