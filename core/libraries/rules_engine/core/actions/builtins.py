"""
Built-in rule actions and default action registry for Core Engine 2.

Ships all 8 actions: ``set``, ``append``, ``append_unique``, ``extend``,
``increment``, ``merge``, ``remove``, and ``raise``. Collection mutations
write at container scope and list ``remove`` records at containing-list scope.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.actions.base import (
    BaseAction,
    CompiledAction,
    compile_value_or_expression,
    get_active_json_limits,
    resolve_action_value,
    validate_allowed_keys,
    validate_mutable_target,
    validate_value_or_expression,
)
from core.libraries.rules_engine.core.context import resolve_delete_scope
from core.libraries.rules_engine.core.exceptions import (
    ActionExecutionError,
    ExecutionLimitExceeded,
    RuleValidationError,
)
from core.libraries.rules_engine.core.memory.paths import parse_path
from core.libraries.rules_engine.core.registries.registry import (
    ComponentMetadata,
    Registry,
)
from core.libraries.rules_engine.core.schemas.json_validation import (
    is_finite_number,
    join_json_pointer,
    validate_json_value,
)
from core.libraries.rules_engine.core.types import (
    BUDGET_COLLECTION_ITEMS,
    ValidationIssue,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.context import ActionContext
    from core.libraries.rules_engine.core.expressions.evaluator import ExpressionEngine
    from core.libraries.rules_engine.core.schemas.json_validation import JSONLimits
    from core.libraries.rules_engine.core.types import JSONValue, Path

_TARGET_OPERAND_KEYS: frozenset[str] = frozenset(
    {"action", "target", "value", "expression"}
)
_REMOVE_KEYS: frozenset[str] = frozenset({"action", "target"})
_RAISE_KEYS: frozenset[str] = frozenset({"action", "message", "code", "details"})
DEFAULT_RAISE_CODE = "rule_action_raised"


def _require_target(action: CompiledAction) -> Path:
    """
    Return ``action.target`` or fail if the compiled action lacks one.
    """
    if action.target is None:
        raise ActionExecutionError(
            f"Action '{action.action}' requires a target path.",
            code="missing_action_target",
        )
    return action.target


def _json_lists_equal(left: list[JSONValue], right: list[JSONValue]) -> bool:
    """
    Return True when two JSON lists have equal length and strictly equal items.
    """
    return len(left) == len(right) and all(
        _json_equal(a, b) for a, b in zip(left, right, strict=True)
    )


def _json_dicts_equal(
    left: dict[str, JSONValue],
    right: dict[str, JSONValue],
) -> bool:
    """
    Return True when two JSON objects have identical keys and strictly equal values.
    """
    return left.keys() == right.keys() and all(
        _json_equal(left[key], right[key]) for key in left
    )


def _json_scalars_equal(left: JSONValue, right: JSONValue) -> bool:
    """
    Compare non-container JSON values so booleans never equal integers or floats.
    """
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return type(left) is type(right) and left == right


def _json_equal(left: JSONValue, right: JSONValue) -> bool:
    """
    Compare two JSON values strictly so booleans never equal integers or floats.
    """
    if isinstance(left, list) and isinstance(right, list):
        return _json_lists_equal(left, right)
    if isinstance(left, dict) and isinstance(right, dict):
        return _json_dicts_equal(left, right)
    return _json_scalars_equal(left, right)


class _TargetOperandAction(BaseAction):
    """
    Shared validate/compile base for actions taking ``target`` and ``value|expression``.
    """

    action_name: str

    def validate(
        self,
        raw: Mapping[str, JSONValue],
        *,
        path: str,
        expressions: ExpressionEngine,
    ) -> list[ValidationIssue]:
        """
        Validate allowed keys, mutable target, and mutually exclusive operand.

        Args:
            raw (Mapping[str, JSONValue]): Raw DSL action mapping.
            path (str): RFC 6901 JSON Pointer identifying this action.
            expressions (ExpressionEngine): Compiler for validating expressions.

        Returns:
            list[ValidationIssue]: Validation errors found, or an empty list.
        """
        issues = validate_allowed_keys(raw, _TARGET_OPERAND_KEYS, path=path)
        issues.extend(validate_mutable_target(raw, path=path))
        issues.extend(
            validate_value_or_expression(raw, path=path, expressions=expressions)
        )
        return issues

    def compile(
        self,
        raw: Mapping[str, JSONValue],
        *,
        expressions: ExpressionEngine,
    ) -> CompiledAction:
        """
        Compile ``target`` and ``value|expression`` into an immutable action.

        Args:
            raw (Mapping[str, JSONValue]): Validated DSL action mapping.
            expressions (ExpressionEngine): Compiler for expression operands.

        Returns:
            CompiledAction: Immutable compiled action descriptor.
        """
        value, expression = compile_value_or_expression(raw, expressions=expressions)
        return CompiledAction(
            action=self.action_name,
            target=parse_path(str(raw["target"])),
            value=value,
            expression=expression,
        )


class SetAction(_TargetOperandAction):
    """
    Assign a JSON value directly to a mutable target path.
    """

    action_name = "set"

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Evaluate operand and write it at ``action.target``.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``set`` action descriptor.
        """
        target = _require_target(action)
        value = resolve_action_value(context, action)
        context.write(target, value)


