"""
Django Admin workbench page and CSRF-protected JSON adapter views for
``core.libraries.rules_engine``.

Every endpoint delegates business logic, permission enforcement, tenant context
checks, byte limits, and optimistic concurrency to ``RuleAuthoringService``.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.template.response import TemplateResponse
from django.urls import reverse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from core.libraries.rules_engine import get_rule_model
from core.libraries.rules_engine.authoring import RuleAuthoringService
from core.libraries.rules_engine.core.exceptions import (
    InputValidationError,
    InvalidDefinitionError,
    InvalidExpressionError,
    OutputValidationError,
    RuleEngineError,
    RuleNotFoundError,
    RuleVersionNotFoundError,
    SchemaValidationError,
)
from core.libraries.rules_engine.core.tracing.collector import TraceLevel
from core.libraries.rules_engine.exceptions import (
    RuleConcurrencyError,
    RuleImmutabilityError,
    RuleLifecycleError,
    RulePayloadLimitError,
    RulePermissionError,
    RuleTenantContextError,
)
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.permissions import (
    ADD_CODENAME,
    CHANGE_CODENAME,
    DEBUG_CODENAME,
    DELETE_CODENAME,
    EVALUATE_CODENAME,
    PUBLISH_CODENAME,
    RETIRE_CODENAME,
    VIEW_CODENAME,
    authorize_view,
    has_rule_permission,
)
from core.libraries.rules_engine.registrations import get_engine_revision
from core.libraries.rules_engine.runtime import (
    get_current_schema_name,
    get_rules_engine_settings,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from django.contrib.admin import ModelAdmin

    from core.libraries.rules_engine.core.types import ValidationIssue
    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules

RuleModel: type[AbstractRuleEngineRules] = get_rule_model()

_STATUS_MAP: tuple[tuple[type[BaseException], int], ...] = (
    (RulePermissionError, 403),
    (RuleTenantContextError, 403),
    (RuleNotFoundError, 404),
    (RuleVersionNotFoundError, 404),
    (RuleConcurrencyError, 409),
    (RuleImmutabilityError, 409),
    (RuleLifecycleError, 409),
    (InvalidDefinitionError, 422),
    (InvalidExpressionError, 422),
    (SchemaValidationError, 422),
    (InputValidationError, 422),
    (OutputValidationError, 422),
)


def build_capabilities(user: Any) -> dict[str, bool]:
    """
    Build the permission capability map for the interactive workbench UI.

    Args:
        user (Any): Authenticated request user.

    Returns:
        dict[str, bool]: Boolean flags keyed by capability name.
    """
    return {
        "view": has_rule_permission(user, VIEW_CODENAME),
        "add": has_rule_permission(user, ADD_CODENAME),
        "change": has_rule_permission(user, CHANGE_CODENAME),
        "delete": has_rule_permission(user, DELETE_CODENAME),
        "evaluate_rule": has_rule_permission(user, EVALUATE_CODENAME),
        "debug_rule": has_rule_permission(user, DEBUG_CODENAME),
        "publish_rule": has_rule_permission(user, PUBLISH_CODENAME),
        "retire_rule": has_rule_permission(user, RETIRE_CODENAME),
    }


def _url_name(model_admin: ModelAdmin[Any], suffix: str) -> str:
    """
    Build the namespaced Django Admin URL name for a workbench route.
    """
    opts = model_admin.opts
    return f"{model_admin.admin_site.name}:{opts.app_label}_{opts.model_name}_{suffix}"


def _build_workbench_config(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
) -> dict[str, Any]:
    """
    Build the JSON bootstrap configuration embedded into the workbench page.
    """
    settings_obj = get_rules_engine_settings()
    rules_url = reverse(_url_name(model_admin, "workbench_rules"))
    return {
        "initialRuleId": request.GET.get("rule_id", "").strip(),
        "capabilities": build_capabilities(request.user),
        "limits": {
            "maxSnapshotBytes": settings_obj.MAX_SNAPSHOT_BYTES,
            "maxDryRunPayloadBytes": settings_obj.MAX_DRY_RUN_PAYLOAD_BYTES,
        },
        "urls": {
            "changelist": reverse(_url_name(model_admin, "changelist")),
            "workbench": reverse(_url_name(model_admin, "workbench")),
            "metadata": reverse(_url_name(model_admin, "workbench_metadata")),
            "rules": rules_url,
            "create": reverse(_url_name(model_admin, "workbench_rule_create")),
            "validateCandidate": reverse(
                _url_name(model_admin, "workbench_validate_candidate")
            ),
            "dryRunCandidate": reverse(
                _url_name(model_admin, "workbench_dry_run_candidate")
            ),
            "ruleBase": rules_url,
        },
    }


def _serialize_issue(issue: ValidationIssue) -> dict[str, Any]:
    """
    Convert a ``ValidationIssue`` dataclass into a JSON-serializable dict.
    """
    return {
        "code": issue.code,
        "message": issue.message,
        "path": issue.path,
        "details": dict(issue.details) if issue.details is not None else None,
    }


def _serialize_rule_summary(
    rule_obj: AbstractRuleEngineRules,
    service: RuleAuthoringService,
) -> dict[str, Any]:
    """
    Serialize lightweight metadata for catalog lists and version history rows.
    """
    return {
        "id": str(rule_obj.pk),
        "name": rule_obj.name,
        "version": str(rule_obj.version),
        "version_major": rule_obj.version_major,
        "version_minor": rule_obj.version_minor,
        "version_patch": rule_obj.version_patch,
        "status": rule_obj.status,
        "description": rule_obj.description,
        "is_removed": bool(rule_obj.is_removed),
        "revision_token": service.revision_token(rule_obj),
        "created": rule_obj.created.isoformat() if rule_obj.created else None,
        "modified": rule_obj.modified.isoformat() if rule_obj.modified else None,
    }


def _serialize_rule_detail(
    rule_obj: AbstractRuleEngineRules,
    service: RuleAuthoringService,
) -> dict[str, Any]:
    """
    Serialize a full rule snapshot including executable JSON documents.
    """
    payload = _serialize_rule_summary(rule_obj, service)
    payload.update(
        {
            "input_schema": rule_obj.input_schema,
            "output_schema": rule_obj.output_schema,
            "rule": rule_obj.rule,
            "context": rule_obj.context,
        }
    )
    return payload


def _reject_non_finite_constant(token: str) -> Any:
    """
    Reject ``NaN``, ``Infinity``, and ``-Infinity`` during strict JSON parsing.
    """
    raise ValueError(f"Non-standard JSON constant is not allowed: {token}")


def _max_request_body_bytes() -> int:
    """
    Return the maximum accepted JSON body size across workbench endpoints.
    """
    cfg = get_rules_engine_settings()
    return cfg.MAX_SNAPSHOT_BYTES + cfg.MAX_DRY_RUN_PAYLOAD_BYTES + 65_536


def _parse_json_body(request: HttpRequest) -> dict[str, Any]:
    """
    Parse a strict UTF-8 JSON object request body with byte-size enforcement.

    Raises:
        RulePayloadLimitError: Raw request body exceeds the configured cap.
        ValueError: Body is invalid UTF-8, invalid JSON, or not a JSON object.
    """
    max_bytes = _max_request_body_bytes()
    raw = request.body
    if len(raw) > max_bytes:
        raise RulePayloadLimitError(
            f"Request body size ({len(raw)} bytes) exceeds limit ({max_bytes} bytes).",
            code="payload_size_exceeded",
            details={"size_bytes": len(raw), "max_bytes": max_bytes},
        )
    if not raw:
        return {}
    try:
        decoded = raw.decode("utf-8")
        data = json.loads(decoded, parse_constant=_reject_non_finite_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON request body: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("JSON request body must be an object.")
    return data


def _extract_dict_field(
    body: dict[str, Any],
    key: str,
    *,
    required: bool = False,
) -> dict[str, Any] | None:
    """
    Extract an optional or required JSON object field from ``body``.
    """
    if key not in body or body[key] is None:
        if required:
            raise ValueError(f"Field '{key}' must be a JSON object.")
        return None
    value = body[key]
    if not isinstance(value, dict):
        raise ValueError(f"Field '{key}' must be a JSON object.")
    return value


def _extract_required_dict_field(body: dict[str, Any], key: str) -> dict[str, Any]:
    """
    Extract a required JSON object field from ``body``.
    """
    value = _extract_dict_field(body, key, required=True)
    if value is None:
        raise ValueError(f"Field '{key}' must be a JSON object.")
    return value


def _extract_trace_level(raw: Any) -> TraceLevel:
    """
    Parse the requested trace verbosity level, defaulting to ``TraceLevel.BASIC``.
    """
    if raw is None or raw == "":
        return TraceLevel.BASIC
    try:
        return TraceLevel(str(raw).strip().lower())
    except ValueError as exc:
        raise ValueError(
            f"Invalid trace_level '{raw}'. Use 'off', 'basic', or 'debug'."
        ) from exc


def _status_for_error(exc: Exception) -> int:
    """
    Map a typed rules-engine exception to its HTTP status code.
    """
    if isinstance(exc, RulePayloadLimitError):
        return 413 if exc.code == "payload_size_exceeded" else 400
    for exc_type, status in _STATUS_MAP:
        if isinstance(exc, exc_type):
            return status
    return 400


def _error_response(exc: Exception, *, user: Any) -> JsonResponse:
    """
    Serialize an exception into the workbench error envelope without leaking data.
    """
    if isinstance(exc, RuleEngineError):
        status = _status_for_error(exc)
        details = dict(exc.details) if exc.details is not None else None
        payload: dict[str, Any] = {
            "code": exc.code,
            "message": exc.message,
            "issues": [_serialize_issue(item) for item in exc.issues],
        }
        if details is not None:
            payload["path"] = details.get("path")
            payload["details"] = _strip_disallowed_error_details(details, user=user)
            if has_rule_permission(user, DEBUG_CODENAME) and "trace" in details:
                payload["trace"] = details["trace"]
                payload["trace_truncated"] = bool(details.get("trace_truncated", False))
            if "counters" in details:
                payload["counters"] = details["counters"]
        return JsonResponse({"ok": False, "error": payload}, status=status)
    return JsonResponse(
        {
            "ok": False,
            "error": {
                "code": "bad_request",
                "message": str(exc),
                "issues": [],
            },
        },
        status=400,
    )


def _strip_disallowed_error_details(
    details: dict[str, Any],
    *,
    user: Any,
) -> dict[str, Any]:
    """
    Remove trace data from error details when the user lacks ``debug_rule``.
    """
    cleaned = {k: v for k, v in details.items() if k != "rule_response"}
    if not has_rule_permission(user, DEBUG_CODENAME):
        cleaned.pop("trace", None)
        cleaned.pop("trace_truncated", None)
    return cleaned


def _run_json_endpoint(
    request: HttpRequest,
    handler: Callable[[], dict[str, Any]],
    *,
    status: int = 200,
) -> JsonResponse:
    """
    Execute a JSON endpoint handler with consistent error envelope translation.
    """
    try:
        get_current_schema_name()
        data = handler()
        return JsonResponse({"ok": True, **data}, status=status)
    except (RuleEngineError, ValueError) as exc:
        return _error_response(exc, user=request.user)


def _group_catalog(
    rows: list[AbstractRuleEngineRules],
    service: RuleAuthoringService,
) -> list[dict[str, Any]]:
    """
    Group tenant rule rows by normalized rule name while keeping numeric ordering.
    """
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        summary = _serialize_rule_summary(row, service)
        entry = grouped.get(row.name)
        if entry is None:
            entry = {
                "name": row.name,
                "latest": summary,
                "latest_published": None,
                "version_count": 0,
                "versions": [],
            }
            grouped[row.name] = entry
        entry["versions"].append(summary)
        entry["version_count"] += 1
        if (
            entry["latest_published"] is None
            and row.status == RuleStatus.PUBLISHED
            and not row.is_removed
        ):
            entry["latest_published"] = summary
    return list(grouped.values())


@require_GET
def workbench_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
) -> HttpResponse:
    """
    Render the Django Admin Interactive Rule Workbench shell.
    """
    try:
        authorize_view(request.user)
    except (RulePermissionError, RuleTenantContextError) as exc:
        raise PermissionDenied(exc.message) from exc
    site_name = model_admin.admin_site.name
    context: dict[str, Any] = {
        **model_admin.admin_site.each_context(request),
        "title": "Interactive Rule Workbench",
        "opts": model_admin.opts,
        "admin_index_url": reverse(f"{site_name}:index"),
        "admin_app_list_url": reverse(
            f"{site_name}:app_list",
            kwargs={"app_label": model_admin.opts.app_label},
        ),
        "workbench_config": _build_workbench_config(request, model_admin),
        "has_view_permission": model_admin.has_view_permission(request),
    }
    return TemplateResponse(
        request,
        "admin/rules_engine/workbench.html",
        context,
    )


@require_GET
def metadata_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
) -> JsonResponse:
    """
    Return registered rule components, user capabilities, and configured limits.
    """

    def _handle() -> dict[str, Any]:
        service = RuleAuthoringService()
        settings_obj = get_rules_engine_settings()
        return {
            "components": service.list_components(request.user),
            "capabilities": build_capabilities(request.user),
            "engine_revision": get_engine_revision(),
            "limits": {
                "max_snapshot_bytes": settings_obj.MAX_SNAPSHOT_BYTES,
                "max_dry_run_payload_bytes": settings_obj.MAX_DRY_RUN_PAYLOAD_BYTES,
            },
        }

    return _run_json_endpoint(request, _handle)


@require_GET
def rules_list_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
) -> JsonResponse:
    """
    List and search tenant-scoped rules grouped by name and sorted numerically.
    """

    def _handle() -> dict[str, Any]:
        authorize_view(request.user)
        query = request.GET.get("q", "").strip()
        status_filter = request.GET.get("status", "").strip().lower()
        include_removed = request.GET.get("include_removed", "") in {"1", "true", "yes"}
        qs = RuleModel.objects.all()
        if not include_removed:
            qs = qs.filter(is_removed=False)
        if status_filter:
            qs = qs.filter(status=status_filter)
        if query:
            qs = qs.filter(
                Q(name__icontains=query)
                | Q(description__icontains=query)
                | Q(version__icontains=query)
            )
        rows = list(
            qs.order_by("name", "-version_major", "-version_minor", "-version_patch")
        )
        service = RuleAuthoringService()
        return {
            "catalog": _group_catalog(rows, service),
            "rules": [_serialize_rule_summary(row, service) for row in rows],
        }

    return _run_json_endpoint(request, _handle)


@require_GET
def rule_detail_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
    rule_id: UUID,
) -> JsonResponse:
    """
    Return the full rule snapshot, revision token, and version history.
    """

    def _handle() -> dict[str, Any]:
        service = RuleAuthoringService()
        rule_obj = service.get_version(request.user, rule_id)
        versions = service.list_versions(request.user, rule_obj.name)
        return {
            "rule": _serialize_rule_detail(rule_obj, service),
            "versions": [_serialize_rule_detail(v, service) for v in versions],
        }

    return _run_json_endpoint(request, _handle)


@csrf_protect
@require_POST
def rule_create_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
) -> JsonResponse:
    """
    Create a new draft rule version in the active tenant schema.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        service = RuleAuthoringService()
        created = service.create_draft(
            request.user,
            name=str(body.get("name", "")),
            version=str(body["version"]) if body.get("version") else None,
            description=str(body.get("description", "")),
            input_schema=_extract_dict_field(body, "input_schema"),
            output_schema=_extract_dict_field(body, "output_schema"),
            rule=_extract_dict_field(body, "rule"),
            context=_extract_dict_field(body, "context"),
        )
        versions = service.list_versions(request.user, created.name)
        return {
            "rule": _serialize_rule_detail(created, service),
            "versions": [_serialize_rule_summary(v, service) for v in versions],
        }

    return _run_json_endpoint(request, _handle, status=201)


