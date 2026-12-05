---
name: Library / Utility Request
about: Propose a new generic library or utility for the core submodule
title: "[LIB] "
labels: enhancement, library
assignees: ''
---

## Summary

<!-- One or two sentences describing the library/utility. -->

## Problem / Motivation

<!-- What repetitive or missing capability does this address? -->

## Proposed Library Specification

**Library name / module path:** <!-- e.g. `core.utils.pagination` -->

**Public API:**

```python
# Sketch the functions/classes and their signatures
def helper_name(arg: type) -> type:
    ...
```

**Usage example:**

```python
from core.utils.pagination import helper_name

result = helper_name(...)
```

## Dependencies

<!-- External packages required (if any). Prefer stdlib/Django-only. -->

- [ ] No external dependencies
- [ ] Requires: <!-- list packages + versions -->

## Design Considerations

- **Idempotent / side-effect free?**
- **Thread-safe?**
- **Typing:** full type hints expected?
- **Async support:** required?
- **Performance constraints:**

## Alternatives Considered

<!-- Existing utilities, packages, or Django built-ins you evaluated. -->

## Genericity Checklist

- [ ] Domain-agnostic
- [ ] Fully typed
- [ ] Documented with docstrings + usage examples
- [ ] Covered by unit tests
- [ ] No hidden global state

## Additional Context

<!-- Anything else relevant. -->