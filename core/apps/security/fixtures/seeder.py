"""
Fixture seeders for provisioning an initial active primary ``SecurityKey`` per schema.
"""

from __future__ import annotations

import logging
import typing

from django.conf import settings

from core.apps.security.services.key_manager import KeyManager
from core.libraries.seeder import BaseSeeder, FileBasedLoader

if typing.TYPE_CHECKING:
    from django.db import models

LOGGER = logging.getLogger(__name__)


class SecurityKeyFixtureSeeder(BaseSeeder):
    """
    Idempotently provision an ``ACTIVE`` primary ``SecurityKey`` per organization schema.

    Reads non-secret configuration (such as ``algorithm``) from
    ``fixtures/security_key/*.json`` and delegates DEK generation and wrapping to
    ``KeyManager.provision_primary_key()`` using the configured ``KEY_PROVIDER`` and
    ``ACTIVE_KEK_ID``.
    """

    is_fixture: bool = True
    tenant_type: str = settings.TENANT_TYPE_ORGANIZATION
    execution_order: int = 1

    loader = FileBasedLoader(
        dir_name="security_key",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )

    def run(
        self,
        data: dict[str, typing.Any] | list[dict[str, typing.Any]] | None = None,
    ) -> list[models.Model]:
        """
        Provision the schema's primary ``SecurityKey`` from fixture metadata.

        Args:
            data (dict | list[dict], optional): Optional override records.

        Returns:
            list[models.Model]: Provisioned or existing primary ``SecurityKey`` instance(s).
        """
        records = self._load_records(data)
        manager = KeyManager()
        instances: list[models.Model] = []

        for item in records:
            algorithm = item.get("algorithm")
            key = manager.provision_primary_key(algorithm=algorithm)
            LOGGER.info(
                "[%s] Ensured active primary %s.",
                self.seeder_label,
                key,
            )
            instances.append(key)

        return instances

    def _load_records(
        self,
        data: dict[str, typing.Any] | list[dict[str, typing.Any]] | None,
    ) -> list[dict[str, typing.Any]]:
        """
        Normalize explicit data or load records from ``self.loader``.
        """
        if data is None:
            loaded = self.loader.get_data() if self.loader is not None else [{}]
            return [loaded] if isinstance(loaded, dict) else list(loaded)
        return [data] if isinstance(data, dict) else list(data)


class PublicSecurityKeyFixtureSeeder(SecurityKeyFixtureSeeder):
    """
    Idempotently provision an ``ACTIVE`` primary ``SecurityKey`` in the public schema.
    """

    tenant_type: str = settings.TENANT_TYPE_PUBLIC
