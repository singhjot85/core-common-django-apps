"""
Shared service base and log model registry.
"""

import typing
import inspect
import logging

from django.apps import apps as django_apps
from django.conf import settings

if typing.TYPE_CHECKING:
    from core.apps.integrations.models_abstract import AbstractIntegration

LOGGER = logging.getLogger(__name__)


class BaseService:
    """
    Provide explicit provider resolution, mock routing, and backend construction.

    Subclasses define input/output contracts and may declare a mock service.
    A provider is resolved only when the caller supplies ``integration``.
    """

    if typing.TYPE_CHECKING:
        _integration: typing.Optional["AbstractIntegration"]
        MOCK_SERVICE_CLASS: type["BaseService"]

    INPUT_CONTRACT: type[typing.Any] | None = None
    OUTPUT_CONTRACT: type[typing.Any] | None = None

    @classmethod
    def _get_integration_instance(cls, interface_type) -> "AbstractIntegration":
        """
        Get an integration instance from given arguments.
        """
        integration = None
        if isinstance(interface_type, str):
            Integration: type["AbstractIntegration"] = django_apps.get_model(
                settings.INTEGRATIONS_INTEGRATION_MODEL, require_ready=False
            )
            integration = Integration.objects.get(
                integration_key=interface_type, is_active=True
            )

        return integration

    @classmethod
    def _resolve_service_class(
        cls, integration: "AbstractIntegration"
    ) -> type["BaseService"]:
        """
        Resolve the service class to be returned. If intergation.mock is True
        Return the configured mock service class.

        Args:
            intergation (AbstractIntegration): Integration instance for this service.

        Returns:
            type[BaseService]: A mock or live service class based on integration type.
        """
        TargetClass = cls
        if (
            integration.mock
            and cls.MOCK_SERVICE_CLASS is not None
            and cls is not cls.MOCK_SERVICE_CLASS
        ):
            TargetClass = cls.MOCK_SERVICE_CLASS

        LOGGER.debug(
            "Resolved service %s -> %s (integration=%s, mock=%s)",
            cls.__name__,
            TargetClass.__name__,
            getattr(integration, "pk", None),
            integration.mock,
        )

        return TargetClass

    def __new__(cls, *args: typing.Any, **kwargs: typing.Any) -> "BaseService":
        """
        Resolve tenant ``Integration`` state and instantiate the live or mock service class.

        Side effects:
        - Resolves a string ``integration`` key to an active tenant provider.

        Args:
            *args (typing.Any): Positional arguments forwarded to ``__init__``.
            **kwargs (typing.Any): Optional provider key or model ``integration``,
                ``mock``, and ``credentials`` overrides.

        Returns:
            BaseService: Live or mock service with the supplied integration
                saved on ``_integration`` and credentials populated.
        """
        integration = cls._get_integration_instance(kwargs.get("integration"))

        # If no integration found, service behaves normally
        if not integration:
            instance = super().__new__(cls)
            instance._integration = integration
            return instance

        TargetClass = cls._resolve_service_class(integration)

        instance = super().__new__(TargetClass)
        instance._integration = integration
        # NOTE: Do not cache credentials on service, class always get them from CredentialManager
        # when they are needed, object cached credentials are not safe
        # instance.credentials = instance._extract_credentials(
        #     integration=integration,
        #     explicit_credentials=kwargs.get("credentials"),
        # )
        if not isinstance(instance, cls):
            instance.__init__(*args, **kwargs)

        return instance

    def __init__(
        self,
        *args,
        **kwargs,
    ) -> None:
        """
        Accept constructor options after ``__new__`` has initialized service state.

        Args:
            integration (typing.Any, optional): Explicit provider key or ``Integration`` instance.
            **kwargs (typing.Any): Extra keyword arguments consumed by ``__new__``.
        """

    def build_backend(
        self,
        backend_class: typing.Any,
        credentials: dict[str, typing.Any] | None = None,
    ) -> typing.Any:
        """
        Instantiate a transport or gateway backend with accepted credential keys.

        Inspects ``backend_class.__init__`` and forwards either all credentials (when
        ``**kwargs`` is accepted) or only matching parameter names.

        Args:
            backend_class (typing.Any): Backend class to instantiate, or an already
                instantiated backend object.
            credentials (dict[str, typing.Any], optional): Extra credential overrides.

        Returns:
            typing.Any: Instantiated backend object ready for dispatch.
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
