"""
Unit tests for shared ``core.services`` base primitives.
"""

import pytest

from core.services import BaseService, BaseServiceLogAdapter


class TestBaseServicePrimitives:
    """Tests for BaseService and BaseServiceLogAdapter contracts."""

    def test_base_service_log_adapter_requires_record_implementation(self):
        """
        Instantiating BaseServiceLogAdapter directly raises TypeError.
        """
        with pytest.raises(TypeError):
            BaseServiceLogAdapter()

    def test_base_service_defaults_log_adapter_to_none(self):
        """
        Concrete BaseService subclass allows zero-arg init for SINGLETON_IMPORT usage.
        """

        class _MinimalService(BaseService):
            pass

        service = _MinimalService()
        assert service.log_adapter is None
