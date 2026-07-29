# Milestone 6 Completion: UX and Portability

Date: 2026-07-29  
Platform: Windows 11, Python 3.11.9, Git 2.51.0.windows.1, uv 0.7.13

## Outcome

Milestone 6 is complete locally. Receipt keeps exactly four primary commands and
now has compact TTY-aware Rich output, quiet and verbose modes, one strict
schema-versioned machine envelope, stable actionable diagnostics, explicit
stdout/stderr separation, and expanded portability coverage.

The evidence model, receipt hash, active-session schema, deterministic policies,
storage layout, and four-command lifecycle are unchanged. No new agent, network,
cloud, database, dashboard, plugin, workflow, semantic-review, release, or product
surface was added.

Receipt remains pre-alpha and is not production-ready.

## Public behavior

- `start`, `verify`, `show`, and `clean` accept `--json` and emit exactly one
  `receipt-cli-output-v1` document on stdout.
- `start`, `verify`, and `clean` keep their mandatory pre-operation safety preview;
  quiet and JSON modes route that preview to stderr.
- `--quiet` keeps stdout to the final status. `--verbose` adds bounded command
  output or path/evidence detail. `show --markdown` remains separate.
- `NO_COLOR`, `CI`, `TERM=dumb`, and non-TTY streams receive plain, ANSI-free
  output.
- `show --json` now wraps the complete `receipt-v1` object at `data.receipt`.
- Human failures show a stable diagnostic ID, safe message, and next action.
- Unexpected exceptions are contained as `internal-error` without exposing their
  private text.
- Statuses, command payload discriminators, exit codes, diagnostics, and notices
  are validated before JSON is emitted.

## Stable diagnostics

The v1 taxonomy covers:

- not a repository;
- repository-state/dirty-policy conflict;
- missing Git or check executable;
- timeout;
- cancellation;
- baseline mismatch;
- after mismatch;
- blocking policy failure;
- stale receipt;
- corrupt state/evidence;
- mutation-lock conflict;
- unsupported state;
- invalid runtime usage;
- existing or missing active session; and
- contained internal error.

Golden tests freeze every diagnostic ID and SHA-256 hashes of representative start,
verify, show, clean, and error envelopes.

## Schema and packaging

New public schema:

```text
schemas/cli-output-v1.schema.json
```

It is generated from the strict Pydantic `CliOutputEnvelope` model, uses
`receipt-cli-output-v1`, forbids unknown fields, discriminates command payloads by
`data.kind`, and validates the fixed status vocabulary. A command and payload kind
must agree, and every non-zero envelope must include a diagnostic.

The schema is included in both the sdist and wheel. No `.receipt.toml` key, receipt
field, active-session field, dependency, or lockfile entry changed.

## Portability and security coverage

Tests exercise:

- real Windows PowerShell console-script invocation;
- explicit platform shell mode (Windows `cmd.exe`; POSIX `/bin/sh` in the existing
  cross-platform test);
- spaces and Unicode in repository/worktree paths;
- invocation from a nested directory;
- a branch with no upstream;
- a linked Git worktree used as the repository;
- detached HEAD and CRLF/LF through the existing Git-state suite;
- direct argv quoting and shell metacharacter preservation;
- timeout, cancellation, Ctrl+C, and descendant termination through the existing
  real-process runner suite;
- exact binary output retention;
- ANSI/control injection neutralisation;
- bounded previews and full evidence capture;
- corruption, lock conflict, stale state, and Windows storage safety through the
  existing lifecycle suite.

JSON tests assert that progress text and ANSI sequences never enter stdout. Required
previews remain visible on stderr.

## Performance measurement

Command:

```powershell
$env:PYTHONPATH = ((Resolve-Path src).Path + ';' + (Get-Location).Path)
$env:PYTHONIOENCODING = 'utf-8'
& .\.venv\Scripts\python.exe -m tests.performance.measure_m6 `
  --iterations 3 `
  --untracked-files 500 `
  --workspace .pytest-tmp
