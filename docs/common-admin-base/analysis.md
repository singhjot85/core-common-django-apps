# Common admin base

## Placement and public interface

- Graphify found the existing admin sites and legacy read-only class in `core.utils.admin`. Move their implementations into the new `core.libraries.admin_settings` library. Keep forwarding imports for existing host code.
- Compose `CoreAdminBase` in `utils.py` with `ReadOnlyMixin` from `mixins/read_only.py`. Hosts can also use the mixin with another admin base. Future admin mixins belong in `mixins/`. Preserve the legacy class in `deprecated/readonly.py`.
- Store `AbstractAdminSettings` and the swappable `AdminSettings` in the new library. Install the app in both public and tenant schemas with Django content types as a prerequisite.
- Register `AdminSettings` on both sites from `admin.py`. The policy editor uses standard Django permissions so an authorized operator can turn read-only mode off.

## Behavior

- The input is a Django admin request for an opted-in model. The active schema and the model's exact content type, including proxy model identity, select one `AdminSettings` row. `content_type` is a required, unique relation with cascade cleanup, and `read_only` and `post_search_enabled` default to false. A missing row is equivalent to `read_only=False`. `post_search_enabled` is stored for future use.
- When read-only mode is active, Django's existing permissions still control visibility. Deny normal add, change, and delete operations for all users, including superusers. Object details and inlines display read-only. Disable changelist inline editing and reject direct write submissions, including save-as-new and list-editable POSTs.
- Keep authorized custom actions available through the Django action dispatcher. Exclude the built-in `delete_selected` action because it is an alternate path for ordinary deletion. Preserve each custom action's existing permission requirements, including the underlying change permission where an action declares it. Custom views remain responsible for checking write permissions.

## Storage and operations

- The table holds up to one row per content type in each schema. Look up the flag with a single query by content type app label and model name. Reuse the result within the request to keep permission and form rendering consistent, then read again on the next request. Do not create settings during a read. The database uniqueness constraint handles concurrent creation.
- Use the active database schema. Add the concrete migration under `sample_project/db_migrations/admin_settings/`. Consuming hosts own the equivalent migration in their own `MIGRATION_MODULES` path. There is no data migration and no change to existing policies. Back up the development DB using `make db-dump` before applying the sample host migration and record the filename. The backup is `all_databases_20261211_201333.sql`.
- A missing row is the supported default. Database and configuration errors propagate, and write permission failures use Django's existing rejection paths. There are no custom retries, logging, API endpoints, tasks, schedules, seed records, or app settings descriptors. Django's normal transactions govern form writes.

## Verification and documentation

- Test missing, disabled, and enabled settings, object and inline rendering, direct mutation routes, changelist editing, the built-in delete action, and custom actions with permission checks. Verify settings isolation across tenant schemas for the same model and verify the sample migration.
- Document opt-in, action behavior, and host migration requirements in `core/libraries/admin_settings/Readme.md`.

## Review phases

1. Confirm placement and the action policy before implementation.
2. Implement the model, base, mixin, sample migration, documentation, and regression tests as one working change.
3. Verify the change and submit the diff for commit review.
