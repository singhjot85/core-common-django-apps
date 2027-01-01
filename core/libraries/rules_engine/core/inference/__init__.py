"""
Inference strategy contracts, built-ins, and default registry exports.
"""

from core.libraries.rules_engine.core.inference.base import (
    BaseInferenceStrategy,
    evaluate_and_execute_rule,
)
from core.libraries.rules_engine.core.inference.strategies import (
    DEFAULT_INFERENCE_STRATEGY,
    FirstMatchStrategy,
    SequentialStrategy,
    build_default_inference_registry,
)

__all__ = [
    "BaseInferenceStrategy",
    "DEFAULT_INFERENCE_STRATEGY",
    "FirstMatchStrategy",
    "SequentialStrategy",
    "build_default_inference_registry",
    "evaluate_and_execute_rule",
]
