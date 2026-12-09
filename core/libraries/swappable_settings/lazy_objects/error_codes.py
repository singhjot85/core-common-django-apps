"""
Declarative error-code definitions and lazy singleton registry.
"""

from __future__ import annotations

import typing

from core.libraries.swappable_settings.lazy_objects.base import BaseLazyRegistry


class ErrorDefinition:
    """
    Descriptor/definition pairing a user-facing message with an internal technical message.

    When placed on an ``ErrorCodes`` class, ``__set_name__`` automatically binds
    ``self.code`` to the attribute name (e.g. ``PWD001``).
    """

    def __init__(
        self,
        display_msg: str = "",
        tech_msg: str = "",
        code: str = "",
    ):
        """
        Initialize an error definition.

        Args:
            display_msg (str, optional): Safe message shown to API/UI callers. Defaults to "".
            tech_msg (str, optional): Detailed internal message for logs/Sentry. Defaults to "".
            code (str, optional): Explicit error code override. Defaults to "" (bound via ``__set_name__``).
        """
        self.code = code
        self.display_msg = display_msg
        self.tech_msg = tech_msg

    def __set_name__(self, owner: type, name: str) -> None:
        if not self.code:
            self.code = name

    @property
    def formatted_message(self) -> str:
        """
        Return ``"{code} - {display_msg}"`` when ``display_msg`` is set, else ``code``.
        """
        if self.code and self.display_msg:
            return f"{self.code} - {self.display_msg}"
        return self.display_msg or self.code

    def __str__(self) -> str:
        return self.formatted_message

    def __repr__(self) -> str:
        return (
            f"ErrorDefinition(code={self.code!r}, "
            f"display_msg={self.display_msg!r}, tech_msg={self.tech_msg!r})"
        )


class ErrorCodesMeta(type):
    """
    Metaclass collecting ``ErrorDefinition`` attributes on ``ErrorCodes`` subclasses.
    """

    def __new__(mcs, name: str, bases: tuple, attrs: dict):
        cls = super().__new__(mcs, name, bases, attrs)
        definitions: dict[str, ErrorDefinition] = {}
        for base in reversed(bases):
            definitions.update(getattr(base, "_definitions", {}))
        for attr_name, attr_val in attrs.items():
            if isinstance(attr_val, ErrorDefinition):
                if not attr_val.code:
                    attr_val.code = attr_name
                definitions[attr_val.code] = attr_val
        cls._definitions = definitions
        return cls


class ErrorCodes(metaclass=ErrorCodesMeta):
    """
    Base class for per-app ``error_codes.py`` error code declarations.
    """

    _definitions: dict[str, ErrorDefinition] = {}

    @classmethod
    def definitions(cls) -> dict[str, ErrorDefinition]:
        """
        Return a copy of all ``ErrorDefinition`` entries defined on this class.
        """
        return dict(cls._definitions)


class _ErrorCodeContainer:
    """
    Internal backing container for ``LazyErrorCodes``.
    """

    def all(self) -> dict[str, ErrorDefinition]:
        """
        Return all contributed ``ErrorDefinition`` objects keyed by code.
        """
        return {
            key: val
            for key, val in self.__dict__.items()
            if isinstance(val, ErrorDefinition)
        }


class LazyErrorCodes(BaseLazyRegistry):
    """
    Lazy singleton registry holding contributed ``ErrorDefinition`` entries across apps.
    """

    container_class = _ErrorCodeContainer

    def contribute(
        self,
        source: type[ErrorCodes] | dict[str, ErrorDefinition],
        **kwargs,
    ) -> None:
        """
        Contribute error definitions from an ``ErrorCodes`` subclass or dictionary.

        Args:
            source (type[ErrorCodes] | dict[str, ErrorDefinition]): Source of error definitions.

        Raises:
            ValueError:
            - ``source`` is not an ``ErrorCodes`` subclass or ``dict``.
        """
        if isinstance(source, type) and issubclass(source, ErrorCodes):
            items: typing.Iterable[tuple[str, ErrorDefinition]] = (
                source.definitions().items()
            )
        elif isinstance(source, dict):
            items = source.items()
        else:
            raise ValueError(
                "ErrorCodes source must be an ErrorCodes subclass or dict."
            )

        for code, definition in items:
            if not isinstance(definition, ErrorDefinition):
                raise ValueError(f"Entry '{code}' must be an ErrorDefinition instance.")
            if not definition.code:
                definition.code = code
            setattr(self, definition.code, definition)

    @property
    def all(self) -> dict[str, ErrorDefinition]:
        """
        Return all contributed error definitions keyed by code.
        """
        return self._wrapped.all()