class AppendAction(_TargetOperandAction):
    """
    Append one item to an existing list at container conflict scope.
    """

    action_name = "append"

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Append the resolved operand to the list at ``action.target``.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``append`` action descriptor.

        Raises:
            ActionExecutionError: Target value is not a list.
        """
        target = _require_target(action)
        current = context.read(target)
        if not isinstance(current, list):
            raise ActionExecutionError(
                "Action 'append' requires target to be a list.",
                code="invalid_action_target_type",
            )
        item = resolve_action_value(context, action)
        context.budget.consume(BUDGET_COLLECTION_ITEMS, 1)
        context.write(target, [*current, item], scope_path=target)


class AppendUniqueAction(_TargetOperandAction):
    """
    Append one item to an existing list only when not already present.
    """

    action_name = "append_unique"

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Append the resolved operand if no JSON-equal item exists in target list.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``append_unique`` action descriptor.

        Raises:
            ActionExecutionError: Target value is not a list.
        """
        target = _require_target(action)
        current = context.read(target)
        if not isinstance(current, list):
            raise ActionExecutionError(
                "Action 'append_unique' requires target to be a list.",
                code="invalid_action_target_type",
            )
        item = resolve_action_value(context, action)
        if any(_json_equal(existing, item) for existing in current):
            return
        context.budget.consume(BUDGET_COLLECTION_ITEMS, 1)
        context.write(target, [*current, item], scope_path=target)


class ExtendAction(_TargetOperandAction):
    """
    Extend an existing list with items from another list at container scope.
    """

    action_name = "extend"

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Concatenate the resolved list operand onto the list at ``action.target``.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``extend`` action descriptor.

        Raises:
            ActionExecutionError: Target or operand value is not a list.
        """
        target = _require_target(action)
        current = context.read(target)
        if not isinstance(current, list):
            raise ActionExecutionError(
                "Action 'extend' requires target to be a list.",
                code="invalid_action_target_type",
            )
        items = resolve_action_value(context, action)
        if not isinstance(items, list):
            raise ActionExecutionError(
                "Action 'extend' requires operand to be a list.",
                code="invalid_action_operand_type",
            )
        if items:
            context.budget.consume(BUDGET_COLLECTION_ITEMS, len(items))
        context.write(target, [*current, *items], scope_path=target)


class IncrementAction(_TargetOperandAction):
    """
    Add a finite numeric delta to a finite numeric target (booleans rejected).
    """

    action_name = "increment"

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Increment the finite number at ``action.target`` by the resolved delta.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``increment`` action descriptor.

        Raises:
            ActionExecutionError:
            - Target or delta is a boolean, non-number, or non-finite float.
            - Sum overflows to a non-finite float.
            ExecutionLimitExceeded: Integer result exceeds ``max_int_bits``.
        """
        target = _require_target(action)
        current = context.read(target)
        if not is_finite_number(current):
            raise ActionExecutionError(
                "Action 'increment' requires target to be a finite number.",
                code="invalid_action_target_type",
            )
        delta = resolve_action_value(context, action)
        if not is_finite_number(delta):
            raise ActionExecutionError(
                "Action 'increment' requires operand to be a finite number.",
                code="invalid_action_operand_type",
            )
        total = current + delta  # type: ignore[operator]  # validated by is_finite_number
        if not is_finite_number(total):
            raise ActionExecutionError(
                "Action 'increment' produced a non-finite number.",
                code="non_finite_result",
            )
        if (
            isinstance(total, int)
            and total.bit_length() > context.budget.limits.max_int_bits
        ):
            raise ExecutionLimitExceeded(
                f"Integer exceeds max bit length of {context.budget.limits.max_int_bits}.",
                code="json_int_too_large",
            )
        context.write(target, total)


