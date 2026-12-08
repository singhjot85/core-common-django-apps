"""
Base wrapper for lazy singleton registries built on Django's ``LazyObject``.
"""

import typing

from django.utils.functional import LazyObject


class BaseLazyRegistry(LazyObject):
    """
    Base ``LazyObject`` wrapper exposing a uniform ``contribute`` contract.
    """

    container_class: type = dict

    def _setup(self) -> None:
        self._wrapped = self.container_class()

    def contribute(self, source: typing.Any, **kwargs) -> None:
        """
        Register items from ``source`` into the underlying lazy container.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} must implement contribute()"
        )
