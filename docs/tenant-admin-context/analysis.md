# Tenant admin site context

## Extension contract

- Add `admin_context_ready` in `core.libraries.admin_settings.signals`. A shared site base calls Django's `each_context(request)`, sends the signal synchronously, and returns the resulting context to the view. Both core sites use the shared base. The payload contains `sender=type(site)`, `site`, `request`, and the request-local `context` dictionary.
- The tenants receiver updates the dictionary with tenant defaults. Host receivers can return a mapping of overrides. The site applies those mappings after dispatch, so a host can override tenant defaults regardless of app registration order. Where two host receivers return the same key, the last result wins. `None` means a receiver has no overrides.
- Django still applies view-specific `extra_context` through its existing path. A subclass overriding `each_context()` calls `super()` to retain the signal.

## Tenant behavior

- Register the receiver from `TenantsConfig.ready()`. It applies to the tenant admin site and its subclasses when `request.tenant` identifies a non-public tenant. Public and tenantless requests use the site's existing defaults.
- The core tenant model has `schema_name` and a nullable `label`. Set `site_title` to `schema_name` and `site_header` to the display label, falling back to `schema_name` for an empty label. Include `tenant`, `tenant_schema_name`, `tenant_label`, `tenant_public_id`, and `tenant_type` for host templates.
- Use the tenant the middleware already resolved for this request. Update the context dictionary only. Avoid mutating the shared site object so values cannot leak between tenant requests. Leave tenant contact metadata and stored branding outside the default context because they require separate queries.

## Operations and verification

- The input is a Django admin request. The output is a template context dictionary. There are no new fields, database queries, writes, migrations, or backups. No caching, tasks, schedules, retries, log entries, fixtures, or settings descriptors are needed. Signal receiver exceptions propagate through Django's normal request error handling.
- Test dispatch on both sites, host overrides of tenant defaults, public and tenantless requests, empty tenant labels, and consecutive requests from different tenants on the same site instance. Use in-memory tenant factory objects and verify the context construction needs no tenant database access.
- Document the signal, response mapping, and tenant context keys in the admin settings and tenants Readmes.
