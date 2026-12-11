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
