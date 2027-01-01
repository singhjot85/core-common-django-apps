"""
Authoring, lifecycle management, component discovery, and dry-run service
for tenant-scoped versioned rules.

Every operation enforces server-side permissions, tenant context, snapshot/payload
byte limits, optimistic-concurrency revision tokens, and transactional locking
on lifecycle mutations.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from django.db import transaction

from core.libraries.rules_engine import get_rule_model
from core.libraries.rules_engine.cache import get_compiled_rule_cache
from core.libraries.rules_engine.core.exceptions import InvalidDefinitionError
from core.libraries.rules_engine.core.tracing.collector import TraceLevel
from core.libraries.rules_engine.exceptions import (
    RuleConcurrencyError,
    RuleImmutabilityError,
    RuleLifecycleError,
)
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.permissions import (
    authorize_add,
    authorize_change,
    authorize_debug,
    authorize_delete,
    authorize_evaluate,
    authorize_publish,
    authorize_retire,
    authorize_view,
)
from core.libraries.rules_engine.registrations import (
    get_rule_engine,
    list_registered_components,
)
from core.libraries.rules_engine.runtime import (
    build_revision_token,
    check_json_byte_size,
    get_current_schema_name,
    get_rules_engine_settings,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from uuid import UUID

    from core.libraries.rules_engine.cache import CompiledRuleCache
    from core.libraries.rules_engine.core.budget import ExecutionLimitsOverride
    from core.libraries.rules_engine.core.engine import RuleEngine
    from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue
    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules

Rule: type[AbstractRuleEngineRules] = get_rule_model()


def _check_revision_token(
    rule_obj: AbstractRuleEngineRules,
    expected_token: str,
) -> None:
    """
    Reject concurrent edits when the caller's revision token is stale.
    """
    actual = build_revision_token(rule_obj)
    if not expected_token or expected_token != actual:
        raise RuleConcurrencyError(
            f"Stale revision token for rule '{rule_obj.name}@{rule_obj.version}'.",
            code="stale_revision_token",
            details={"id": str(rule_obj.pk), "name": rule_obj.name},
        )


def _lock_and_check_rule(
    rule_id: str | UUID,
    *,
    revision_token: str,
    action: str,
    required_status: str | None = None,
    status_error_cls: type[
        RuleImmutabilityError | RuleLifecycleError
    ] = RuleLifecycleError,
) -> AbstractRuleEngineRules:
    """
    Row-lock a rule and verify it is active, in the expected status, and fresh.

    Must be called inside an active ``transaction.atomic()`` block.
    """
    rule_obj = Rule.objects.get_by_id(rule_id, for_update=True)
    if rule_obj.is_removed:
        raise RuleLifecycleError(
            f"Cannot {action} soft-deleted rule '{rule_obj.name}@{rule_obj.version}'."
        )
    if required_status is not None and rule_obj.status != required_status:
        raise status_error_cls(
            f"Cannot {action} rule '{rule_obj.name}@{rule_obj.version}' from status '{rule_obj.status}'."
        )
    _check_revision_token(rule_obj, revision_token)
    return rule_obj


def _check_snapshot_size(
    *,
    input_schema: Mapping[str, Any],
    output_schema: Mapping[str, Any],
    rule: Mapping[str, Any],
    context: Mapping[str, Any],
) -> None:
    """
    Verify combined executable JSON fields stay within ``MAX_SNAPSHOT_BYTES``.
    """
    max_bytes = get_rules_engine_settings().MAX_SNAPSHOT_BYTES
    snapshot = {
        "input_schema": dict(input_schema),
        "output_schema": dict(output_schema),
        "rule": dict(rule),
        "context": dict(context),
    }
    check_json_byte_size(snapshot, max_bytes=max_bytes, label="Rule snapshot")


class RuleAuthoringService:
    """
    High-level service for creating, editing, validating, publishing, retiring,
    soft-deleting, inspecting, and dry-running tenant rules.
    """

    def __init__(
        self,
        *,
        cache: CompiledRuleCache | None = None,
        engine: RuleEngine | None = None,
    ) -> None:
        """
        Wire cache invalidation target and pure-Python engine.

        Args:
            cache (CompiledRuleCache | None, optional): Cache to invalidate on
                retire or soft delete.
            engine (RuleEngine | None, optional): Engine used for validation
                and uncached dry runs.
        """
        self._cache = get_compiled_rule_cache() if cache is None else cache
        self._engine = get_rule_engine() if engine is None else engine

    def revision_token(self, rule_obj: AbstractRuleEngineRules) -> str:
        """
        Return the current optimistic-concurrency revision token for ``rule_obj``.
        """
        return build_revision_token(rule_obj)

    def list_versions(
        self,
        user: Any,
        name: str,
        *,
        include_removed: bool = False,
    ) -> list[AbstractRuleEngineRules]:
        """
        List persisted versions for ``name`` ordered newest-first.

        Args:
            user (Any): Authenticated user with view permission.
            name (str): Rule identifier.
            include_removed (bool, optional): Include soft-deleted rows.

        Returns:
            list[AbstractRuleEngineRules]: Ordered rule versions.
        """
        authorize_view(user)
        return Rule.objects.list_versions(name, include_removed=include_removed)

    def get_version(self, user: Any, rule_id: str | UUID) -> AbstractRuleEngineRules:
        """
        Fetch a single rule version by primary key within the active tenant schema.

        Args:
            user (Any): Authenticated user with view permission.
            rule_id (str | UUID): Primary key UUID.

        Returns:
            AbstractRuleEngineRules: Matching rule version.
        """
        authorize_view(user)
        return Rule.objects.get_by_id(rule_id)

    def create_draft(
        self,
        user: Any,
        *,
        name: str,
        version: str | None = None,
        description: str = "",
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        rule: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> AbstractRuleEngineRules:
        """
        Create a new ``draft`` rule version in the active tenant schema.

        Args:
            user (Any): Authenticated user with add permission.
            name (str): Rule identifier.
            version (str | None, optional): Explicit semantic version; when
                omitted, computes the next unused minor version (or ``1.0.0``).
            description (str, optional): Human-readable version description.
            input_schema (dict[str, Any] | None, optional): Input JSON Schema.
            output_schema (dict[str, Any] | None, optional): Output JSON Schema.
            rule (dict[str, Any] | None, optional): Rule workflow DSL document.
            context (dict[str, Any] | None, optional): Static read-only context.

        Returns:
            AbstractRuleEngineRules: Newly persisted draft row.

        Raises:
            RulePayloadLimitError: Combined JSON snapshot exceeds byte cap.
            RuleConcurrencyError: Computed or explicit version already exists.
        """
        authorize_add(user)
        in_schema = {} if input_schema is None else copy.deepcopy(input_schema)
        out_schema = {} if output_schema is None else copy.deepcopy(output_schema)
        rule_doc = {} if rule is None else copy.deepcopy(rule)
        ctx_doc = {} if context is None else copy.deepcopy(context)
        _check_snapshot_size(
            input_schema=in_schema,
            output_schema=out_schema,
            rule=rule_doc,
            context=ctx_doc,
        )
        target_version = (
            Rule.objects.next_version(name, bump_type="minor")
            if version is None
            else version
        )
        return Rule.objects.create_draft(
            name=name,
            version=target_version,
            description=description,
            input_schema=in_schema,
            output_schema=out_schema,
            rule=rule_doc,
            context=ctx_doc,
        )

    def clone_version(
        self,
        user: Any,
        source_rule_id: str | UUID,
        *,
        target_version: str | None = None,
        bump_type: str = "minor",
        description: str | None = None,
    ) -> AbstractRuleEngineRules:
        """
        Clone any existing rule version into a new mutable ``draft`` row.

        Args:
            user (Any): Authenticated user with add permission.
            source_rule_id (str | UUID): Source rule version UUID.
            target_version (str | None, optional): Explicit version for the clone.
            bump_type (str, optional): Bump strategy when ``target_version`` is
                omitted. Defaults to ``"minor"``.
            description (str | None, optional): Override description for clone.

        Returns:
            AbstractRuleEngineRules: Newly persisted draft clone.

        Raises:
            RuleVersionNotFoundError: Source rule UUID does not exist.
            RuleConcurrencyError: Target version already exists in this tenant.
        """
        authorize_add(user)
        source = Rule.objects.get_by_id(source_rule_id)
        version = (
            Rule.objects.next_version(source.name, bump_type=bump_type)
            if target_version is None
            else target_version
        )
        clone_description = source.description if description is None else description
        return Rule.objects.create_draft(
            name=source.name,
            version=version,
            description=clone_description,
            input_schema=copy.deepcopy(source.input_schema),
            output_schema=copy.deepcopy(source.output_schema),
            rule=copy.deepcopy(source.rule),
            context=copy.deepcopy(source.context),
        )

    def update_draft(
        self,
        user: Any,
        rule_id: str | UUID,
        *,
        revision_token: str,
        description: str | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        rule: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> AbstractRuleEngineRules:
        """
        Update a ``draft`` rule version under row lock and revision token check.

        Args:
            user (Any): Authenticated user with change permission.
            rule_id (str | UUID): Draft rule UUID.
            revision_token (str): Current revision token from prior read.
            description (str | None, optional): Updated description.
            input_schema (dict[str, Any] | None, optional): Updated input schema.
            output_schema (dict[str, Any] | None, optional): Updated output schema.
            rule (dict[str, Any] | None, optional): Updated rule DSL document.
            context (dict[str, Any] | None, optional): Updated static context.

        Returns:
            AbstractRuleEngineRules: Updated draft instance.

        Raises:
            RuleImmutabilityError: Target row is not a ``draft``.
            RuleLifecycleError: Target row is soft-deleted.
            RuleConcurrencyError: ``revision_token`` is stale.
        """
        authorize_change(user)
        with transaction.atomic():
            rule_obj = _lock_and_check_rule(
                rule_id,
                revision_token=revision_token,
                action="update",
                required_status=RuleStatus.DRAFT,
                status_error_cls=RuleImmutabilityError,
            )
            if description is not None:
                rule_obj.description = description
            if input_schema is not None:
                rule_obj.input_schema = copy.deepcopy(input_schema)
            if output_schema is not None:
                rule_obj.output_schema = copy.deepcopy(output_schema)
            if rule is not None:
                rule_obj.rule = copy.deepcopy(rule)
            if context is not None:
                rule_obj.context = copy.deepcopy(context)
            _check_snapshot_size(
                input_schema=rule_obj.input_schema,
                output_schema=rule_obj.output_schema,
                rule=rule_obj.rule,
                context=rule_obj.context,
            )
            rule_obj.save()
            return rule_obj

    def validate_draft(
        self,
        user: Any,
        rule_id: str | UUID,
    ) -> list[ValidationIssue]:
        """
        Validate a persisted rule version against the active frozen registries.

        Args:
            user (Any): Authenticated user with change permission.
            rule_id (str | UUID): Rule UUID.

        Returns:
            list[ValidationIssue]: Collected RFC 6901 diagnostics (empty if valid).
        """
        authorize_change(user)
        rule_obj = Rule.objects.get_by_id(rule_id)
        _check_snapshot_size(
            input_schema=rule_obj.input_schema,
            output_schema=rule_obj.output_schema,
            rule=rule_obj.rule,
            context=rule_obj.context,
        )
        return self._engine.validate_definition(
            rule=rule_obj.rule,
            config=rule_obj.context,
            input_schema=rule_obj.input_schema,
            output_schema=rule_obj.output_schema,
        )

    def validate_candidate(
        self,
        user: Any,
        *,
        rule: Mapping[str, Any] | None = None,
        context: Mapping[str, Any] | None = None,
        input_schema: Mapping[str, Any] | None = None,
        output_schema: Mapping[str, Any] | None = None,
    ) -> list[ValidationIssue]:
        """
        Validate an unsaved candidate rule snapshot without writing to the database.

        Args:
            user (Any): Authenticated user with change permission.
            rule (Mapping[str, Any] | None, optional): Candidate rule DSL document.
            context (Mapping[str, Any] | None, optional): Static read-only config.
            input_schema (Mapping[str, Any] | None, optional): Input JSON Schema.
            output_schema (Mapping[str, Any] | None, optional): Output JSON Schema.

        Returns:
            list[ValidationIssue]: Collected RFC 6901 diagnostics (empty if valid).

        Raises:
            RulePermissionError: User lacks change permission.
            RulePayloadLimitError: Combined snapshot exceeds ``MAX_SNAPSHOT_BYTES``.
        """
        authorize_change(user)
        in_schema = {} if input_schema is None else copy.deepcopy(dict(input_schema))
        out_schema = {} if output_schema is None else copy.deepcopy(dict(output_schema))
        rule_doc = {} if rule is None else copy.deepcopy(dict(rule))
        ctx_doc = {} if context is None else copy.deepcopy(dict(context))
        _check_snapshot_size(
            input_schema=in_schema,
            output_schema=out_schema,
            rule=rule_doc,
            context=ctx_doc,
        )
        return self._engine.validate_definition(
            rule=rule_doc,
            config=ctx_doc,
            input_schema=in_schema,
            output_schema=out_schema,
        )

    def publish(
        self,
        user: Any,
        rule_id: str | UUID,
        *,
        revision_token: str,
    ) -> AbstractRuleEngineRules:
        """
        Validate and atomically publish a ``draft`` rule version.

        Args:
            user (Any): Authenticated user with publish permission.
            rule_id (str | UUID): Draft rule UUID.
            revision_token (str): Current revision token from prior read.

        Returns:
            AbstractRuleEngineRules: Newly published rule row.

        Raises:
            RuleLifecycleError: Rule is soft-deleted or not in ``draft`` status.
            RuleConcurrencyError: ``revision_token`` is stale.
            InvalidDefinitionError: Validation produced one or more issues.
        """
        authorize_publish(user)
        with transaction.atomic():
            rule_obj = _lock_and_check_rule(
                rule_id,
                revision_token=revision_token,
                action="publish",
                required_status=RuleStatus.DRAFT,
            )
            _check_snapshot_size(
                input_schema=rule_obj.input_schema,
                output_schema=rule_obj.output_schema,
                rule=rule_obj.rule,
                context=rule_obj.context,
            )
            issues = self._engine.validate_definition(
                rule=rule_obj.rule,
                config=rule_obj.context,
                input_schema=rule_obj.input_schema,
                output_schema=rule_obj.output_schema,
            )
            if issues:
                raise InvalidDefinitionError(
                    f"Rule '{rule_obj.name}@{rule_obj.version}' failed validation and cannot be published.",
                    issues=issues,
                )
            rule_obj.status = RuleStatus.PUBLISHED
            rule_obj.save(update_fields=["status", "modified"])
            return rule_obj

    def retire(
        self,
        user: Any,
        rule_id: str | UUID,
        *,
        revision_token: str,
    ) -> AbstractRuleEngineRules:
        """
        Atomically retire a ``published`` rule version and invalidate its cache.

        Args:
            user (Any): Authenticated user with retire permission.
            rule_id (str | UUID): Published rule UUID.
            revision_token (str): Current revision token from prior read.

        Returns:
            AbstractRuleEngineRules: Retired rule row.

        Raises:
            RuleLifecycleError: Rule is soft-deleted or not in ``published`` status.
            RuleConcurrencyError: ``revision_token`` is stale.
        """
        authorize_retire(user)
        schema_name = get_current_schema_name()
        with transaction.atomic():
            rule_obj = _lock_and_check_rule(
                rule_id,
                revision_token=revision_token,
                action="retire",
                required_status=RuleStatus.PUBLISHED,
            )
            rule_obj.status = RuleStatus.RETIRED
            rule_obj.save(update_fields=["status", "modified"])
        self._cache.invalidate_rule(schema_name, str(rule_obj.pk))
        return rule_obj

    def remove(
        self,
        user: Any,
        rule_id: str | UUID,
        *,
        revision_token: str,
    ) -> AbstractRuleEngineRules:
        """
        Soft-delete a rule version and invalidate its compiled-cache entries.

        Args:
            user (Any): Authenticated user with delete permission.
            rule_id (str | UUID): Rule UUID.
            revision_token (str): Current revision token from prior read.

        Returns:
            AbstractRuleEngineRules: Soft-deleted rule row.

        Raises:
            RuleLifecycleError: Rule is already soft-deleted.
            RuleConcurrencyError: ``revision_token`` is stale.
        """
        authorize_delete(user)
        schema_name = get_current_schema_name()
        with transaction.atomic():
            rule_obj = _lock_and_check_rule(
                rule_id,
                revision_token=revision_token,
                action="remove",
            )
            rule_obj.delete(soft=True, deleted_by=user)
        self._cache.invalidate_rule(schema_name, str(rule_obj.pk))
        return rule_obj

    def list_components(self, user: Any) -> dict[str, list[dict[str, Any]]]:
        """
        Return metadata for all registered actions, strategies, policies, and functions.

        Args:
            user (Any): Authenticated user with view permission.

        Returns:
            dict[str, list[dict[str, Any]]]: Component metadata grouped by kind.
        """
        authorize_view(user)
        return list_registered_components()

    def dry_run(
        self,
        user: Any,
        payload: Mapping[str, JSONValue],
        *,
        rule_id: str | UUID | None = None,
        candidate: Mapping[str, Any] | None = None,
        limits: ExecutionLimitsOverride | Mapping[str, JSONValue] | None = None,
        trace_level: TraceLevel = TraceLevel.BASIC,
        trace_redactor: Callable[[dict[str, JSONValue]], dict[str, JSONValue]]
        | None = None,
    ) -> dict[str, Any]:
        """
        Execute a saved rule or unsaved candidate without caching or DB writes.

        Requires ``evaluate_rule`` permission, and additionally ``debug_rule``
        when ``trace_level`` is not ``TraceLevel.OFF``.

        Args:
            user (Any): Authenticated user.
            payload (Mapping[str, JSONValue]): Input JSON object.
            rule_id (str | UUID | None, optional): Existing rule UUID to test.
            candidate (Mapping[str, Any] | None, optional): Unsaved dict with
                ``rule``, ``context``, ``input_schema``, ``output_schema``.
            limits (ExecutionLimitsOverride | Mapping[str, JSONValue] | None, optional):
                Tightening-only execution limits.
            trace_level (TraceLevel, optional): Trace verbosity.
                Defaults to ``TraceLevel.BASIC``.
            trace_redactor (Callable | None, optional): Optional trace redactor.

        Returns:
            dict[str, Any]: Output, ``final_state``, ``states_visited``,
                ``counters``, ``trace``, and ``trace_truncated``.

        Raises:
            ValueError: Neither or both of ``rule_id`` and ``candidate`` provided.
            RulePayloadLimitError: Payload or snapshot exceeds configured byte cap.
            RuleEngineError: Validation or runtime execution failure (with trace).
        """
        authorize_evaluate(user)
        if trace_level != TraceLevel.OFF:
            authorize_debug(user)
        max_payload = get_rules_engine_settings().MAX_DRY_RUN_PAYLOAD_BYTES
        check_json_byte_size(
            dict(payload), max_bytes=max_payload, label="Dry-run payload"
        )
        definition = self._resolve_dry_run_definition(
            rule_id=rule_id, candidate=candidate
        )
        _check_snapshot_size(**definition)
        result = self._engine.execute(
            rule=definition["rule"],
            config=definition["context"],
            input_schema=definition["input_schema"],
            output_schema=definition["output_schema"],
            payload=payload,
            limits=limits,
            trace_level=trace_level,
            trace_redactor=trace_redactor,
        )
        return {
            "rule_response": result.output,
            "final_state": result.final_state,
            "states_visited": list(result.states_visited),
            "counters": result.counters,
            "trace": [event.to_dict() for event in result.trace],
            "trace_truncated": result.trace_truncated,
        }

    def _resolve_dry_run_definition(
        self,
        *,
        rule_id: str | UUID | None,
        candidate: Mapping[str, Any] | None,
    ) -> dict[str, dict[str, Any]]:
        """
        Extract executable JSON fields from exactly one of ``rule_id`` or ``candidate``.
        """
        if (rule_id is None) == (candidate is None):
            raise ValueError("Provide exactly one of 'rule_id' or 'candidate'.")
        if rule_id is not None:
            rule_obj = Rule.objects.get_by_id(rule_id)
            return {
                "input_schema": copy.deepcopy(rule_obj.input_schema),
                "output_schema": copy.deepcopy(rule_obj.output_schema),
                "rule": copy.deepcopy(rule_obj.rule),
                "context": copy.deepcopy(rule_obj.context),
            }
        assert candidate is not None
        return {
            "input_schema": copy.deepcopy(dict(candidate.get("input_schema") or {})),
            "output_schema": copy.deepcopy(dict(candidate.get("output_schema") or {})),
            "rule": copy.deepcopy(dict(candidate.get("rule") or {})),
            "context": copy.deepcopy(dict(candidate.get("context") or {})),
        }
