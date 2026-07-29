# Milestone 2 Start Completion Report

Date: 2026-07-29

Platform validated locally: Windows 11, PowerShell, CPython 3.11.9

Git validated locally: 2.51.0.windows.1

uv validated locally: 0.11.33

## Outcome

Milestone 2 is complete. `receipt start` now resolves one explicit check, captures
the complete baseline Git state, shows the exact invocation, obtains approval, runs
the check with bounded time and process-tree ownership, stores full hashed
stdout/stderr, checks that the repository remained unchanged, and atomically
publishes a versioned active session only when the declared baseline expectation is
met.

The public CLI still has exactly four primary commands. `verify`, `show`, and
`clean` remain explicit fail-closed placeholders. No verification, policy verdict,
final receipt, staleness result, or cleanup behaviour was added.

## Exact Milestone 2 files changed

The existing Milestone 0 and Milestone 1 worktree was preserved. Milestone 2 added
or updated exactly these files:

```text
README.md
docs/COMMAND_EXECUTION.md
docs/GIT_STATE.md
docs/PRODUCT_CONSTITUTION.md
docs/RECEIPT_FORMAT.md
docs/SECURITY_MODEL.md
docs/completion/M2_START.md
examples/bug-fix/README.md
examples/stale-receipt/README.md
examples/test-greenwashing/README.md
pyproject.toml
schemas/active-v1.schema.json
schemas/receipt-v1.schema.json
src/receipt/checks.py
src/receipt/cli.py
src/receipt/commands.py
src/receipt/errors.py
src/receipt/git_state.py
src/receipt/models.py
src/receipt/presentation.py
src/receipt/storage.py
tests/integration/test_git_state.py
tests/integration/test_start.py
tests/unit/test_checks.py
tests/unit/test_cli.py
tests/unit/test_commands.py
tests/unit/test_models.py
tests/unit/test_presentation.py
tests/unit/test_storage.py
```

No dependency version or `uv.lock` change was required.

## Public behaviour implemented

`receipt start` implements:

- nested-path Git repository discovery and a complete `working-tree-v1` baseline;
- required claim and check declaration with CLI > `.receipt.toml` > defaults
  precedence;
- one active check only, with no project-file command inference;
- default direct argv mode using `shell=False` and exact repeated `--check-arg`
  boundaries;
- CLI-only explicit shell mode through `--shell-check`;
- `pass`, `fail`, and exact `exit:<n>` expectations;
- a 120-second default timeout, configurable from flags or TOML;
- an exact pre-execution preview, including `Sandboxed: NO`;
- confirmation unless `--yes` is supplied;
- repository-root working directory and closed stdin;
- concurrent full stdout/stderr capture with an 8 KiB per-stream terminal bound;
- control/ANSI-neutral terminal rendering without altering exact evidence;
- typed completed, timed-out, cancelled, and launch-error outcomes;
- complete process-tree termination on timeout/cancellation;
- repository snapshots before preview, immediately before execution, and after
  execution, with fail-closed disagreement;
- SHA-256/size verification of committed output evidence;
- atomic `.receipt/evidence/<run-id>/` and `.receipt/active.json` publication;
- non-blocking cross-platform `start` locking;
- default refusal when active state exists;
- `--replace` with confirmation and old-active preservation until new success;
- a warning when `.receipt/active.json` is not ignored, without editing
  `.gitignore`; and
- exit 0 for captured baseline, exit 1 for a completed expectation mismatch, and
  exit 2 for cancellation, timeout, launch/configuration/evidence errors, or
  invalid usage.

Attempts that launch but do not qualify for active-state publication retain their
complete baseline output files for diagnosis. They do not write a new
`.receipt/active.json`.

On Windows, the command starts suspended, is assigned to a kill-on-close Job Object,
and is then resumed. Normal completion closes the Job to remove lingering
descendants. Tree-aware `taskkill.exe` is the fallback when Job assignment is
unavailable. POSIX uses a new session/process group.

Receipt's own untracked `.receipt/` files are excluded from snapshots so local
evidence cannot change its own fingerprint. Tracked `.receipt/` changes are not
excluded.

## Models, schema, and configuration

The new or completed typed models are:

- `CommandSpec`;
- `CommandExpectation`;
- `CommandExecution`;
- `OutputEvidence`;
- `StartRequest`; and
- `ActiveSession`.

`active-v1` is the authoritative active-baseline contract. Its generated schema is
checked in at `schemas/active-v1.schema.json` and included in wheels beside
`receipt-v1.schema.json`. The future `receipt-v1` schema was regenerated because
its baseline/verification execution records now use the same typed command model.
Schema equality tests prevent model/schema drift.

`active-v1` stores repository root and working directory as `.`, exact command
arguments or shell text, shell mode and trusted shell executable, expectations,
timeout, policy inputs, base Git state, fingerprint, command timestamps/outcome,
exit code, and output evidence hashes/paths. Validators require all cross-field
facts and run-scoped evidence paths to agree.

The implemented `.receipt.toml` shape is:

```toml
claim = "Fix expired token refresh"

[[checks]]
name = "expired-token regression"
command = ["pytest", "tests/test_auth.py::test_expired_token"]
before = "fail"
after = "pass"
timeout_seconds = 120

[scope]
allowed = ["src/**", "tests/**"]
forbidden = [".github/**"]
max_files = 5

[integrity]
tests_may_change = false
ci_may_change = false
```

The parser rejects unknown keys, non-UTF-8 or oversized input, symlinks/reparse
points, invalid types, and multiple checks. Configured commands are direct argv
only; explicit shell mode requires the visible CLI flag.

## Exact validation commands and results

Because the user-level `uv.exe` script shim was not present on `PATH`, the installed
uv module was invoked through its owning Python interpreter. This is functionally
the same uv 0.11.33 CLI.

Frozen dependency synchronisation:

```powershell
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv sync --frozen
```

Result: success, 23 packages checked.

Focused Milestone 2 tests:

```powershell
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv run --frozen pytest -q --basetemp .pytest-tmp tests/unit/test_checks.py tests/unit/test_commands.py tests/unit/test_storage.py tests/unit/test_presentation.py tests/unit/test_models.py tests/integration/test_start.py
```

Result: **51 passed, 0 failed, 0 skipped** in 29.96 seconds.

Full test suite:

```powershell
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv run --frozen pytest -q --basetemp .pytest-tmp
```

Result: **120 passed, 0 failed, 0 skipped** in 50.33 seconds.

Lint, formatting, and strict type checking:

```powershell
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv run --frozen ruff check .
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv run --frozen ruff format --check .
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv run --frozen mypy src tests
```

Results:

- Ruff lint: all checks passed.
- Ruff format: 43 files already formatted.
- mypy: success with no issues in 28 source files.

CLI surface and version:

```powershell
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv run --frozen receipt --help
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv run --frozen receipt --version
```

Result: help listed exactly `start`, `verify`, `show`, and `clean`; version printed
`receipt 0.1.0`.

Package build:

```powershell
& 'C:\Users\Simon\AppData\Local\Programs\Python\Python311\python.exe' -m uv build
```

Result: `dist\receipt-0.1.0.tar.gz` and
`dist\receipt-0.1.0-py3-none-any.whl` built successfully.

Archive inspection confirmed that both versioned schemas are present in the wheel
and that the README, command-execution documentation, active schema, and this
completion report are present in the source distribution.

## Resolved validation findings

No failing test remains and no test was skipped.

- The managed sandbox denied pytest's default user-temp directory. Authoritative
  runs use the repository-local, ignored `--basetemp .pytest-tmp`.
- A direct-virtualenv full run reached 118 passes but could not discover
  `receipt.exe` because that invocation did not prepend `.venv\Scripts` to `PATH`.
  The required `uv run` environment fixed the harness issue, and the final
  120-test suite passed.
- Initial Windows suspended-process hardening attempted to use a thread handle that
  `subprocess.Popen` closes internally. Seven focused runner tests exposed it.
  The implementation now uses documented Toolhelp thread enumeration to resume the
  suspended process; all 18 runner tests and the complete suite pass.

## Tests not run

- The GitHub Actions matrix for Windows, Linux, macOS, and Python 3.11-3.14 was not
  run remotely because no push or remote workflow execution was requested.
- Linux/macOS process-group behaviour and Python 3.12-3.14 were therefore not
  exercised in this local Windows session.
- A physical interactive Ctrl+C against a descendant tree was not performed.
  Keyboard interruption and cancellation are injected in unit tests, and a real
  timed-out descendant tree is killed in the Windows test.
- The Windows `taskkill.exe` fallback was not forced because Job Object assignment
  succeeded locally.

## Known limitations

- `verify`, `show`, and `clean` are placeholders that exit 2. There is no final
  receipt, policy verdict, staleness result, or cleanup command yet.
- Scope and integrity rules are validated and stored but not evaluated.
- Explicit shell syntax is intentionally platform-specific and receives no
  sandboxing or semantic analysis.
- The approved command inherits the user's permissions and environment. It may
  modify files, contact the network, or print secrets. Persistent repository
  changes prevent active publication, but a transient edit fully reverted during
  execution cannot be detected by snapshot bracketing.
- Full local output evidence is exact and therefore may contain secrets even though
  terminal summaries are bounded and control-neutralised.
- Failed attempts retain output evidence but do not yet have a separate
  attempt-metadata JSON record.
- Dirty nested submodules and oversized/unsafe untracked entries retain Milestone
  1's fail-closed behaviour.
- Only Windows 11, Python 3.11, and Git 2.51 were validated locally; the broader
  supported matrix awaits CI.

## Later milestones excluded

Milestone 2 did not implement verification execution, policy evaluation,
changed-file evidence publication, diff evidence publication, final run JSON,
receipt hashing, `PASS`/`FAIL` receipt verdicts, staleness reporting, or cleanup.
It also did not implement test-generation/review heuristics beyond storing declared
policy inputs.

No agents, orchestration, LLMs, plugins, cloud services, dashboards, databases,
telemetry, source-writing behaviour, pull-request automation, or semantic
correctness claims were added.