```

Observed on the environment above:

| Operation | Minimum | Median | Maximum |
| --- | ---: | ---: | ---: |
| Clean working-tree fingerprint | 0.430 s | 0.464 s | 0.578 s |
| Modest diff fingerprint | 0.431 s | 0.505 s | 0.509 s |
| 500 untracked files | 0.522 s | 0.582 s | 2.652 s |
| Exact 10 MiB output capture | 0.095 s | 0.096 s | 0.103 s |

The 2.652-second untracked maximum is retained as observed; it was not discarded or
smoothed. These are three-sample local measurements in a OneDrive-hosted workspace,
not benchmarks or service-level targets. Git, filesystem cache, antivirus/indexing,
sync software, storage, and hardware can materially change results. No performance
threshold is enforced and no evidence-free optimisation was made.

## Exact files changed for M6

- `README.md`
- `pyproject.toml`
- `src/receipt/cli.py`
- `src/receipt/commands.py`
- `src/receipt/errors.py`
- `src/receipt/output.py`
- `src/receipt/presentation.py`
- `schemas/cli-output-v1.schema.json`
- `tests/fixtures/cli-output-v1-golden.json`
- `tests/integration/test_cli_output_m6.py`
- `tests/integration/test_policies_m4.py`
- `tests/integration/test_start.py`
- `tests/integration/test_verify_show.py`
- `tests/performance/__init__.py`
- `tests/performance/measure_m6.py`
- `tests/unit/test_checks.py`
- `tests/unit/test_cli.py`
- `tests/unit/test_imports.py`
- `tests/unit/test_output.py`
- `tests/unit/test_performance_harness.py`
- `tests/unit/test_presentation.py`
- `docs/CLEAN.md`
- `docs/CLI_REFERENCE.md`
- `docs/COMMAND_EXECUTION.md`
- `docs/JSON_OUTPUT.md`
- `docs/PRODUCT_CONSTITUTION.md`
- `docs/STALE_RECEIPTS.md`
- `docs/TROUBLESHOOTING.md`
- `docs/completion/M6_UX_AND_PORTABILITY.md`

## Validation

Locked environment:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
& 'C:\tmp\python312\Scripts\uv.exe' sync --locked --all-groups
```

Result: resolved 23 packages and rebuilt/installed local `receipt==0.1.0`.

Focused M6 suite:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
$env:PYTHONIOENCODING = 'utf-8'
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen pytest -q `
  tests\unit\test_cli.py `
  tests\unit\test_output.py `
  tests\unit\test_performance_harness.py `
  tests\unit\test_presentation.py `
  tests\unit\test_checks.py::test_binary_output_is_preserved_exactly `
  tests\integration\test_cli_output_m6.py `
  --basetemp .pytest-tmp\m6-focused-final-2
```

Result: **33 passed, 0 failed, 0 skipped** in 33.53 seconds.

Full suite:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
$env:PYTHONIOENCODING = 'utf-8'
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen pytest -q `
  --basetemp .pytest-tmp\m6-full-final-2
```

Result: **193 passed, 0 failed, 0 skipped** in 194.34 seconds.

The first full run during implementation reported **191 passed and 1 failed**: one
M4 assertion still parsed `show --json` as raw `receipt-v1`. The assertion was
updated to the deliberately new envelope contract, the affected test passed, and
the complete final run above passed. No failing test was skipped.

Quality gates:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen ruff check .
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen ruff format --check .
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen mypy src tests
```

Results: Ruff lint passed; all 69 files were formatted; mypy reported no issues in
41 source files.

CLI/package checks:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen receipt --help
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen receipt --version
& 'C:\tmp\python312\Scripts\uv.exe' build
tar -tf dist\receipt-0.1.0-py3-none-any.whl |
  Select-String 'cli-output-v1.schema.json|receipt-v1.schema.json|active-v1.schema.json'
```

Results: help listed exactly `start`, `verify`, `show`, and `clean`; version was
`receipt 0.1.0`; both sdist and wheel built; the wheel contained all three public
schemas.

## Tests not run

The GitHub Actions matrix was not executed remotely in this local task. Therefore,
this report does not claim actual CI results for Ubuntu, macOS, Windows, or Python
3.12–3.14. The checked-in matrix targets Ubuntu/Windows/macOS across Python
3.11–3.14 and runs locked sync, Ruff, formatting, mypy, the full suite, and build.

Linux/macOS process behavior was not executed on this Windows host. Its `/bin/sh`
and POSIX process-group tests remain platform-conditional for those CI runners.
No manual interactive Ctrl+C keystroke test was performed; the suite covers
KeyboardInterrupt, cancellation events, timeouts, and descendant termination with
real processes.

## Known limitations

- Receipt remains pre-alpha and makes no production-readiness claim.
- Typer parse failures that happen before a command handler starts retain Typer's
  usage output; they cannot emit a Receipt JSON envelope.
- On Windows, `--shell-check` deliberately uses trusted `cmd.exe`, not the invoking
  PowerShell. PowerShell can be declared explicitly in direct argv mode.
- JSON stdout is uncontaminated, but mandatory safety previews and interactive
  prompts intentionally remain on stderr.
- JSON contains untrusted repository data by design; machine consumers must treat
  strings as data. Human renderings are control-neutralised.
- Exact output evidence can contain secrets and is not redacted.
- The check is not sandboxed and a passing check does not prove semantic
  correctness.
- Performance results are local observations with three samples, not guarantees.

## Scope confirmation

No later milestone, release publication, package-name availability check, cloud
service, HTTP API, dashboard, database, telemetry, plugin, LLM, agent
orchestration, worktree management, semantic review, or fifth primary command was
implemented.
