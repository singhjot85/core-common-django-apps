"""
Shared pytest fixtures for ``core.libraries.swappable_settings`` tests.
"""

import pytest
from django.utils.functional import empty

from core.libraries.swappable_settings.lazy_objects import (
    InterfaceTypeChoices,
    LazyDynamicChoices,
    LazyErrorCodes,
    error_codes,
)


def _snapshot_keys(lazy_obj) -> set[str]:
    if lazy_obj._wrapped is empty:
        lazy_obj._setup()
    return set(lazy_obj._wrapped.__dict__.keys())


@pytest.fixture
def lazy_choices():
    """
    Provide an isolated ``LazyDynamicChoices`` instance and clear contributed values after test.
    """
    registry = LazyDynamicChoices()
    registry._setup()
    yield registry
    registry._wrapped.__dict__.clear()


@pytest.fixture
def clean_interface_type_choices():
    """
    Snapshot ``InterfaceTypeChoices`` before test and remove newly contributed keys after test.
    """
    before = _snapshot_keys(InterfaceTypeChoices)
    yield InterfaceTypeChoices
    for key in list(InterfaceTypeChoices._wrapped.__dict__.keys()):
        if key not in before:
            delattr(InterfaceTypeChoices._wrapped, key)


@pytest.fixture
def lazy_error_codes():
    """
    Provide an isolated ``LazyErrorCodes`` instance and clear contributed codes after test.
    """
    registry = LazyErrorCodes()
    registry._setup()
    yield registry
    registry._wrapped.__dict__.clear()


@pytest.fixture
def clean_global_error_codes():
    """
    Snapshot ``error_codes`` before test and remove newly contributed codes after test.
    """
    before = _snapshot_keys(error_codes)
    yield error_codes
    for key in list(error_codes._wrapped.__dict__.keys()):
        if key not in before:
            delattr(error_codes._wrapped, key)