class MergeAction(_TargetOperandAction):
    """
    Shallow-merge an object operand into an existing object at container scope.
    """

    action_name = "merge"

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Merge keys from the resolved object into the object at ``action.target``.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``merge`` action descriptor.

        Raises:
            ActionExecutionError: Target or operand value is not a dict.
        """
        target = _require_target(action)
        current = context.read(target)
        if not isinstance(current, dict):
            raise ActionExecutionError(
                "Action 'merge' requires target to be an object.",
                code="invalid_action_target_type",
            )
        patch = resolve_action_value(context, action)
        if not isinstance(patch, dict):
            raise ActionExecutionError(
                "Action 'merge' requires operand to be an object.",
                code="invalid_action_operand_type",
            )
        if patch:
            context.budget.consume(BUDGET_COLLECTION_ITEMS, len(patch))
        context.write(target, {**current, **patch}, scope_path=target)


class RemoveAction(BaseAction):
    """
    Delete an existing dictionary key or list element from mutable memory.
    """

    def validate(
        self,
        raw: Mapping[str, JSONValue],
        *,
        path: str,
        expressions: ExpressionEngine,
    ) -> list[ValidationIssue]:
        """
        Validate allowed keys and a nested mutable target path.

        Args:
            raw (Mapping[str, JSONValue]): Raw DSL action mapping.
            path (str): RFC 6901 JSON Pointer identifying this action.
            expressions (ExpressionEngine): Expression compiler (unused).

        Returns:
            list[ValidationIssue]: Validation errors found, or an empty list.
        """
        issues = validate_allowed_keys(raw, _REMOVE_KEYS, path=path)
        issues.extend(validate_mutable_target(raw, path=path, require_nested=True))
        return issues

    def compile(
        self,
        raw: Mapping[str, JSONValue],
        *,
        expressions: ExpressionEngine,
    ) -> CompiledAction:
        """
        Compile ``target`` into an immutable remove action.

        Args:
            raw (Mapping[str, JSONValue]): Validated DSL action mapping.
            expressions (ExpressionEngine): Expression compiler (unused).

        Returns:
            CompiledAction: Immutable compiled ``remove`` descriptor.
        """
        return CompiledAction(action="remove", target=parse_path(str(raw["target"])))

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Delete ``action.target`` recording list deletes at containing-list scope.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``remove`` action descriptor.
        """
        target = _require_target(action)
        scope = resolve_delete_scope(context, target)
        context.delete(target, scope_path=scope)


def _validate_raise_details(
    raw: Mapping[str, JSONValue],
    *,
    path: str,
    json_limits: JSONLimits | None = None,
) -> list[ValidationIssue]:
    """
    Validate optional ``details`` JSON object for the ``raise`` action.
    """
    if "details" not in raw:
        return []
    details_path = join_json_pointer(path, "details")
    details = raw["details"]
    if not isinstance(details, dict):
        return [
            ValidationIssue(
                code="invalid_action_details",
                message="Action 'details' must be a JSON object.",
                path=details_path,
            )
        ]
    limits = get_active_json_limits() if json_limits is None else json_limits
    try:
        validate_json_value(details, limits=limits, path=details_path)
    except (RuleValidationError, ExecutionLimitExceeded) as exc:
        return [ValidationIssue(code=exc.code, message=exc.message, path=details_path)]
    return []


