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
    Define the abstract template interface for service audit and execution log adapters.

    Each service declares a specialized subclass exposing event-specific recording
    hooks. Domain apps implement concrete subclasses to persist logs into their
    own database models without coupling ``core.services`` to ``core.apps.*``.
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
    Provide shared ``Integration`` resolution, mock routing, credentials extraction,
    backend construction, and swappable contract/adapter bindings for core services.

    Subclasses define ``SERVICE_KEY`` (matching ``Integration.integration_key``),
    ``INPUT_CONTRACT``, ``OUTPUT_CONTRACT``, ``LOG_ADAPTER``, and optionally
    ``MOCK_SERVICE_CLASS``. On instantiation, ``__new__`` looks up
    ``Integration.objects.get(integration_key=cls.SERVICE_KEY)``; when missing or
    unavailable, it falls back to ``mock=kwargs.get("mock", True)`` and returns
    ``MOCK_SERVICE_CLASS`` when mock mode is active.
    """

    SERVICE_KEY: str | None = None
    MOCK_SERVICE_CLASS: type["BaseService"] | None = None
    MOCK_BACKEND_CLASS: Any = None
    INPUT_CONTRACT: type[Any] | None = None
    OUTPUT_CONTRACT: type[Any] | None = None
    LOG_ADAPTER: type[BaseServiceLogAdapter] | None = None

    def __new__(cls, *args: Any, **kwargs: Any) -> "BaseService":
        """
        Resolve tenant ``Integration`` state and instantiate the live or mock service class.

        Side effects:
        - Executes a savepoint-guarded DB query against ``Integration`` when
          ``SERVICE_KEY`` is set and ``integration`` is not explicitly provided.

        Args:
            *args (Any): Positional arguments forwarded to ``__init__``.
            **kwargs (Any): Optional ``integration``, ``mock``, ``credentials``,
                and ``log_adapter`` overrides.

        Returns:
            BaseService: Resolved live or mock service instance with ``integration``
                and ``credentials`` populated.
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
        Initialize the service with a log adapter and resolved integration metadata.

        Args:
            log_adapter (BaseServiceLogAdapter, optional): Explicit log adapter
                override. Defaults to an instance of ``cls.LOG_ADAPTER`` when set.
            integration (Any, optional): Explicit ``Integration`` model instance.
            credentials (dict[str, Any], optional): Explicit provider credentials mapping.
            **kwargs (Any): Extra keyword arguments consumed by ``__new__``.
        """
        default_adapter = self.LOG_ADAPTER() if self.LOG_ADAPTER is not None else None
        self.log_adapter = log_adapter or default_adapter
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
        Derive provider credentials from ``Integration.credentials.details``.

        Args:
            integration (Any, optional): ``Integration`` instance with optional
                linked ``CredentialsManager``.
            explicit_credentials (dict[str, Any], optional): Caller-supplied credential
                overrides merged on top of integration details.

        Returns:
            dict[str, Any]: Flattened credential keyword dictionary.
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
        Instantiate a transport or gateway backend with accepted credential keys.

        Inspects ``backend_class.__init__`` and forwards either all credentials (when
        ``**kwargs`` is accepted) or only matching parameter names.

        Args:
            backend_class (Any): Backend class to instantiate, or an already
                instantiated backend object.
            credentials (dict[str, Any], optional): Extra credential overrides.

        Returns:
            Any: Instantiated backend object ready for dispatch.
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
