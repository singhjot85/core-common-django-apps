---
name: backend-code-style
description: Load before writing or changing any Python backend code, and when reviewing a diff for code shape. Keeps code reviewable and navigable - small single-purpose functions, flat control flow, full type annotations with TYPE_CHECKING imports and parametrized Django generics (models.Manager, QuerySet). Tests are covered by backend-pytest and docstrings by backend-doc-string.
---

# Backend code style

Two goals: a reviewer understands each function on one screen without scrolling, and Cmd+click lands on the real definition of every name and type. Every rule below serves one of them. The gate (`scripts/quality_gate.sh`, run on changed files) enforces the measurable parts, but do not wait for it to tell you.

## 1. Shape: reviewable

| Measure | Ceiling |
| --- | --- |
| statements in a function | 20 |
| branches / cyclomatic complexity | 8 |
| return statements | 4 |
| arguments | 6 |
| nested blocks | 3 (reviewer check) |

These are ceilings, not targets. Most functions are well under them.

1. **One function, one job, and the name states the job.** If the description needs "and", split it.
2. **Checking N things means N small named checks plus a caller.** The caller reads like a table of contents. Never N stacked `if ...: raise` blocks in one body.
3. **Uniform rules go in a table.** A dict of `name -> (predicate, message)` and one loop, not a chain of ifs. A rule that depends on another field stays its own check.
4. **Name complex conditions.** More than two clauses, or an `all(...)`/`any(...)` spanning several lines, becomes a predicate (`is_...`, `has_...`).
5. **Guard first, then the main path.** Fail fast at the top; no `else` after `return` or `raise`.
6. **Extract by intent, not by line count.** Names describe the job (`_check_uuid`), never `_helper_2`. Private helpers sit directly below their caller in the same module.
7. **Splitting a function is not new architecture.** Do not add classes, registries or base classes just to make code look "clean".
8. **Separate decisions from effects.** Pure functions decide; thin functions do I/O, DB writes and queueing.
9. A function you wrote or changed that still exceeds a ceiling needs a one-line reason in the handoff notes.

Shape of a validator after splitting. The caller is the table of contents, each helper is one rule (docstrings follow `backend-doc-string` with opening and closing `"""` on their own lines):

```python
@dataclasses.dataclass(frozen=True)
class Event:
    """
    A validated, immutable event ready to be published.
    """

    version: int
    source: str
    kind: str
    correlation_id: str
    fields: Mapping[str, object]

    def __post_init__(self) -> None:
        """
        Reject malformed events before they leave the process.
        """
        _check_version(self.version)
        _check_tokens(self.source, self.kind)
        _check_uuid(self.correlation_id, "correlation ID")
        _check_field_names(self.fields, self.source, self.kind)
        _check_field_values(self.fields)
        _check_status(self.fields, self.kind)  # depends on another field: its own check
        _check_field_rules(self.fields)
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))


def _check_uuid(value: str, name: str) -> None:
    """
    Require the canonical lowercase UUID text form.
    """
    try:
        is_canonical = str(UUID(value)) == value
    except ValueError:
        is_canonical = False
    if not is_canonical:
        raise ValueError(f"Event {name} must be a UUID")


FIELD_RULES: dict[str, tuple[Callable[[object], bool], str]] = {
    "channel": (_is_channel, "Event channel is invalid"),
    "duration_ms": (_is_duration, "Event duration is invalid"),
    "template_id": (_is_uuid_like, "Event template ID must be a UUID"),
}


def _check_field_rules(fields: Mapping[str, object]) -> None:
    """
    Apply every per-field rule to the fields that are present.
    """
    for name, (is_valid, message) in FIELD_RULES.items():
        if name in fields and not is_valid(fields[name]):
            raise ValueError(message)
```

Keep specific error messages where callers or tests depend on them: the table carries one message per rule.

## 2. Types: navigable

1. **Annotate everything:** every parameter and every return (`-> None` too), including private helpers and `save`/`clean`/`__post_init__` overrides.
2. **Project types come in under `typing.TYPE_CHECKING`** and are referenced as quoted strings. This breaks import cycles and keeps Cmd+click working. Imports needed at runtime stay real: base classes, decorators, `isinstance` targets, default values, and anything a library evaluates at runtime (pydantic models, `typing.get_type_hints`).
3. **Models:** resolve at runtime through the getter, annotate with the abstract class (AGENTS.md rule 1):
   `Customer: type["AbstractCustomer"] = get_customer_model()`
4. **Parametrize the Django generics** so the IDE and type checker see the model. `models.Manager["AbstractCustomer"]` and `models.QuerySet["AbstractCustomer"]` can be subscripted at runtime (Django 3.1+). For DRF classes, put the subscript only inside quoted annotations unless you have confirmed runtime subscripting for the installed version.
5. **Say what the thing is:** no bare `dict`, `list`, `tuple` or `Any` when the shape is known. Use `dict[str, int]`; `TypedDict` for fixed-shape dicts; `Mapping`/`Sequence` for read-only parameters; `Protocol` for adapter interfaces; `Literal` or `TextChoices` for closed value sets; `ClassVar` for class-level attributes; `typing.Self` for fluent returns.
6. **Python 3.12 syntax:** `X | None`, built-in generics (`list[str]`), never `typing.List` or `Optional`.
7. **Silencing the checker needs a reason:** `# type: ignore[code]  # why`. A `cast` that only quiets an error means the types are wrong; fix the types.
8. **Locals:** annotate when inference loses the type (getter results, `json.loads`, empty containers). Otherwise leave them alone.

```python
import typing

from django.db import models

if typing.TYPE_CHECKING:
    from core.apps.crm.models_abstract import AbstractCustomer


class CustomerManager(models.Manager["AbstractCustomer"]):
    """
    Queries for customers.
    """

    def for_email(self, email: str) -> "models.QuerySet[AbstractCustomer]":
        """
        Customers registered with this email address.
        """
        return self.filter(email=email)
```

## 3. Closing check (last thing before you say "done")

Re-read this section against the diff; do not answer from memory.
1. List every function you added or changed that exceeds a ceiling in section 1. Split it, or write the reason in the handoff notes.
2. Every new or changed function: all parameters and the return annotated; project types under `TYPE_CHECKING`; no bare `dict`, `list` or `Any` where the shape is known.
3. Every new or changed module, public class, public method, and public function has docstrings matching `backend-doc-string` (`"""` on their own lines).
4. Run `scripts/quality_gate.sh`. Fix findings in code you wrote. A finding in a legacy function you did not write: add `# noqa: <rule>  # legacy`, list it in the handoff notes, and do not refactor it.
5. If AGENTS.md names a type checker, run it on the changed files and report the result.

## 4. Reviewer checklist (read-only role)

- Read every new function longer than 12 lines top to bottom. One job? Does the name match what it does?
- Stacked `if ... raise` blocks, or conditions with more than two clauses, that should be named checks or a table.
- A new class, registry or base class introduced only to tidy code (reject).
- Annotations complete; project types under `TYPE_CHECKING`; no `Any` or bare containers where the shape is known.
- Every `noqa` and `type: ignore` has a code and a reason, and refers to legacy code the author did not write.
