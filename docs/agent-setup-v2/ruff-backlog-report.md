# Ruff Gate & Tooling Backlog Report

**Tooling:** `ruff 0.9.10` (matches `.pre-commit-config.yaml` `ruff-pre-commit v0.9.10`).
**Scope scanned:** `core/` and `sample_project/` (**465** Python files excluding `migrations/` and `db_migrations/`).

---

## 1. Summary Comparison: Approach A vs Approach B

| Metric | Current `pyproject.toml` | Approach A: Separate `ruff.gate.toml` (changed files only) | Approach B: Gate rules in `pyproject.toml` (repo-wide pre-commit) |
| --- | --- | --- | --- |
| Violations on existing codebase | **0** | **0** until a legacy file is touched (or `# noqa: <rule>  # legacy` is added) | **1,389** immediate violations across **252 / 465 files (54.2%)** |
| Production files affected | 0 | Only files edited in a task | **205** files (**1,104** violations) |
| Test files affected | 0 | Only test files edited in a task | **47** files (**285** violations, all `D100–D103`) |
| Blocks `pre-commit run --all-files`? | No | **No** (pre-commit stays unchanged) | **Yes** — blocks every commit until all 1,389 findings are fixed or suppressed |

**Recommendation:** Use **Approach A** (`ruff.gate.toml` via `scripts/quality_gate.sh` on changed files only). The legacy backlog (1,389 findings across 54.2% of Python files) is too large to enable repo-wide in `pyproject.toml` without a dedicated cleanup effort.

---

## 2. Exact Violation Breakdown (`ruff 0.9.10`)

Config evaluated: `extend = "pyproject.toml"` plus `C901` (`max-complexity = 8`), `PLR0911` (`max-returns = 4`), `PLR0912` (`max-branches = 8`), `PLR0913` (`max-args = 6`), `PLR0915` (`max-statements = 20`), `D100–D103`, `ANN`, `TC` (`quote-annotations = true`), with `**/tests/**` ignoring `["ANN", "PLR0913", "PLR0915", "C901"]` and migrations ignored.

### Production Code (`core/` + `sample_project/`, excluding `tests/` and `migrations/`)

| Category | Rule | Count | Notes |
| --- | --- | ---: | --- |
| **Type annotations (`ANN`)** | `ANN401` (`any-type`) | 244 | Bare `Any` usage |
| | `ANN201` (missing public return) | 197 | |
| | `ANN001` (missing arg type) | 149 | |
| | `ANN003` (missing `**kwargs` type) | 103 | |
| | `ANN002` (missing `*args` type) | 70 | |
| | `ANN204` (missing special method return) | 55 | e.g. `__str__`, `__init__` |
| | `ANN202` (missing private return) | 29 | |
| | `ANN206` (missing `@classmethod` return) | 2 | |
| *Subtotal (`ANN`)* | | **849** | |
| **Docstrings (`D`)** | `D100` (module docstring) | 71 | Added per decision 5 |
| | `D102` (public method) | 38 | |
| | `D101` (public class) | 13 | |
| | `D103` (public function) | 8 | |
| *Subtotal (`D100–D103`)* | | **130** | |
| **Code shape (`C901`, `PLR*`)** | `PLR0915` (`max-statements = 20`) | 29 | |
| | `C901` (`max-complexity = 8`) | 22 | |
| | `PLR0912` (`max-branches = 8`) | 16 | |
| | `PLR0911` (`max-returns = 4`) | 11 | |
| | `PLR0913` (`max-args = 6`) | 8 | |
| *Subtotal (Shape)* | | **86** | |
| **Type-checking imports (`TC`)** | `TC001` (first-party) | 23 | Triggered by `quote-annotations = true` |
| | `TC002` (third-party) | 21 | |
| | `TC003` (stdlib) | 9 | |
| *Subtotal (`TC`)* | | **53** | |
| **Production Total** | | **1,104** | Across **205** files |

### Tests (`**/tests/**`)

`ruff.gate.toml` ignores `ANN`, `PLR0913`, `PLR0915`, and `C901` on tests, leaving `D100–D103` active:

| Rule | Count |
| --- | ---: |
| `D102` (undocumented public method) | 220 |
| `D101` (undocumented public class) | 38 |
| `D100` (undocumented public module) | 21 |
| `D103` (undocumented public function) | 6 |
| **Tests Total** | **285** (across **47** files) |

---

## 3. Tooling Observations & Config Gotchas

1. **`pyproject.toml` missing `ruff`:** `ruff` is currently only cached by `pre-commit` (`0.9.10`), not in `pyproject.toml` `[project.optional-dependencies].dev`. Adding `ruff = "==0.9.10"` makes `poetry run ruff` in `scripts/quality_gate.sh` work out of the box and matches `.pre-commit-config.yaml`.
2. **`[lint.per-file-ignores]` table replacement:** When `ruff.gate.toml` sets `[lint.per-file-ignores]`, Ruff replaces `pyproject.toml`'s `[tool.ruff.lint.per-file-ignores]` rather than merging it. `ruff.gate.toml` must repeat the base ignores (`**/settings/*.py`, `**/core/utils/dirtyfields/*.py`, `sample_project/manage.py`) so those files don't fail on `F403`/`F405`/`B007`/`B028`/`PLC0415`.
3. **`TC` + `quote-annotations = true`:** `pyproject.toml` already enables `TC`, but without `quote-annotations = true`. Turning on `quote-annotations = true` surfaces 53 additional `TC001–TC003` findings in production code. Keep `ruff --fix` off for `TC` (per `backend-code-style`, agents write `import typing` + `if typing.TYPE_CHECKING:` by hand).
4. **`D100` impact:** Adding `D100` adds **92** findings (71 production, 21 tests) to the repo-wide total, which is manageable on changed files in Approach A.
5. **`diff-cover` & `coverage.xml`:** Neither `diff-cover` nor XML coverage output is configured yet (`scripts/common.mk` `cov` target only passes `--cov-report=term-missing`). Adding `diff-cover` to dev dependencies and writing `coverage.xml` into a `.gitignored` and `.dockerignored` directory (e.g. `logs/` or `reports/`) enables the diff-coverage check.