@csrf_protect
@require_POST
def rule_clone_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
    rule_id: UUID,
) -> JsonResponse:
    """
    Clone an existing rule version into a new mutable draft row.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        service = RuleAuthoringService()
        cloned = service.clone_version(
            request.user,
            rule_id,
            target_version=(
                str(body["target_version"]) if body.get("target_version") else None
            ),
            bump_type=str(body.get("bump_type", "minor")),
            description=(
                str(body["description"])
                if body.get("description") is not None
                else None
            ),
        )
        versions = service.list_versions(request.user, cloned.name)
        return {
            "rule": _serialize_rule_detail(cloned, service),
            "versions": [_serialize_rule_summary(v, service) for v in versions],
        }

    return _run_json_endpoint(request, _handle, status=201)


@csrf_protect
@require_POST
def rule_save_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
    rule_id: UUID,
) -> JsonResponse:
    """
    Update a draft rule snapshot under optimistic-concurrency revision checking.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        revision_token = str(body.get("revision_token", ""))
        service = RuleAuthoringService()
        updated = service.update_draft(
            request.user,
            rule_id,
            revision_token=revision_token,
            description=(
                str(body["description"])
                if body.get("description") is not None
                else None
            ),
            input_schema=_extract_dict_field(body, "input_schema"),
            output_schema=_extract_dict_field(body, "output_schema"),
            rule=_extract_dict_field(body, "rule"),
            context=_extract_dict_field(body, "context"),
        )
        return {"rule": _serialize_rule_detail(updated, service)}

    return _run_json_endpoint(request, _handle)


