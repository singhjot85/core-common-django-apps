---
name: Generic App Request
about: Propose a new generic app or feature for the core submodule
title: "[APP] "
labels: enhancement, app
assignees: ''
---

## Summary

<!-- One or two sentences describing the app/feature you want. -->

## Problem / Motivation

<!-- What problem does this solve? Why should it live in the core submodule? -->

## Proposed App Specification

**App name:** <!-- e.g. `core_notifications` -->

**Purpose:** <!-- What generic capability does it provide? -->

**Key models:**

```python
# Sketch the models (fields, relations) if applicable
class Example(models.Model):
    ...
```

**Key services / public API:**

```python
# Function/class signatures you'd expect
def do_something(...) -> ...:
    ...
```

**Settings / configuration hooks:**

```python
# e.g. CORE_NOTIFICATIONS_BACKEND = "..."
```

**Migrations / data concerns:**

<!-- Any default data, backwards-compat notes, or migration strategy. -->

## Alternatives Considered

<!-- Existing packages or patterns you evaluated. Why are they insufficient? -->

## Genericity Checklist

- [ ] Not tied to a specific business domain
- [ ] Configurable via Django settings
- [ ] Provides sensible defaults
- [ ] Includes tests and docs expectations
- [ ] Follows submodule conventions (naming, layout, service layer)

## Additional Context

<!-- Mockups, references, links to similar implementations, etc. -->