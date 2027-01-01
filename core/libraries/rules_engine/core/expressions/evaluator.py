"""
Custom recursive evaluator and ``ExpressionEngine`` facade.

Interprets ``CompiledExpression`` AST nodes without calling ``eval()``,
``exec()``, or Python attribute reflection. Enforces strict boolean semantics,
cooperative ``Budget`` checks, and JSON-only traversal.
"""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.exceptions import (
    ExpressionEvaluationError,
    PathNotFoundError,
    PathResolutionError,
)
from core.libraries.rules_engine.core.expressions.compiler import (
    CompiledExpression,
    compile_expression,
)
from core.libraries.rules_engine.core.expressions.limits import (
    DEFAULT_EXPRESSION_LIMITS,
    ExpressionLimits,
)
from core.libraries.rules_engine.core.expressions.operators import (
    evaluate_binary_op,
    evaluate_compare_op,
    evaluate_unary_op,
)
from core.libraries.rules_engine.core.registries.functions import (
    FunctionSpec,
    build_default_function_registry,
)
from core.libraries.rules_engine.core.types import (
    BUDGET_COLLECTION_ITEMS,
    BUDGET_EXPRESSION_OPERATIONS,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from core.libraries.rules_engine.core.registries.registry import Registry
    from core.libraries.rules_engine.core.types import (
        Budget,
        JSONValue,
        ReadOnlyMemory,
    )


class _Evaluator:
    """
    Stateful per-evaluation interpreter binding memory, budget, and registry.
    """

    def __init__(
        self,
        memory: ReadOnlyMemory,
        budget: Budget,
        limits: ExpressionLimits,
        function_registry: Registry[FunctionSpec],
    ) -> None:
        """
        Bind runtime dependencies for a single expression evaluation.
        """
        self._memory = memory
        self._budget = budget
        self._limits = limits
        self._functions = function_registry

    def visit(self, node: ast.expr) -> JSONValue:
        """
        Evaluate a single allowlisted AST expression node and check its result.
        """
        self._budget.consume(BUDGET_EXPRESSION_OPERATIONS, 1)
        self._budget.checkpoint()
        value = self._dispatch(node)
        self._budget.check_value(value)
        return value

    def _dispatch(self, node: ast.expr) -> JSONValue:
        """
        Route an allowlisted AST node to its explicit evaluator method.
        """
        if isinstance(node, ast.Constant):
            return node.value  # type: ignore[return-value]  # validated at compile time
        if isinstance(node, ast.Name):
            return self._memory.read((node.id,))
        handler = self._node_handlers().get(type(node))
        if handler is None:
            raise ExpressionEvaluationError(
                f"Unsupported AST node '{type(node).__name__}'."
            )
        return handler(node)

    def _node_handlers(self) -> dict[type[ast.expr], Callable[[ast.expr], JSONValue]]:
        """
        Map allowlisted composite AST node types to their evaluator methods.
        """
        return {
            ast.Attribute: self._eval_attribute,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Subscript: self._eval_subscript,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.List: self._eval_list,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Dict: self._eval_dict,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.BinOp: self._eval_binop,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.UnaryOp: self._eval_unaryop,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.BoolOp: self._eval_boolop,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Compare: self._eval_compare,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.IfExp: self._eval_ifexp,  # type: ignore[dict-item]  # narrowed by type(node) lookup
            ast.Call: self._eval_call,  # type: ignore[dict-item]  # narrowed by type(node) lookup
        }

    def _eval_unaryop(self, node: ast.UnaryOp) -> JSONValue:
        """
        Evaluate a unary operator after visiting its operand.
        """
        return evaluate_unary_op(type(node.op), self.visit(node.operand), self._limits)

    def _eval_attribute(self, node: ast.Attribute) -> JSONValue:
        """
        Resolve attribute syntax strictly as a JSON object key lookup.
        """
        target = self.visit(node.value)
        if not isinstance(target, dict):
            raise PathResolutionError(
                f"Cannot access attribute '{node.attr}' on '{type(target).__name__}'."
            )
        if node.attr not in target:
            raise PathNotFoundError(f"Key '{node.attr}' not found.")
        return target[node.attr]

    def _eval_subscript(self, node: ast.Subscript) -> JSONValue:
        """
        Resolve dynamic subscripts safely against JSON dicts and lists.
        """
        target = self.visit(node.value)
        key = self.visit(node.slice)
        if isinstance(target, dict):
            if not isinstance(key, str):
                raise PathResolutionError("Object subscript key must be a string.")
            if key not in target:
                raise PathNotFoundError(f"Key '{key}' not found.")
            return target[key]
        if isinstance(target, list):
            if isinstance(key, bool) or not isinstance(key, int):
                raise PathResolutionError("Array subscript index must be an integer.")
            if key < 0 or key >= len(target):
                raise PathNotFoundError(f"Index {key} out of range.")
            return target[key]
        raise PathResolutionError(
            f"Cannot subscript value of type '{type(target).__name__}'."
        )

    def _eval_list(self, node: ast.List) -> JSONValue:
        """
        Evaluate a list literal element by element.
        """
        if node.elts:
            self._budget.consume(BUDGET_COLLECTION_ITEMS, len(node.elts))
        return [self.visit(elt) for elt in node.elts]

    def _eval_dict(self, node: ast.Dict) -> JSONValue:
        """
        Evaluate a dict literal with validated constant string keys.
        """
        if node.keys:
            self._budget.consume(BUDGET_COLLECTION_ITEMS, len(node.keys))
        result: dict[str, JSONValue] = {}
        for key_node, val_node in zip(node.keys, node.values, strict=True):
            assert isinstance(key_node, ast.Constant)
            assert isinstance(key_node.value, str)
            result[key_node.value] = self.visit(val_node)
        return result

    def _eval_binop(self, node: ast.BinOp) -> JSONValue:
        """
        Evaluate left and right operands then apply the allowlisted operator.
        """
        left = self.visit(node.left)
        right = self.visit(node.right)
        return evaluate_binary_op(
            type(node.op), left, right, self._limits, self._budget
        )

    def _eval_boolop(self, node: ast.BoolOp) -> bool:
        """
        Evaluate short-circuit ``and`` / ``or`` requiring strict boolean operands.
        """
        is_and = isinstance(node.op, ast.And)
        for value_node in node.values:
            val = self.visit(value_node)
            if not isinstance(val, bool):
                op_name = "and" if is_and else "or"
                raise ExpressionEvaluationError(
                    f"Operator '{op_name}' requires boolean operands."
                )
            if is_and and not val:
                return False
            if not is_and and val:
                return True
        return is_and

    def _eval_compare(self, node: ast.Compare) -> bool:
        """
        Evaluate chained comparisons left-to-right, evaluating middle operands once.
        """
        left = self.visit(node.left)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = self.visit(comparator)
            if not evaluate_compare_op(type(op), left, right):
                return False
            left = right
        return True

    def _eval_ifexp(self, node: ast.IfExp) -> JSONValue:
        """
        Evaluate conditional expression requiring a strict boolean test.
        """
        condition = self.visit(node.test)
        if not isinstance(condition, bool):
            raise ExpressionEvaluationError(
                "Conditional expression test must evaluate to a boolean."
            )
        branch = node.body if condition else node.orelse
        return self.visit(branch)

    def _eval_call(self, node: ast.Call) -> JSONValue:
        """
        Evaluate positional arguments in order and invoke the registered function.
        """
        assert isinstance(node.func, ast.Name)
        spec = self._functions.resolve(node.func.id)
        args = [self.visit(arg) for arg in node.args]
        return spec.invoke(node.func.id, args)


def evaluate_expression(
    compiled: CompiledExpression,
    memory: ReadOnlyMemory,
    *,
    budget: Budget,
    limits: ExpressionLimits = DEFAULT_EXPRESSION_LIMITS,
    function_registry: Registry[FunctionSpec] | None = None,
) -> JSONValue:
    """
    Evaluate a ``CompiledExpression`` against read-only memory and a budget.

    Side effects:
    - Consumes budget counters, runs checkpoints, and checks produced values
      via ``budget``.
    - Reads isolated copies from ``memory``.

    Args:
        compiled (CompiledExpression): Validated expression from ``compile_expression()``.
        memory (ReadOnlyMemory): Read-only view of invocation working memory.
        budget (Budget): Cooperative execution budget enforcing limits.
        limits (ExpressionLimits, optional): Runtime numeric and allocation
            bounds. Defaults to ``DEFAULT_EXPRESSION_LIMITS``.
        function_registry (Registry[FunctionSpec] | None, optional): Registry
            resolving calls. Defaults to a fresh frozen default registry.

    Returns:
        JSONValue: Resulting JSON-compatible value.

    Raises:
        ExecutionLimitExceeded: Any runtime budget or allocation cap is exceeded.
        ExpressionEvaluationError: Type mismatch, divide-by-zero, or non-finite result.
        PathNotFoundError: Referenced key or index does not exist.
        PathResolutionError: Attribute or subscript traverses an invalid container.
    """
    registry = (
        build_default_function_registry(freeze=True)
        if function_registry is None
        else function_registry
    )
    evaluator = _Evaluator(
        memory=memory,
        budget=budget,
        limits=limits,
        function_registry=registry,
    )
    return evaluator.visit(compiled.tree)


class ExpressionEngine:
    """
    Facade pairing an immutable function registry and limits for compile/evaluate.
    """

    def __init__(
        self,
        *,
        function_registry: Registry[FunctionSpec] | None = None,
        limits: ExpressionLimits = DEFAULT_EXPRESSION_LIMITS,
    ) -> None:
        """
        Create an engine instance with the given (or default frozen) function registry.

        Args:
            function_registry (Registry[FunctionSpec] | None, optional): Custom
                function registry. Defaults to a fresh frozen default registry.
            limits (ExpressionLimits, optional): Compile-time and runtime bounds.
                Defaults to ``DEFAULT_EXPRESSION_LIMITS``.
        """
        self._functions = (
            build_default_function_registry(freeze=True)
            if function_registry is None
            else function_registry
        )
        self._limits = limits

    @property
    def function_registry(self) -> Registry[FunctionSpec]:
        """
        Return the function registry used by this engine.
        """
        return self._functions

    def compile(self, source: str) -> CompiledExpression:
        """
        Compile ``source`` into an immutable ``CompiledExpression``.

        Args:
            source (str): Expression source text to validate and parse.

        Returns:
            CompiledExpression: Reusable compiled AST wrapper.

        Raises:
            ExecutionLimitExceeded: Source or AST exceeds configured limits.
            InvalidExpressionError: Syntax or allowlist validation fails.
        """
        return compile_expression(
            source,
            limits=self._limits,
            function_registry=self._functions,
        )

    def evaluate(
        self,
        compiled: CompiledExpression,
        memory: ReadOnlyMemory,
        *,
        budget: Budget,
    ) -> JSONValue:
        """
        Evaluate ``compiled`` with isolated read-only memory and a budget.

        Args:
            compiled (CompiledExpression): Expression previously compiled by
                ``compile()``.
            memory (ReadOnlyMemory): Read-only view of invocation working memory.
            budget (Budget): Cooperative execution budget for this evaluation.

        Returns:
            JSONValue: Evaluated JSON-compatible result.

        Raises:
            ExecutionLimitExceeded: Budget or allocation cap is exceeded.
            ExpressionEvaluationError: Runtime type or arithmetic error.
            PathNotFoundError: Referenced path does not exist.
            PathResolutionError: Attribute or subscript type mismatch.
        """
        return evaluate_expression(
            compiled,
            memory,
            budget=budget,
            limits=self._limits,
            function_registry=self._functions,
        )