@csrf_protect
@require_POST
def rule_validate_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
    rule_id: UUID,
) -> JsonResponse:
    """
    Validate a saved draft or an unsaved candidate snapshot for ``rule_id``.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        service = RuleAuthoringService()
        candidate = _extract_dict_field(body, "candidate")
        if candidate is not None:
            issues = service.validate_candidate(
                request.user,
                rule=_extract_dict_field(candidate, "rule"),
                context=_extract_dict_field(candidate, "context"),
                input_schema=_extract_dict_field(candidate, "input_schema"),
                output_schema=_extract_dict_field(candidate, "output_schema"),
            )
        else:
            issues = service.validate_draft(request.user, rule_id)
        return {
            "valid": len(issues) == 0,
            "issues": [_serialize_issue(issue) for issue in issues],
        }

    return _run_json_endpoint(request, _handle)


@csrf_protect
@require_POST
def rule_validate_candidate_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
) -> JsonResponse:
    """
    Validate an unsaved candidate rule snapshot with no persisted rule ID.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        candidate = _extract_dict_field(body, "candidate") or body
        service = RuleAuthoringService()
        issues = service.validate_candidate(
            request.user,
            rule=_extract_dict_field(candidate, "rule"),
            context=_extract_dict_field(candidate, "context"),
            input_schema=_extract_dict_field(candidate, "input_schema"),
            output_schema=_extract_dict_field(candidate, "output_schema"),
        )
        return {
            "valid": len(issues) == 0,
            "issues": [_serialize_issue(issue) for issue in issues],
        }

    return _run_json_endpoint(request, _handle)


