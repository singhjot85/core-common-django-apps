"""
Runtime rule execution service with tenant-scoped DB resolution, LRU compiled-plan
caching, and safe structured observability logging.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from core.libraries.rules_engine.cache import get_compiled_rule_cache
from core.libraries.rules_engine.core.exceptions import RuleEngineError
from core.libraries.rules_engine.core.tracing.collector import TraceLevel
from core.libraries.rules_engine.registrations import (
    get_engine_revision,
    get_rule_engine,
)
from core.libraries.rules_engine.repositories import RuleRepository
from core.libraries.rules_engine.runtime import (
    compute_content_digest,
    get_current_schema_name,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from core.libraries.rules_engine.cache import CompiledRuleCache
    from core.libraries.rules_engine.core.budget import ExecutionLimitsOverride
    from core.libraries.rules_engine.core.compiler import CompiledRule
    from core.libraries.rules_engine.core.engine import RuleEngine
    from core.libraries.rules_engine.core.types import JSONValue
    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules

LOGGER = logging.getLogger(__name__)


class RuleEngineService:
    """
    Execute persisted tenant-scoped rules through the pure-Python ``RuleEngine``.

    Always resolves the active database row first so retirements, soft deletes,
    and schema boundaries are respected even when a compiled plan is cached.
    """

    def __init__(
        self,
        *,
        repository: RuleRepository | None = None,
        cache: CompiledRuleCache | None = None,
        engine: RuleEngine | None = None,
        revision_provider: Callable[[], str] | None = None,
    ) -> None:
        """
        Wire repository, compiled-plan cache, engine facade, and revision provider.

        Args:
            repository (RuleRepository | None, optional): Persistence repository.
            cache (CompiledRuleCache | None, optional): Bounded LRU plan cache.
            engine (RuleEngine | None, optional): Frozen pure-Python engine.
            revision_provider (Callable[[], str] | None, optional): Callback
                returning the active registry revision hash.
        """
        self._repository = RuleRepository() if repository is None else repository
        self._cache = get_compiled_rule_cache() if cache is None else cache
        self._engine = get_rule_engine() if engine is None else engine
        self._revision_provider = (
            get_engine_revision if revision_provider is None else revision_provider
        )

    def execute(
        self,
        name: str,
        payload: Mapping[str, JSONValue],
        *,
        version: str | None = None,
        limits: ExecutionLimitsOverride | Mapping[str, JSONValue] | None = None,
        trace_level: TraceLevel = TraceLevel.OFF,
        trace_redactor: Callable[[dict[str, JSONValue]], dict[str, JSONValue]]
        | None = None,
    ) -> dict[str, Any]:
        """
        Resolve, compile (with LRU cache), and execute a tenant-scoped rule.

        Logs only safe metadata (schema, rule identifiers, timing, cache hit,
        and error type); never logs raw payloads, outputs, configs, or traces.

        Args:
            name (str): Rule identifier (normalized before lookup).
            payload (Mapping[str, JSONValue]): Input JSON object.
            version (str | None, optional): Explicit semantic version, or None
                to execute the latest active ``published`` version.
            limits (ExecutionLimitsOverride | Mapping[str, JSONValue] | None, optional):
                Tightening-only per-run execution limits.
            trace_level (TraceLevel, optional): Diagnostic trace level.
                Defaults to ``TraceLevel.OFF``.
            trace_redactor (Callable | None, optional): Optional trace redaction hook.

        Returns:
            dict[str, Any]: Envelope containing ``rule_response``, ``name``,
                ``version``, and ``id``.

        Raises:
            RuleTenantContextError: Missing or ``public`` tenant schema.
            RuleNotFoundError: No active published rule for latest lookup.
            RuleVersionNotFoundError: Requested version missing or not executable.
            RuleEngineError: Compilation or runtime execution failure.
        """
        start = time.monotonic()
        schema_name = get_current_schema_name()
        cache_hit = False
        rule_obj: AbstractRuleEngineRules | None = None
        try:
            rule_obj = self._repository.resolve_for_execution(name, version)
            compiled, cache_hit = self._get_or_compile(schema_name, rule_obj)
            result = self._engine.run(
                compiled,
                payload,
                limits=limits,
                trace_level=trace_level,
                trace_redactor=trace_redactor,
            )
            self._log_outcome(
                schema_name=schema_name,
                rule_name=rule_obj.name,
                rule_id=str(rule_obj.pk),
                version=str(rule_obj.version),
                cache_hit=cache_hit,
                duration_ms=_elapsed_ms(start),
                error_type=None,
            )
            return {
                "rule_response": result.output,
                "name": rule_obj.name,
                "version": rule_obj.version,
                "id": str(rule_obj.pk),
            }
        except RuleEngineError as exc:
            self._log_outcome(
                schema_name=schema_name,
                rule_name=rule_obj.name if rule_obj is not None else name,
                rule_id=str(rule_obj.pk) if rule_obj is not None else None,
                version=str(rule_obj.version) if rule_obj is not None else version,
                cache_hit=cache_hit,
                duration_ms=_elapsed_ms(start),
                error_type=type(exc).__name__,
            )
            raise

    def execute_rule(
        self,
        name: str,
        payload: Mapping[str, JSONValue],
        *,
        version: str | None = None,
        limits: ExecutionLimitsOverride | Mapping[str, JSONValue] | None = None,
        trace_level: TraceLevel = TraceLevel.OFF,
        trace_redactor: Callable[[dict[str, JSONValue]], dict[str, JSONValue]]
        | None = None,
    ) -> dict[str, JSONValue]:
        """
        Execute a rule and return only its validated ``rule_response`` payload.

        Delegates directly to ``execute()`` so caching, resolution, and logging
        behave identically.

        Args:
            name (str): Rule identifier.
            payload (Mapping[str, JSONValue]): Input JSON object.
            version (str | None, optional): Optional explicit semantic version.
            limits (ExecutionLimitsOverride | Mapping[str, JSONValue] | None, optional):
                Tightening-only per-run execution limits.
            trace_level (TraceLevel, optional): Diagnostic trace level.
            trace_redactor (Callable | None, optional): Optional trace redaction hook.

        Returns:
            dict[str, JSONValue]: Validated output dictionary from the rule.
        """
        envelope = self.execute(
            name,
            payload,
            version=version,
            limits=limits,
            trace_level=trace_level,
            trace_redactor=trace_redactor,
        )
        return envelope["rule_response"]

    def _get_or_compile(
        self,
        schema_name: str,
        rule_obj: AbstractRuleEngineRules,
    ) -> tuple[CompiledRule, bool]:
        """
        Fetch a compiled plan from cache or compile and insert it on miss.
        """
        revision = self._revision_provider()
        digest = compute_content_digest(
            input_schema=rule_obj.input_schema,
            output_schema=rule_obj.output_schema,
            rule=rule_obj.rule,
            context=rule_obj.context,
        )
        cache_key = (schema_name, str(rule_obj.pk), revision, digest)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached, True
        compiled = self._engine.compile(
            rule=rule_obj.rule,
            config=rule_obj.context,
            input_schema=rule_obj.input_schema,
            output_schema=rule_obj.output_schema,
        )
        self._cache.put(cache_key, compiled)
        return compiled, False

    def _log_outcome(
        self,
        *,
        schema_name: str,
        rule_name: str,
        rule_id: str | None,
        version: str | None,
        cache_hit: bool,
        duration_ms: float,
        error_type: str | None,
    ) -> None:
        """
        Emit a safe structured log record without payloads, outputs, or traces.
        """
        extra = {
            "schema_name": schema_name,
            "rule_name": rule_name,
            "rule_id": rule_id,
            "rule_version": version,
            "cache_hit": cache_hit,
            "duration_ms": round(duration_ms, 3),
            "error_type": error_type,
        }
        if error_type is None:
            LOGGER.info(
                "rule_executed schema=%s name=%s version=%s id=%s cache_hit=%s duration_ms=%.3f",
                schema_name,
                rule_name,
                version,
                rule_id,
                cache_hit,
                duration_ms,
                extra=extra,
            )
            return
        LOGGER.warning(
            "rule_execution_failed schema=%s name=%s version=%s id=%s cache_hit=%s duration_ms=%.3f error_type=%s",
            schema_name,
            rule_name,
            version,
            rule_id,
            cache_hit,
            duration_ms,
            error_type,
            extra=extra,
        )


def _elapsed_ms(start: float) -> float:
    """
    Return elapsed wall-clock milliseconds since ``start``.
    """
    return (time.monotonic() - start) * 1000.0
