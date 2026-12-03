"""
Shared base classes for core services and decoupled log adapters.
"""

import abc
from typing import Any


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
    Lightweight base class for standalone services with optional log adapter injection.

    Services resolved via ``SettingsType.SINGLETON_IMPORT`` must keep instance state
    immutable across requests (passing tenant, backend, and adapter variations per call
    or via stateless configuration).
    """

    def __init__(self, log_adapter: BaseServiceLogAdapter | None = None) -> None:
        """
        Initialize the service with an optional default log adapter.

        Args:
            log_adapter (BaseServiceLogAdapter, optional): Default adapter used when a
                call does not supply an explicit override. Defaults to None.
        """
        self.log_adapter = log_adapter
