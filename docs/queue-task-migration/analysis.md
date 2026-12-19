# Queue task caller migration

- **Input and output:** Existing Celery task calls keep their task bodies and return behavior. The scheduling wrapper accepts positional task arguments and keyword task arguments directly.
- **Reuse:** All production callers now use `core.apps.scheduling.utils.queue_task`. The legacy utility remains for compatibility with external hosts.
- **Database:** No schema or data migration. Existing log tasks still create one row per publication.
- **Caching and async:** Tenant provisioning uses a tenant ID idempotency key and waits for commit. OTP dispatch waits for commit without deduplication so repeated requests can send again. Event logs and unlock emails publish immediately without deduplication, preserving prior behavior.
- **Failures and retries:** Scheduling raises publication errors. Existing callers retain their error handling and task retry policies.
- **Logging:** No new logging or sensitive payloads.
- **Tenancy:** `TenantAwareTask` adds the current schema to task headers. No transaction boundary changes.
- **Data and settings:** No fixtures, seed data, or settings changes.
- **Libraries versus utils:** The scheduling app owns publication; the old utility remains as a legacy API.
- **Backup:** None needed because this change does not migrate schemas or mutate existing data.
- **Docs:** The root, users, and utils Readmes point callers to scheduling. The scheduling Readme was already modified on this branch before this work.
