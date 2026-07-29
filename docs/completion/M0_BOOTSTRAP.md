# Milestone 0 Bootstrap Completion Report

Date: 2026-07-28
Platform validated locally: Windows 11, PowerShell, CPython 3.11.9

## Outcome

Milestone 0 is complete. The repository now has a README-first product definition,
Apache-2.0 licensing, a uv-managed Python package, an inert and versioned receipt-v1
data contract, exactly four placeholder primary commands, architecture records,
smoke/integration tests, and a cross-platform CI matrix.

No Git capture, user-command execution, evidence storage, hashing, policy
evaluation, configuration loading, or real verdict behaviour was implemented.

## Exact files changed

The initial repository contained only `README.md`. It was updated; the complete
changed-file set is:

```text
.gitattributes
.github/workflows/ci.yml
.gitignore
.python-version
LICENSE
README.md
docs/PRODUCT_CONSTITUTION.md
docs/RECEIPT_FORMAT.md
docs/SECURITY_MODEL.md
docs/adr/0001-state-bound-evidence.md
docs/adr/0002-no-agent-integration-in-core.md
docs/completion/M0_BOOTSTRAP.md
examples/bug-fix/README.md
examples/stale-receipt/README.md
examples/test-greenwashing/README.md
pyproject.toml
schemas/receipt-v1.schema.json
src/receipt/__init__.py
src/receipt/checks.py
src/receipt/cli.py
src/receipt/commands.py
src/receipt/errors.py
src/receipt/git_state.py
src/receipt/hashing.py
src/receipt/models.py
src/receipt/policies.py
src/receipt/presentation.py
src/receipt/py.typed
src/receipt/storage.py
tests/fixtures/README.md
tests/integration/test_console_script.py
tests/unit/test_cli.py
tests/unit/test_imports.py
tests/unit/test_models.py
uv.lock
```

## Public behaviour implemented

- `receipt --help` exits successfully and exposes exactly `start`, `verify`, `show`,
  and `clean` as primary commands.
- `receipt --version` exits successfully and prints `receipt 0.1.0`.
- Each primary command has placeholder help that identifies Milestone 0.
- Invoking a placeholder command prints a clear not-implemented message, exits 2,
  and creates no `.receipt/` directory.
- Shell completion commands are disabled so they do not expand the primary command
  surface.

The README terminal transcripts are explicitly labelled as planned v0.1 behaviour.
The CLI does not currently print `PASS`, `FAIL`, `STALE`, or `ERROR` verdicts.

## Schema and configuration

- `ReceiptV1` is a strict, frozen Pydantic v2 envelope containing the required
  planned evidence vocabulary without operational capture logic.
- `schemas/receipt-v1.schema.json` is the generated JSON Schema Draft 2020-12
  contract. A unit test requires exact equality with the Pydantic-generated schema.
- The schema is included in both the source distribution and wheel.
- `pyproject.toml` requires Python 3.11+, declares Typer, Rich, and Pydantic v2,
  configures Hatchling, Ruff, strict mypy, pytest, and the `receipt` console script.
- `uv.lock` resolves 23 packages.
- The planned CLI > `.receipt.toml` > safe-default precedence and one-check limit
  are documented only; configuration parsing is deliberately not implemented.
- CI covers Python 3.11, 3.12, 3.13, and 3.14 on Windows, Linux, and macOS, with no
  publish or release job.

## Exact validation commands and results

`uv` was installed at
`C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe`; PowerShell had not
refreshed that user Scripts directory onto `PATH`, so validation invoked the
executable by its exact path.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' lock --check
```

Result: passed; 23 packages resolved and the lockfile was current.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' sync --locked --all-groups
```

Result: passed; the project and locked development environment synced successfully.
The earlier unlocked sync also completed successfully after the initial lock was
generated.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen ruff format --check .
```

Result: passed; 25 files already formatted, 0 failed.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen ruff check .
```

Result: passed; 0 lint findings.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen mypy src tests
```

Result: passed; 15 source files checked, 0 issues.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen pytest --basetemp .pytest-tmp
```

Result: 25 passed, 0 failed, 0 skipped, 0 xfailed in 0.52 seconds:

- integration: 2 passed;
- CLI unit: 10 passed;
- import unit: 11 passed; and
- schema/model unit: 2 passed.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen receipt --help
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen receipt --version
```

Result: both passed; help listed exactly four primary commands and version printed
`receipt 0.1.0`.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' build
```

Result: passed; produced `receipt-0.1.0.tar.gz` and
`receipt-0.1.0-py3-none-any.whl`.

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --isolated --no-project --with '.\dist\receipt-0.1.0-py3-none-any.whl' receipt --version
```

Result: passed; an isolated wheel install printed `receipt 0.1.0`. A second isolated
import smoke check imported `receipt`, `receipt.cli`, and `receipt.models` and
confirmed the packaged schema exists.

## Tests not run

- The 12-job GitHub Actions matrix was not run locally because Linux, macOS, Python
  3.14, and hosted-runner state are not available in this Windows workspace. The
  workflow is configured to run all quality gates on those environments after a
  push or pull request.
- Git repository fixtures, CRLF/LF fingerprint equivalence, detached HEAD, dirty
  state combinations, process-tree termination, Ctrl+C, timeouts, file locking,
  atomic replacement, symlink/junction containment, and final verdict tests were not
  run because the corresponding post-Milestone-0 behaviour was intentionally not
  implemented.

## Known limitations

- All four primary commands are placeholders.
- `.receipt.toml` is documented but not loaded.
- The Pydantic/schema contract is inert; no receipt document is emitted or verified.
- No Git command is invoked and no user check can run.
- No `.receipt/` data is created, shown, or cleaned.
- Cross-platform behaviour beyond the installed console-script smoke test remains a
  CI and later-milestone concern.
- Distribution-name availability on PyPI was not checked; that decision is reserved
  for the release milestone.

## Scope confirmation

Later milestones were excluded. In particular, this milestone contains no source
editing, agent integration, orchestration, LLM use, cloud component, dashboard,
database, plugin system, telemetry, command runner, Git capture, policy engine, or
semantic correctness claim.
