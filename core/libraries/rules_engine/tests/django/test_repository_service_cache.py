"""
Tests for ``RuleRepository``, ``RuleEngineService``, ``CompiledRuleCache``, and safe logging.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from core.libraries.rules_engine.cache import CompiledRuleCache
from core.libraries.rules_engine.core.exceptions import (
    InvalidDefinitionError,
    RuleNotFoundError,
    RuleVersionNotFoundError,
)
from core.libraries.rules_engine.factories import RuleEngineRulesFactory
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.services import RuleEngineService
from core.libraries.rules_engine.tests.django.conftest import (
    make_threshold_rule_definition,
)


@pytest.mark.django_db
class TestRepositoryAndServiceResolution:
    """
    Verify latest/explicit resolution, drafts/removed rejection, and execute envelope.
    """

    def test_execute_envelope_and_execute_rule_delegation(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        execute() returns envelope keys and execute_rule() returns the identical rule_response.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="env-rule", version="1.0.0", **defn
        )
        published = authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        envelope = engine_service.execute("ENV-RULE", {"amount": 25})
        direct = engine_service.execute_rule("env-rule", {"amount": 25})

        assert set(envelope.keys()) == {"rule_response", "name", "version", "id"}
        assert envelope["name"] == "env-rule"
        assert envelope["version"] == "1.0.0"
        assert envelope["id"] == str(published.pk)
        assert envelope["rule_response"] == {"approved": True, "threshold_used": 50}
        assert direct == envelope["rule_response"]

    def test_unknown_rule_vs_missing_version_raise_distinct_errors(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Missing latest rule raises RuleNotFoundError; missing explicit version raises RuleVersionNotFoundError.
        """
        with pytest.raises(RuleNotFoundError):
            engine_service.execute("does-not-exist", {})

        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="known-rule", version="1.0.0", **defn
        )
        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        with pytest.raises(RuleVersionNotFoundError):
            engine_service.execute("known-rule", {"amount": 10}, version="9.9.9")

    def test_retired_executable_explicitly_but_draft_and_removed_rejected(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Retired rows execute by explicit version only; drafts and removed rows are always rejected.
        """
        defn = make_threshold_rule_definition(threshold=40)
        v1 = authoring_service.create_draft(
            rule_admin_user, name="ver-rule", version="1.0.0", **defn
        )
        v1 = authoring_service.publish(
            rule_admin_user,
            v1.pk,
            revision_token=authoring_service.revision_token(v1),
        )
        v1 = authoring_service.retire(
            rule_admin_user,
            v1.pk,
            revision_token=authoring_service.revision_token(v1),
        )
        authoring_service.create_draft(
            rule_admin_user, name="ver-rule", version="2.0.0", **defn
        )

        with pytest.raises(RuleNotFoundError):
            engine_service.execute("ver-rule", {"amount": 30})
        with pytest.raises(RuleVersionNotFoundError):
            engine_service.execute("ver-rule", {"amount": 30}, version="2.0.0")

        res = engine_service.execute("ver-rule", {"amount": 30}, version="1.0.0")
        assert res["rule_response"] == {"approved": True, "threshold_used": 40}

        authoring_service.remove(
            rule_admin_user,
            v1.pk,
            revision_token=authoring_service.revision_token(v1),
        )
        with pytest.raises(RuleVersionNotFoundError):
            engine_service.execute("ver-rule", {"amount": 30}, version="1.0.0")


@pytest.mark.django_db
class TestCompiledRuleCacheAndLogging:
    """
    Verify LRU eviction, DB-first invalidation, revision changes, failed compile, and safe logging.
    """

    def test_cache_hit_miss_and_retire_stops_latest_execution_immediately(
        self,
        authoring_service: Any,
        engine_service: Any,
        fresh_cache: CompiledRuleCache,
        rule_admin_user: Any,
    ) -> None:
        """
        Repeated runs hit cache; retiring immediately stops latest lookup even before manual clear.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="cached-rule", version="1.0.0", **defn
        )
        published = authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        engine_service.execute("cached-rule", {"amount": 10})
        assert fresh_cache.stats()["misses"] == 1
        assert fresh_cache.stats()["hits"] == 0

        engine_service.execute("cached-rule", {"amount": 20})
        assert fresh_cache.stats()["hits"] == 1

        authoring_service.retire(
            rule_admin_user,
            published.pk,
            revision_token=authoring_service.revision_token(published),
        )
        assert fresh_cache.stats()["size"] == 0
        with pytest.raises(RuleNotFoundError):
            engine_service.execute("cached-rule", {"amount": 10})

    def test_cache_revision_change_triggers_miss(
        self,
        authoring_service: Any,
        rule_repository: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Changing the engine revision hash forces a cache miss and recompilation.
        """
        revision = {"value": "rev-1"}
        cache = CompiledRuleCache(max_size=8)
        service = RuleEngineService(
            repository=rule_repository,
            cache=cache,
            revision_provider=lambda: revision["value"],
        )
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="rev-rule", version="1.0.0", **defn
        )
        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        service.execute("rev-rule", {"amount": 10})
        service.execute("rev-rule", {"amount": 10})
        assert cache.stats()["misses"] == 1
        assert cache.stats()["hits"] == 1

        revision["value"] = "rev-2"
        service.execute("rev-rule", {"amount": 10})
        assert cache.stats()["misses"] == 2
        assert cache.stats()["size"] == 2

    def test_cache_lru_eviction_and_zero_max_size_disable(self) -> None:
        """
        LRU cache evicts the least-recently-used key; max_size=0 stores nothing.
        """
        cache = CompiledRuleCache(max_size=2)
        dummy = object()
        k1 = ("t1", "r1", "rev", "d1")
        k2 = ("t1", "r2", "rev", "d2")
        k3 = ("t1", "r3", "rev", "d3")

        cache.put(k1, dummy)  # type: ignore[arg-type]
        cache.put(k2, dummy)  # type: ignore[arg-type]
        assert cache.get(k1) is dummy  # k1 becomes most-recently-used
        cache.put(k3, dummy)  # type: ignore[arg-type]

        assert cache.get(k2) is None
        assert cache.get(k1) is dummy
        assert cache.get(k3) is dummy
        assert cache.stats()["evictions"] == 1

        disabled = CompiledRuleCache(max_size=0)
        disabled.put(k1, dummy)  # type: ignore[arg-type]
        assert disabled.get(k1) is None
        assert disabled.stats()["size"] == 0

    def test_failed_compile_is_never_cached(
        self,
        engine_service: Any,
        fresh_cache: CompiledRuleCache,
    ) -> None:
        """
        Corrupted published rule failing compile leaves the cache empty.
        """
        RuleEngineRulesFactory(
            name="broken-compile",
            version="1.0.0",
            status=RuleStatus.PUBLISHED,
            rule={"dsl_version": 1, "initial_state": "nope", "states": {}},
        )

        with pytest.raises(InvalidDefinitionError):
            engine_service.execute("broken-compile", {})

        assert fresh_cache.stats()["size"] == 0

    def test_logging_emits_safe_metadata_and_omits_sensitive_payloads(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """
        Structured logs contain identifiers and timing while omitting payload, output, and config values.
        """
        config_canary = "CONFIG_OMISSION_CANARY"
        payload_canary = "PAYLOAD_OMISSION_CANARY"
        defn = {
            "input_schema": {
                "type": "object",
                "properties": {"secret_note": {"type": "string"}},
                "required": ["secret_note"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {"echo": {"type": "string"}},
                "required": ["echo"],
                "additionalProperties": False,
            },
            "context": {"token": config_canary},
            "rule": {
                "dsl_version": 1,
                "initial_state": "echo",
                "defaults": {"output": {"echo": ""}},
                "states": {
                    "echo": {
                        "terminal": True,
                        "rules": [
                            {
                                "id": "copy",
                                "then": [
                                    {
                                        "action": "set",
                                        "target": "output.echo",
                                        "expression": "input.secret_note",
                                    }
                                ],
                            }
                        ],
                    }
                },
            },
        }
        draft = authoring_service.create_draft(
            rule_admin_user, name="log-rule", version="1.0.0", **defn
        )
        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        with caplog.at_level(
            logging.INFO, logger="core.libraries.rules_engine.services"
        ):
            engine_service.execute("log-rule", {"secret_note": payload_canary})

        assert any(rec.message.startswith("rule_executed ") for rec in caplog.records)
        rendered = " ".join(
            f"{rec.getMessage()} {rec.__dict__}" for rec in caplog.records
        )
        assert "log-rule" in rendered
        assert "1.0.0" in rendered
        assert payload_canary not in rendered
        assert config_canary not in rendered