@csrf_protect
@require_POST
def rule_publish_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
    rule_id: UUID,
) -> JsonResponse:
    """
    Validate and atomically publish a draft rule version.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        revision_token = str(body.get("revision_token", ""))
        service = RuleAuthoringService()
        published = service.publish(
            request.user,
            rule_id,
            revision_token=revision_token,
        )
        versions = service.list_versions(request.user, published.name)
        return {
            "rule": _serialize_rule_detail(published, service),
            "versions": [_serialize_rule_summary(v, service) for v in versions],
        }

    return _run_json_endpoint(request, _handle)


@csrf_protect
@require_POST
def rule_retire_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
    rule_id: UUID,
) -> JsonResponse:
    """
    Atomically retire a published rule version and invalidate its cache.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        revision_token = str(body.get("revision_token", ""))
        service = RuleAuthoringService()
        retired = service.retire(
            request.user,
            rule_id,
            revision_token=revision_token,
        )
        versions = service.list_versions(request.user, retired.name)
        return {
            "rule": _serialize_rule_detail(retired, service),
            "versions": [_serialize_rule_summary(v, service) for v in versions],
        }

    return _run_json_endpoint(request, _handle)


@csrf_protect
@require_POST
def rule_dry_run_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
    rule_id: UUID,
) -> JsonResponse:
    """
    Dry-run a saved rule version or an unsaved candidate override without writes.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        payload = _extract_required_dict_field(body, "payload")
        candidate = _extract_dict_field(body, "candidate")
        limits = _extract_dict_field(body, "limits")
        trace_level = _extract_trace_level(body.get("trace_level"))
        service = RuleAuthoringService()
        if candidate is not None:
            result = service.dry_run(
                request.user,
                payload,
                candidate=candidate,
                limits=limits,
                trace_level=trace_level,
            )
        else:
            result = service.dry_run(
                request.user,
                payload,
                rule_id=rule_id,
                limits=limits,
                trace_level=trace_level,
            )
        return {"result": result}

    return _run_json_endpoint(request, _handle)


@csrf_protect
@require_POST
def dry_run_candidate_view(
    request: HttpRequest,
    model_admin: ModelAdmin[Any],
) -> JsonResponse:
    """
    Dry-run an unsaved candidate rule snapshot with no persisted rule ID.
    """

    def _handle() -> dict[str, Any]:
        body = _parse_json_body(request)
        payload = _extract_required_dict_field(body, "payload")
        candidate = _extract_required_dict_field(body, "candidate")
        limits = _extract_dict_field(body, "limits")
        trace_level = _extract_trace_level(body.get("trace_level"))
        service = RuleAuthoringService()
        result = service.dry_run(
            request.user,
            payload,
            candidate=candidate,
            limits=limits,
            trace_level=trace_level,
        )
        return {"result": result}

    return _run_json_endpoint(request, _handle)
