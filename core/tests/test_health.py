"""
Tests for the core ``/api/health/`` endpoint and custom probe registration.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from core.apps.users.factories import UserFactory
from core.config.health import (
    HealthCheckView,
    register_health_check,
    unregister_health_check,
)

HEALTH_URL = "/api/health/"


@pytest.mark.django_db
class TestHealthCheckView:
    """Tests for anonymous, non-staff, staff, and custom health-check responses."""

    def setup_method(self) -> None:
        """Initialize a reusable DRF APIRequestFactory."""
        self.factory = APIRequestFactory()

    def test_anonymous_returns_ok_without_services(self) -> None:
        """Unauthenticated callers receive a minimal ok response."""
        request = self.factory.get(HEALTH_URL)
        response = HealthCheckView.as_view()(request)

        assert response.status_code == 200
        assert response.data == {"status": "ok"}

    def test_non_staff_user_returns_ok_without_services(self) -> None:
        """Authenticated non-staff users do not see internal service stats."""
        user = UserFactory(username="health_regular", is_staff=False)
        request = self.factory.get(HEALTH_URL)
        force_authenticate(request, user=user)

        response = HealthCheckView.as_view()(request)

        assert response.status_code == 200
        assert response.data == {"status": "ok"}

    def test_staff_user_receives_service_diagnostics(self) -> None:
        """Authenticated staff users receive per-service health stats."""
        staff = UserFactory(username="health_staff", is_staff=True)
        request = self.factory.get(HEALTH_URL)
        force_authenticate(request, user=staff)

        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = MagicMock()
        mock_cm.__exit__.return_value = False

        mock_inspect = MagicMock()
        mock_inspect.ping.return_value = {"celery@worker-1": {"ok": "pong"}}

        with (
            patch(
                "core.config.health.celery_app.connection_for_read",
                return_value=mock_cm,
            ),
            patch(
                "core.config.health.celery_app.control.inspect",
                return_value=mock_inspect,
            ),
        ):
            response = HealthCheckView.as_view()(request)

        assert response.status_code == 200
        assert response.data["status"] == "ok"
        services = response.data["services"]
        assert set(services.keys()) == {
            "database",
            "cache",
            "broker",
            "celery_worker",
            "celery_beat",
        }
        assert services["database"]["status"] == "ok"
        assert services["cache"]["status"] == "ok"
        assert services["broker"]["status"] == "ok"
        assert services["celery_worker"]["status"] == "ok"
        assert services["celery_worker"]["workers"] == ["celery@worker-1"]
        assert services["celery_beat"]["status"] == "ok"

    def test_staff_user_sees_degraded_when_broker_fails(self) -> None:
        """Broker failure marks overall status degraded."""
        staff = UserFactory(username="health_degraded_staff", is_staff=True)
        request = self.factory.get(HEALTH_URL)
        force_authenticate(request, user=staff)

        mock_cm = MagicMock()
        mock_cm.__enter__.side_effect = OSError("broker unreachable")

        mock_inspect = MagicMock()
        mock_inspect.ping.return_value = None

        with (
            patch(
                "core.config.health.celery_app.connection_for_read",
                return_value=mock_cm,
            ),
            patch(
                "core.config.health.celery_app.control.inspect",
                return_value=mock_inspect,
            ),
        ):
            response = HealthCheckView.as_view()(request)

        assert response.status_code == 200
        assert response.data["status"] == "degraded"
        assert response.data["services"]["broker"]["status"] == "error"
        assert response.data["services"]["celery_worker"]["status"] == "unavailable"

    def test_custom_registered_health_check_included_for_staff(self) -> None:
        """Host-registered health probes appear in staff diagnostics without affecting overall status."""
        staff = UserFactory(username="health_custom_staff", is_staff=True)
        request = self.factory.get(HEALTH_URL)
        force_authenticate(request, user=staff)

        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = MagicMock()
        mock_cm.__exit__.return_value = False

        mock_inspect = MagicMock()
        mock_inspect.ping.return_value = {"celery@worker-1": {"ok": "pong"}}

        register_health_check(
            "address_service",
            lambda: {"status": "unavailable", "detail": "down"},
        )
        try:
            with (
                patch(
                    "core.config.health.celery_app.connection_for_read",
                    return_value=mock_cm,
                ),
                patch(
                    "core.config.health.celery_app.control.inspect",
                    return_value=mock_inspect,
                ),
            ):
                response = HealthCheckView.as_view()(request)
        finally:
            unregister_health_check("address_service")

        assert response.status_code == 200
        assert response.data["status"] == "ok"
        assert response.data["services"]["address_service"] == {
            "status": "unavailable",
            "detail": "down",
        }
