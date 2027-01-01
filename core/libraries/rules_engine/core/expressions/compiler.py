"""
Positive-allowlist AST compiler for declarative rules engine expressions.

Parses expressions with ``ast.parse(..., mode='eval')``, validates every
subtree (including dead branches) against a strict allowlist and size/depth
limits, checks registered function existence and arity, and returns an
immutable ``CompiledExpression``.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    ExpressionEvaluationError,
    InvalidExpressionError,
    RuleValidationError,
)
from core.libraries.rules_engine.core.expressions.limits import (
    DEFAULT_EXPRESSION_LIMITS,
    ExpressionLimits,
    check_int_bits,
    check_source_size,
)
from core.libraries.rules_engine.core.expressions.operators import (
    ALLOWED_BINARY_OPS,
    ALLOWED_COMPARE_OPS,
    ALLOWED_UNARY_OPS,
)
from core.libraries.rules_engine.core.memory.paths import NAMESPACES
from core.libraries.rules_engine.core.registries.functions import (
    FunctionSpec,
    build_default_function_registry,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from core.libraries.rules_engine.core.registries.registry import Registry


@dataclass(frozen=True)
class CompiledExpression:
    """
    Immutable compiled AST representation produced by ``compile_expression()``.

    Attributes:
        source (str): Original expression source text.
        tree (ast.expr): Validated AST root node for custom interpretation.
    """

    source: str
    tree: ast.expr


class _ASTValidator:
    """
    Walks an expression AST enforcing a positive allowlist and structural bounds.
    """

    def __init__(
        self,
        limits: ExpressionLimits,
        function_registry: Registry[FunctionSpec],
    ) -> None:
        """
        Initialize validator with limits and the active function registry.
        """
        self._limits = limits
        self._functions = function_registry
        self._node_count = 0

    def validate(self, node: ast.expr, depth: int = 0) -> None:
        """
        Validate ``node`` and every descendant against the allowlist.
        """
        self._bump_and_check_depth(depth)
        if isinstance(node, ast.Constant):
            self._validate_constant(node)
            return
        if isinstance(node, ast.Name):
            self._validate_name(node)
            return
        handler = self._recursive_handlers().get(type(node))
        if handler is None:
            raise InvalidExpressionError(
                f"Unsupported expression syntax '{type(node).__name__}'.",
                code="unsupported_ast_node",
            )
        handler(node, depth)

    def _recursive_handlers(
        self,
    ) -> dict[type[ast.expr], Callable[[ast.expr, int], None]]:
        """
        Map recursive allowlisted AST node types to their validator methods.
        """
        return {
            ast.Attribute: self._validate_attribute,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Subscript: self._validate_subscript,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.List: self._validate_list,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Dict: self._validate_dict,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.BinOp: self._validate_binop,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.UnaryOp: self._validate_unaryop,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.BoolOp: self._validate_boolop,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Compare: self._validate_compare,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.IfExp: self._validate_ifexp,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Call: self._validate_call,  # type: ignore[dict-item]  # narrowed by type(node) lookup
        }

    def _bump_and_check_depth(self, depth: int) -> None:
        """
        Enforce ``max_ast_nodes`` and ``max_ast_depth``.
        """
        self._node_count += 1
        if self._node_count > self._limits.max_ast_nodes:
            raise ExecutionLimitExceeded(
                f"Expression exceeds max AST node count of {self._limits.max_ast_nodes}.",
                code="expression_ast_too_large",
            )
        if depth > self._limits.max_ast_depth:
            raise ExecutionLimitExceeded(
                f"Expression exceeds max AST depth of {self._limits.max_ast_depth}.",
                code="expression_ast_too_deep",
            )

    def _validate_constant(self, node: ast.Constant) -> None:
        """
        Allow only JSON scalar constants within configured bounds.
        """
        val = node.value
        if val is None or isinstance(val, bool):
            return
        if isinstance(val, int):
            check_int_bits(val, self._limits)
            return
        if isinstance(val, float):
            if not math.isfinite(val):
                raise InvalidExpressionError(
                    "Non-finite float literals are not allowed."
                )
            return
        if isinstance(val, str):
            if len(val) > self._limits.max_literal_string_length:
                raise ExecutionLimitExceeded(
                    "String literal exceeds configured max length.",
                    code="expression_literal_too_large",
                )
            return
        raise InvalidExpressionError(
            f"Unsupported literal type '{type(val).__name__}'."
        )

    def _validate_name(self, node: ast.Name) -> None:
        """
        Allow bare names only when they reference a known memory namespace.
        """
        if not isinstance(node.ctx, ast.Load):
            raise InvalidExpressionError("Only read access to names is allowed.")
        if node.id.startswith("__"):
            raise InvalidExpressionError("Dunder names are not allowed.")
        if node.id not in NAMESPACES:
            raise InvalidExpressionError(f"Unknown root name '{node.id}'.")

    def _validate_attribute(self, node: ast.Attribute, depth: int) -> None:
        """
        Allow attribute syntax solely as JSON object key access (no dunders).
        """
        if not isinstance(node.ctx, ast.Load):
            raise InvalidExpressionError("Only read access to attributes is allowed.")
        if node.attr.startswith("__"):
            raise InvalidExpressionError("Dunder attribute access is not allowed.")
        self.validate(node.value, depth + 1)

    def _validate_subscript(self, node: ast.Subscript, depth: int) -> None:
        """
        Allow single-item subscripting and reject slices.
        """
        if not isinstance(node.ctx, ast.Load):
            raise InvalidExpressionError("Only read access to subscripts is allowed.")
        if isinstance(node.slice, ast.Slice):
            raise InvalidExpressionError("Slicing is not supported.")
        self.validate(node.value, depth + 1)
        self.validate(node.slice, depth + 1)

    def _validate_list(self, node: ast.List, depth: int) -> None:
        """
        Allow bounded list literals with no starred unpacking.
        """
        if len(node.elts) > self._limits.max_literal_collection_size:
            raise ExecutionLimitExceeded(
                "List literal exceeds configured max size.",
                code="expression_literal_too_large",
            )
        for elt in node.elts:
            self.validate(elt, depth + 1)

    def _validate_dict(self, node: ast.Dict, depth: int) -> None:
        """
        Allow bounded dict literals with literal string keys and no spreads.
        """
        if len(node.keys) > self._limits.max_literal_collection_size:
            raise ExecutionLimitExceeded(
                "Object literal exceeds configured max size.",
                code="expression_literal_too_large",
            )
        for key, value in zip(node.keys, node.values, strict=True):
            if key is None:
                raise InvalidExpressionError("Dictionary unpacking is not allowed.")
            if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
                raise InvalidExpressionError("Object literal keys must be strings.")
            self._validate_constant(key)
            self.validate(value, depth + 1)

    def _validate_binop(self, node: ast.BinOp, depth: int) -> None:
        """
        Enforce allowlisted binary operators.
        """
        if not isinstance(node.op, ALLOWED_BINARY_OPS):
            raise InvalidExpressionError(
                f"Unsupported binary operator '{type(node.op).__name__}'."
            )
        self.validate(node.left, depth + 1)
        self.validate(node.right, depth + 1)

    def _validate_unaryop(self, node: ast.UnaryOp, depth: int) -> None:
        """
        Enforce allowlisted unary operators.
        """
        if not isinstance(node.op, ALLOWED_UNARY_OPS):
            raise InvalidExpressionError(
                f"Unsupported unary operator '{type(node.op).__name__}'."
            )
        self.validate(node.operand, depth + 1)

    def _validate_boolop(self, node: ast.BoolOp, depth: int) -> None:
        """
        Allow ``and`` and ``or`` boolean operators.
        """
        if not isinstance(node.op, (ast.And, ast.Or)):
            raise InvalidExpressionError(
                f"Unsupported boolean operator '{type(node.op).__name__}'."
            )
        for value in node.values:
            self.validate(value, depth + 1)

    def _validate_compare(self, node: ast.Compare, depth: int) -> None:
        """
        Enforce allowlisted comparison operators including chained comparisons.
        """
        for op in node.ops:
            if not isinstance(op, ALLOWED_COMPARE_OPS):
                raise InvalidExpressionError(
                    f"Unsupported comparison operator '{type(op).__name__}'."
                )
        self.validate(node.left, depth + 1)
        for comparator in node.comparators:
            self.validate(comparator, depth + 1)

    def _validate_ifexp(self, node: ast.IfExp, depth: int) -> None:
        """
        Validate ternary test, true branch, and false branch unconditionally.
        """
        self.validate(node.test, depth + 1)
        self.validate(node.body, depth + 1)
        self.validate(node.orelse, depth + 1)

    def _validate_call(self, node: ast.Call, depth: int) -> None:
        """
        Allow only direct calls to registered pure functions with positional args.
        """
        if not isinstance(node.func, ast.Name):
            raise InvalidExpressionError(
                "Only direct calls to registered function names are allowed."
            )
        if node.keywords:
            raise InvalidExpressionError("Keyword arguments are not supported.")
        func_name = node.func.id
        if func_name.startswith("__"):
            raise InvalidExpressionError("Dunder calls are not allowed.")
        try:
            spec = self._functions.resolve(func_name)
        except RuleValidationError as exc:
            raise InvalidExpressionError(f"Unknown function '{func_name}'.") from exc
        try:
            spec.check_arity(func_name, len(node.args))
        except ExpressionEvaluationError as exc:
            raise InvalidExpressionError(exc.message) from exc
        for arg in node.args:
            if isinstance(arg, ast.Starred):
                raise InvalidExpressionError("Starred arguments are not supported.")
            self.validate(arg, depth + 1)


def compile_expression(
    source: str,
    *,
    limits: ExpressionLimits = DEFAULT_EXPRESSION_LIMITS,
    function_registry: Registry[FunctionSpec] | None = None,
) -> CompiledExpression:
    """
    Parse and validate ``source`` into an immutable ``CompiledExpression``.

    Validates every subtree (including dead branches) against a positive AST
    allowlist, size/depth bounds, and registered function existence/arity.

    Args:
        source (str): Expression string to parse with ``ast.parse(..., mode='eval')``.
        limits (ExpressionLimits, optional): Compile-time safety bounds. Defaults
            to ``DEFAULT_EXPRESSION_LIMITS``.
        function_registry (Registry[FunctionSpec] | None, optional): Registry
            used to validate calls. Defaults to a fresh frozen default registry.

    Returns:
        CompiledExpression: Reusable immutable compiled expression.

    Raises:
        ExecutionLimitExceeded:
        - Source, AST node count, depth, literal length, int bit length, or
          collection size exceeds ``limits``.
        InvalidExpressionError:
        - Syntax error, disallowed AST node/operator, dunder access, slicing,
          keyword/starred args, non-string dict keys, unknown root name,
          unknown function, or invalid arity.
    """
    check_source_size(source, limits)
    try:
        parsed = ast.parse(source, mode="eval")
    except (SyntaxError, RecursionError, ValueError) as exc:
        raise InvalidExpressionError(
            "Invalid expression syntax.",
            code="invalid_expression_syntax",
        ) from exc
    registry = (
        build_default_function_registry(freeze=True)
        if function_registry is None
        else function_registry
    )
    validator = _ASTValidator(limits=limits, function_registry=registry)
    validator.validate(parsed.body, depth=0)
    return CompiledExpression(source=source, tree=parsed.body)
