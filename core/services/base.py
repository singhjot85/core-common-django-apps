"""
Shared base classes for core services and decoupled log adapters.
"""

import abc
import inspect
import logging
from typing import Any

from django.apps import apps as django_apps
from django.conf import settings
from django.db import transaction

LOGGER = logging.getLogger(__name__)


class BaseServiceLogAdapter(abc.ABC):
    """
    Base template interface for service audit/execution log adapters.

    Each service defines a specialized subclass (e.g. ``EmailServiceLogAdapter``)
    declaring the logging hooks emitted during execution. Domain apps implement
    concrete adapters to persist records into their own database log models
    without coupling the service package to ``core.apps.*``.
    """

    @abc.abstractmethod
    def record(self, *args: Any, **kwargs: Any) -> Any:
        """
        Record a service execution or audit event.

        Args:
            *args (Any): Positional event payload defined by the concrete adapter.
            **kwargs (Any): Keyword event payload defined by the concrete adapter.

        Returns:
            Any: Optional identifier or tracking reference from the persistence backend.
        """
        raise NotImplementedError


class BaseService:
    """
    Base class for domain-agnostic services with ``Integration`` resolution,
    automatic mock routing via ``__new__``, credential extraction, and log adapters.

    Subclasses set ``SERVICE_KEY`` matching ``Integration.integration_key`` (when
    backed by an integration record) and optionally ``MOCK_SERVICE_CLASS``. On
    instantiation, ``__new__`` looks up ``Integration.objects.get(integration_key=cls.SERVICE_KEY)``;
    if missing or unavailable, it falls back to ``mock=kwargs.get("mock", True)`` and
    returns ``MOCK_SERVICE_CLASS`` when mock mode is active.
    """

    SERVICE_KEY: str | None = None
    MOCK_SERVICE_CLASS: type["BaseService"] | None = None
    MOCK_BACKEND_CLASS: Any = None

    def __new__(cls, *args: Any, **kwargs: Any) -> "BaseService":
        """
        Resolve tenant ``Integration`` state and instantiate live or mock service class.
        """
        integration = kwargs.get("integration")
        if integration is None and cls.SERVICE_KEY:
            integration = cls._resolve_integration()

        default_mock = (
            bool(getattr(integration, "mock", True))
            if integration is not None
            else True
        )
        is_mock = bool(kwargs.get("mock", default_mock))

        target_cls = cls
        if (
            is_mock
            and cls.MOCK_SERVICE_CLASS is not None
            and cls is not cls.MOCK_SERVICE_CLASS
        ):
            target_cls = cls.MOCK_SERVICE_CLASS

        LOGGER.debug(
            "Resolved service %s -> %s (service_key=%s, integration=%s, mock=%s)",
            cls.__name__,
            target_cls.__name__,
            cls.SERVICE_KEY,
            getattr(integration, "pk", None),
            is_mock,
        )

        instance = super().__new__(target_cls)
        instance.integration = integration
        instance.credentials = instance._extract_credentials(
            integration=integration,
            explicit_credentials=kwargs.get("credentials"),
        )
        if not isinstance(instance, cls):
            instance.__init__(*args, **kwargs)
        return instance

    def __init__(
        self,
        log_adapter: BaseServiceLogAdapter | None = None,
        *,
        integration: Any = None,
        credentials: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the service with an optional default log adapter and metadata.

        Args:
            log_adapter (BaseServiceLogAdapter, optional): Default adapter used when a
                call does not supply an explicit override.
            integration (Any, optional): Explicit ``Integration`` model instance.
            credentials (dict[str, Any], optional): Explicit provider credentials mapping.
            **kwargs (Any): Extra constructor keyword arguments consumed by ``__new__``.
        """
        self.log_adapter = log_adapter
        if not hasattr(self, "integration"):
            self.integration = integration
        if not hasattr(self, "credentials"):
            self.credentials = self._extract_credentials(
                integration=self.integration,
                explicit_credentials=credentials,
            )

    @classmethod
    def _resolve_integration(cls) -> Any:
        """
        Resolve the ``Integration`` record matching ``cls.SERVICE_KEY`` without hard app imports.
        """
        if not cls.SERVICE_KEY or not settings.configured:
            return None
        try:
            integration_model_label = getattr(
                settings,
                "INTEGRATIONS_INTEGRATION_MODEL",
                "integrations.Integration",
            )
            Integration = django_apps.get_model(
                integration_model_label, require_ready=False
            )
            with transaction.atomic():
                return Integration.objects.get(integration_key=cls.SERVICE_KEY)
        except Exception as exc:
            LOGGER.debug(
                "Integration lookup skipped/missed for service_key=%s: %s",
                cls.SERVICE_KEY,
                exc,
            )
            return None

    @staticmethod
    def _extract_credentials(
        integration: Any = None,
        explicit_credentials: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Derive provider credentials dictionary from ``Integration.credentials.details``.
        """
        creds: dict[str, Any] = {}
        cred_obj = getattr(integration, "credentials", None) if integration else None
        if cred_obj is not None:
            details = getattr(cred_obj, "details", None)
            if isinstance(details, dict):
                creds.update(details)
        if explicit_credentials:
            creds.update(explicit_credentials)
        return creds

    def build_backend(
        self,
        backend_class: Any,
        credentials: dict[str, Any] | None = None,
    ) -> Any:
        """
        Instantiate a backend class, forwarding accepted keys from ``self.credentials``.
        """
        if not callable(backend_class):
            return backend_class
        creds = dict(self.credentials or {})
        if credentials:
            creds.update(credentials)
        if not creds:
            return backend_class()

        sig = inspect.signature(backend_class.__init__)
        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return backend_class(**creds)
        filtered = {k: v for k, v in creds.items() if k in params}
        return backend_class(**filtered)
