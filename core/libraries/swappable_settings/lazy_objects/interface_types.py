"""
Dynamic choice registries built on ``BaseLazyRegistry``.
"""

import enum

from django.db.models import TextChoices

from core.libraries.swappable_settings.lazy_objects.base import BaseLazyRegistry


class DynamicChoiceType:
    """
    Container storing dynamically contributed ``(value, label)`` choice tuples.
    """

    @property
    def choices(self) -> list[tuple]:
        """
        Return list of all ``(value, label)`` choice tuples.
        """
        return list(self.__dict__.values())

    @property
    def values(self) -> list:
        """
        Return the raw value for every registered choice.
        """
        return [value[0] for value in self.__dict__.values()]


class TupleEnum(tuple, enum.ReprEnum):
    """
    Enum whose members behave as ``(value, label)`` tuples with ``.value`` and ``.label``.
    """

    @property
    def value(self):
        """
        Return the stored choice value.
        """
        return self[0]

    @property
    def label(self):
        """
        Return the human-readable choice label.
        """
        return self[1]

    def __str__(self) -> str:
        return str(self.value)


class LazyDynamicChoices(BaseLazyRegistry):
    """
    Lazy choice registry allowing multiple apps to contribute choices at runtime.
    """

    container_class = DynamicChoiceType

    def __getattr__(self, name: str):
        value = super().__getattr__(name)
        if value and isinstance(value, (tuple, list)):
            return value[0]
        return value

    def contribute(self, choices: dict | enum.EnumType, **kwargs) -> None:
        """
        Contribute choices from a ``dict`` or ``Enum`` / ``TextChoices`` class.

        Args:
            choices (dict | enum.EnumType): Mapping or enum class of choices.

        Raises:
            ValueError:
            - ``choices`` is neither a ``dict`` nor an ``Enum`` class.
        """
        if isinstance(choices, dict):
            for key, val in choices.items():
                setattr(self, key, (key, val))
        elif isinstance(choices, enum.EnumType):
            for member_name, member in choices.__members__.items():
                if isinstance(member, TupleEnum):
                    setattr(self, member_name, member)
                elif isinstance(member.value, tuple):
                    setattr(self, member_name, member.value)
                elif isinstance(member, TextChoices):
                    setattr(self, member_name, (member.value, member.label))
                else:
                    setattr(self, member_name, (member_name, member.value))
        else:
            raise ValueError("choices must be dict or enum")

    @property
    def choices(self) -> list[tuple]:
        """
        Return all contributed ``(value, label)`` pairs.
        """
        return self._wrapped.choices

    @property
    def values(self) -> list:
        """
        Return all contributed raw choice values.
        """
        return self._wrapped.values
