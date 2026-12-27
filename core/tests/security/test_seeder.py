"""
Tests for ``SecurityKeyFixtureSeeder`` and ``PublicSecurityKeyFixtureSeeder``.
"""

import pytest
from django.conf import settings

from core.apps.security import get_security_key_model
from core.apps.security.constants import EncryptionAlgorithm, KeyStatus
from core.apps.security.fixtures.seeder import (
    PublicSecurityKeyFixtureSeeder,
    SecurityKeyFixtureSeeder,
)
from core.libraries.seeder.registry import fixture_registry, seeder_registry


class TestSecurityKeyFixtureSeederRegistry:
    def test_seeders_registered_in_both_registries(self) -> None:
        """Both security key fixture seeders are registered in seeder and fixture registries."""
        assert (
            seeder_registry.get("security_key_fixture_seeder")
            is SecurityKeyFixtureSeeder
        )
        assert (
            fixture_registry.get("security_key_fixture_seeder")
            is SecurityKeyFixtureSeeder
        )
        assert (
            fixture_registry.get("public_security_key_fixture_seeder")
            is PublicSecurityKeyFixtureSeeder
        )
        assert PublicSecurityKeyFixtureSeeder.tenant_type == settings.TENANT_TYPE_PUBLIC


@pytest.mark.django_db
class TestSecurityKeyFixtureSeederExecution:
    def test_provisions_primary_key_idempotently(self) -> None:
        """Running SecurityKeyFixtureSeeder provisions one ACTIVE primary key idempotently."""
        SecurityKey = get_security_key_model()
        SecurityKey.objects.all().delete()

        first = SecurityKeyFixtureSeeder().run()
        second = SecurityKeyFixtureSeeder().run()

        assert len(first) == 1
        assert len(second) == 1
        assert first[0].pk == second[0].pk
        assert first[0].status == KeyStatus.ACTIVE
        assert first[0].is_primary is True
        assert first[0].algorithm == EncryptionAlgorithm.FERNET
        assert SecurityKey.objects.count() == 1
