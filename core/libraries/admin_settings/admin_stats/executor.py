"""
Register, evaluate, and cache request-scoped admin dashboard stats.
"""

import inspect
import re
from abc import ABC, abstractmethod
from typing import Any, TypedDict

from django.core.cache import cache
from django.db import connection, models
from django.utils import timezone
from rest_framework import serializers

from ..registry import admin_stat_public_registry, admin_stat_tenant_registry
from .contracts import (
    AdminStatsInput,
    AdminStatsOutput,
    CountStatSerializer,
    StatOutputType,
)


class CachedStat(TypedDict):
    """
    Store validated count data and the time it was computed.
    """

    data: dict[str, int]
    computed_at: str


class BaseStatsQueryBuilder:
    """
    Count rows from a named manager and validate the aggregate output.
    """

    model: type[models.Model]
    manager: str
    serializer: type[serializers.Serializer] = CountStatSerializer

    def __init__(self, stat_input: AdminStatsInput) -> None:
        """
        Keep the current request available for provider-specific scopes.
        """
        self.stat_input = stat_input

    def get_select_related(self) -> tuple[str, ...]:
        """
        Return relations needed by a provider's query.
        """
        return ()

    def get_prefetch_related(self) -> tuple[str, ...]:
        """
        Return collections needed by a provider's query.
        """
        return ()

    def get_query(self) -> models.Q:
        """
        Return the predicate applied to the named manager.
        """
        raise NotImplementedError(
            f"Get query not implemented for stat: {self.__class__.__name__}"
        )

    def get_serializer_context(self) -> dict[str, Any]:
        """
        Return context used when validating the aggregate.
        """
        return {}

    def execute_query(self) -> dict[str, int]:
        """
        Count matching rows and validate the result without loading rows.
        """
        manager = getattr(self.model, self.manager)
        count = (
            manager.select_related(*self.get_select_related())
            .prefetch_related(*self.get_prefetch_related())
            .filter(self.get_query())
            .count()
        )
        serializer = self.serializer(
            data={"count": count}, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)


class BaseAdminStats(ABC):
    """
    Register a count provider and cache its output for the current user.
    """

    key: str = ""
    label: str = ""
    output_type: StatOutputType | None = None
    builder: type[BaseStatsQueryBuilder] | None = None
    admin_order: int | None = None
    cache_timeout: int = 60
    is_public_scoped: bool = False
    is_tenant_scoped: bool = False

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """
        Validate and register each complete stat subclass.
        """
        super().__init_subclass__(**kwargs)

        if inspect.isabstract(cls):
            return
        cls._validate_subclass()
        if cls.is_tenant_scoped:
            admin_stat_tenant_registry.register(cls, key=cls.key)
        if cls.is_public_scoped:
            admin_stat_public_registry.register(cls, key=cls.key)

    @classmethod
    def _validate_subclass(cls) -> None:
        """
        Reject malformed keys, display metadata, or builders at import time.
        """
        if not isinstance(cls.key, str) or not re.fullmatch(
            r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", cls.key
        ):
            raise ValueError("Admin stat keys must be namespaced, such as app.stat.")

        if not isinstance(cls.label, str) or not cls.label.strip():
            raise ValueError("Admin stats need a label.")

        if not isinstance(cls.output_type, StatOutputType):
            raise ValueError("Admin stats need a valid output_type.")

        if not isinstance(cls.admin_order, int) or isinstance(cls.admin_order, bool):
            raise ValueError("Admin stats need an integer admin_order.")

        if not isinstance(cls.builder, type) or not issubclass(
            cls.builder, BaseStatsQueryBuilder
        ):
            raise ValueError("Admin stats need a BaseStatsQueryBuilder subclass.")
        if not cls.is_tenant_scoped and not cls.is_public_scoped:
            raise ValueError("Admin stats need at least one site scope.")

    def __init__(self, stat_input: AdminStatsInput) -> None:
        """
        Bind a stat provider to one admin request and site.
        """
        self.stat_input = stat_input

    @abstractmethod
    def has_permission(self) -> bool:
        """
        Return whether the user may view or refresh this stat.
        """

    def get_cache_key(self) -> str:
        """
        Separate cached results by site, schema, stat, and user.
        """
        return (
            f"admin-stat:{self.stat_input.site.name}:{connection.schema_name}:"
            f"{self.key}:{self.stat_input.request.user.pk}"
        )

    def fetch_from_cache(self) -> CachedStat | None:
        """
        Return a prior response, including zero counts, when present.
        """
        return cache.get(self.get_cache_key())

    def fetch_from_db(self) -> dict[str, int]:
        """
        Evaluate the provider's builder against the current database.
        """
        assert self.builder is not None
        return self.builder(self.stat_input).execute_query()

    def fetch_stats(self, *, refresh: bool = False) -> CachedStat:
        """
        Use a cached count or recompute and store a fresh response.

        Side effects:
            Stores a fresh result in the configured cache on a miss or refresh.
        """
        if not refresh and (cached := self.fetch_from_cache()) is not None:
            return cached

        data = self.fetch_from_db()
        response: CachedStat = {"data": data, "computed_at": timezone.now().isoformat()}
        cache.set(self.get_cache_key(), response, timeout=self.cache_timeout)

        return response

    def get_response(self, *, refresh: bool = False) -> AdminStatsOutput:
        """
        Return the stat metadata and its cached or fresh aggregate.
        """
        response = self.fetch_stats(refresh=refresh)
        assert self.output_type is not None
        assert self.admin_order is not None
        return AdminStatsOutput(
            key=self.key,
            label=self.label,
            output_type=self.output_type,
            admin_order=self.admin_order,
            data=response["data"],
            computed_at=response["computed_at"],
        )