class RaiseAction(BaseAction):
    """
    Abort workflow execution with a typed ``ActionExecutionError``.
    """

    def validate(
        self,
        raw: Mapping[str, JSONValue],
        *,
        path: str,
        expressions: ExpressionEngine,
    ) -> list[ValidationIssue]:
        """
        Validate ``message``, optional ``code``, and optional JSON ``details``.

        Args:
            raw (Mapping[str, JSONValue]): Raw DSL action mapping.
            path (str): RFC 6901 JSON Pointer identifying this action.
            expressions (ExpressionEngine): Expression compiler (unused).

        Returns:
            list[ValidationIssue]: Validation errors found, or an empty list.
        """
        issues = validate_allowed_keys(raw, _RAISE_KEYS, path=path)
        message = raw.get("message")
        if not isinstance(message, str) or not message.strip():
            issues.append(
                ValidationIssue(
                    code="invalid_action_message",
                    message="Action 'message' must be a non-empty string.",
                    path=join_json_pointer(path, "message"),
                )
            )
        if "code" in raw and (
            not isinstance(raw["code"], str) or not str(raw["code"]).strip()
        ):
            issues.append(
                ValidationIssue(
                    code="invalid_action_code",
                    message="Action 'code' must be a non-empty string.",
                    path=join_json_pointer(path, "code"),
                )
            )
        issues.extend(_validate_raise_details(raw, path=path))
        return issues

    def compile(
        self,
        raw: Mapping[str, JSONValue],
        *,
        expressions: ExpressionEngine,
    ) -> CompiledAction:
        """
        Compile ``message``, optional ``code``, and optional ``details``.

        Args:
            raw (Mapping[str, JSONValue]): Validated DSL action mapping.
            expressions (ExpressionEngine): Expression compiler (unused).

        Returns:
            CompiledAction: Immutable compiled ``raise`` descriptor.
        """
        payload: dict[str, JSONValue] = {
            "message": str(raw["message"]),
            "code": str(raw.get("code", DEFAULT_RAISE_CODE)),
        }
        if "details" in raw:
            payload["details"] = copy.deepcopy(raw["details"])
        return CompiledAction(action="raise", payload=payload)

    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Raise ``ActionExecutionError`` carrying the compiled message and code.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled ``raise`` action descriptor.

        Raises:
            ActionExecutionError: Always raised when this action executes.
        """
        details_raw = action.payload.get("details")
        details = copy.deepcopy(details_raw) if isinstance(details_raw, dict) else None
        raise ActionExecutionError(
            str(action.payload["message"]),
            code=str(action.payload["code"]),
            details=details,
        )


def _builtin_action_entries() -> list[tuple[str, BaseAction, str, str]]:
    """
    Return tuples of ``(id, implementation, label, description)`` for built-ins.
    """
    return [
        ("set", SetAction(), "Set", "Assign a JSON value to a mutable path."),
        ("append", AppendAction(), "Append", "Append one item to a list."),
        (
            "append_unique",
            AppendUniqueAction(),
            "Append Unique",
            "Append one item to a list only if no equal item is already present.",
        ),
        ("extend", ExtendAction(), "Extend", "Extend a list with items from a list."),
        (
            "increment",
            IncrementAction(),
            "Increment",
            "Add a finite number delta to a finite numeric target.",
        ),
        (
            "merge",
            MergeAction(),
            "Merge",
            "Shallow-merge an object into a target JSON object.",
        ),
        ("remove", RemoveAction(), "Remove", "Delete a dict key or list element."),
        (
            "raise",
            RaiseAction(),
            "Raise",
            "Abort execution with a typed ActionExecutionError.",
        ),
    ]


def build_default_action_registry(*, freeze: bool = True) -> Registry[BaseAction]:
    """
    Create an action registry populated with all 8 built-in v1 actions.

    Args:
        freeze (bool, optional): Freeze the registry before returning it.
            Defaults to True.

    Returns:
        Registry[BaseAction]: Populated action registry.
    """
    registry: Registry[BaseAction] = Registry(kind="action")
    for action_id, impl, label, description in _builtin_action_entries():
        registry.register(
            action_id,
            impl,
            metadata=ComponentMetadata(
                kind="action",
                id=action_id,
                label=label,
                description=description,
                parameter_schema={"type": "object"},
                capabilities={"builtin": True},
            ),
        )
    if freeze:
        registry.freeze()
    return registry
