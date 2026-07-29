# Milestone 3 Verify and Show Completion Report

Date: 2026-07-29

Local platform: Windows NT 10.0.26200.0, PowerShell, CPython 3.11.9

Git: 2.51.0.windows.1

uv: 0.7.13

## Outcome

Milestone 3 is complete. `receipt verify` now validates the active baseline, captures
a stable base-to-working-tree change manifest, evaluates the implemented basic
policies, previews and executes the exact stored command, and publishes one
immutable, self-contained `receipt-v1` run. `receipt show` validates receipt and
evidence hashes and reports `CURRENT`, `STALE`, or `ERROR` without mutating the
receipt.

The public CLI still has exactly four primary commands. `start`, `verify`, and
`show` implement their current milestone contracts. `clean` remains a
non-destructive placeholder. Advanced anti-greenwashing policies are intentionally
excluded.

## Exact Milestone 3 files changed

The pre-existing uncommitted Milestones 0–2 worktree was preserved. Milestone 3
added or updated exactly:

```text
.gitignore
README.md
docs/COMMAND_EXECUTION.md
docs/GIT_STATE.md
docs/PRODUCT_CONSTITUTION.md
docs/RECEIPT_FORMAT.md
docs/RECEIPT_SCHEMA.md
docs/SECURITY_MODEL.md
docs/STALE_RECEIPTS.md
docs/completion/M3_VERIFY_AND_SHOW.md
examples/bug-fix/README.md
examples/stale-receipt/README.md
examples/test-greenwashing/README.md
schemas/active-v1.schema.json
schemas/receipt-v1.schema.json
src/receipt/cli.py
src/receipt/commands.py
src/receipt/errors.py
src/receipt/git_state.py
src/receipt/hashing.py
src/receipt/models.py
src/receipt/policies.py
src/receipt/presentation.py
src/receipt/storage.py
tests/fixtures/README.md
tests/fixtures/receipt-v1-hash.json
tests/integration/test_console_script.py
tests/integration/test_verify_show.py
tests/unit/test_cli.py
tests/unit/test_models.py
tests/unit/test_policies.py
tests/unit/test_receipt_hashing.py
tests/unit/test_receipt_storage.py
tests/unit/test_storage.py
```

No dependency, `pyproject.toml`, or `uv.lock` change was required.

## Public behaviour implemented

### `receipt verify`

- Requires a valid active session and verifies its canonical `active_sha256`.
- Recomputes both baseline output hashes before trusting active state.
- Confirms the active session belongs to the discovered repository-local
  `.receipt/` storage.
- Captures stable current Git state and a canonical transition from the stored
  baseline commit to the current working tree.
- Includes committed, staged, unstaged, untracked, deleted, renamed, copied, and
  mode information where Git exposes it.
- Evaluates allowed paths, forbidden paths, maximum changed files, and configured
  deletion blocking.
- Displays the exact stored argv or explicit-shell declaration, working directory,
  timeout, expectation, stored-command source, and `Sandboxed: NO`.
- Requires confirmation unless `--yes` is supplied.
- Provides no command override and always passes the stored command directly to the
  existing safe runner.
- Brackets execution with stable state captures. A persistent state change during
  the check retains diagnostic evidence but creates no final receipt.
- Copies baseline stdout/stderr into the final run and stores verification
  stdout/stderr, `diff.patch`, and `changed-files.json`.
- Produces `PASS` only when the stored after-expectation and all implemented
  policies pass.
- Produces `FAIL` for a completed expectation or policy mismatch and `ERROR` for
  timeout, cancellation, launch failure, invalid state, or missing evidence.
- Uses exit 0 for `PASS`, 1 for `FAIL`, and 2 for `ERROR`.
- Writes evidence first and immutable `.receipt/runs/<run-id>.json` last.
- Generates a new final run ID on every rerun; earlier receipts are never replaced.
- Leaves `.receipt/active.json` unchanged for reruns.

### `receipt show`

- Selects a specific `--run` or the validated receipt with the latest completion
  time.
- Recomputes the canonical receipt hash and all six evidence hashes/sizes.
- Recomputes `working-tree-v1` by default.
- Reports `CURRENT` with exit 0 or `STALE` with exit 3.
- Reports `ERROR` with exit 2 for invalid receipt, evidence, storage, or Git state.
- Never rewrites a final receipt to mark it stale.
- Supports compact default text, `--verbose`, `--json`, and `--markdown`.
- Keeps `--json` valid against `receipt-v1`; freshness is carried by the exit code.
- Supports an explicitly dangerous `--no-state-check`, which still validates
  receipt/evidence integrity and reports `NOT CHECKED`.
- Does not create `.receipt/` merely to report missing state.

`receipt clean` remains a placeholder and removes nothing.

## Schema and configuration changes

`active-v1` adds `active_sha256`, defined over canonical active JSON with that field
omitted. It binds the exact claim, command, expectations, policies, baseline state,
execution, and evidence metadata. Active command or metadata tampering fails before
verification execution.

`receipt-v1` now fully records:

- final `run_id` and originating `session_id`;
- tool/schema identity, exact claim, safe repository-root representation, and
  timestamps;
- baseline state, fingerprint, execution, and copied output evidence;
- base commit, canonical diff evidence, canonical changed-file evidence, sorted
  files, modes, statuses, hashes, and complete statistics;
- verification state, fingerprint, exact stored-command execution, and output;
- policy configuration, findings, and unknown required evidence;
- immutable `PASS`, `FAIL`, or `ERROR`; and
- canonical `receipt_sha256`, excluding only its own field.

Pydantic cross-field validators bind fingerprints to states, commands across
baseline/verification, evidence paths to the final run, change base to baseline,
manifest count/order, policy pass flags, and verdict requirements. `STALE` is
rejected as a stored verdict because it is derived live.

Both checked-in schemas were regenerated from the models. Equality tests require
the public files and Pydantic output to match. A checked-in
`receipt-v1-hash.json` fixture freezes canonical final-receipt hashing.

Configuration adds:

```toml
[integrity]
deleted_files_may_change = false
```

The corresponding CLI override is
`--deleted-files-may-change/--no-deleted-files-may-change`. Existing
`tests_may_change` and `ci_may_change` fields remain recorded but are not evaluated
until the later anti-greenwashing milestone.

## Exact validation commands and results

All uv commands used a repository-local ignored cache because the managed
environment's default user cache path was unavailable:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
```

Frozen dependency synchronisation:

```powershell
& C:\tmp\python312\Scripts\uv.exe sync --frozen
```

Result: success; **23 packages audited**.

Focused Milestone 3 tests:

```powershell
& C:\tmp\python312\Scripts\uv.exe run --frozen pytest -q --basetemp .pytest-tmp tests/unit/test_cli.py tests/unit/test_models.py tests/unit/test_policies.py tests/unit/test_receipt_hashing.py tests/unit/test_receipt_storage.py tests/integration/test_verify_show.py
```

Result: **35 passed, 0 failed, 0 skipped** in 75.70 seconds.

Full test suite:

```powershell
& C:\tmp\python312\Scripts\uv.exe run --frozen pytest -q --basetemp .pytest-tmp
```

Result: **141 passed, 0 failed, 0 skipped** in 124.29 seconds.

Lint, formatting, and strict type checking:

```powershell
& C:\tmp\python312\Scripts\uv.exe run --frozen ruff check .
& C:\tmp\python312\Scripts\uv.exe run --frozen ruff format --check .
& C:\tmp\python312\Scripts\uv.exe run --frozen mypy src tests
```

Results:

- Ruff lint: all checks passed.
- Ruff formatting: **50 files already formatted**.
- mypy: **success, no issues in 32 source files**.

CLI surface and version:

```powershell
& C:\tmp\python312\Scripts\uv.exe run --frozen receipt --help
& C:\tmp\python312\Scripts\uv.exe run --frozen receipt --version
```

Result: help listed exactly `start`, `verify`, `show`, and `clean`; version printed
`receipt 0.1.0`.

Package build:

```powershell
& C:\tmp\python312\Scripts\uv.exe build
```

Result: `dist\receipt-0.1.0.tar.gz` and
`dist\receipt-0.1.0-py3-none-any.whl` built successfully.

Archive inspection confirmed both public schemas in the wheel and the README,
receipt schema, and M3 completion report in the source distribution.

The initial sandboxed build attempt could not reach PyPI for the declared Hatchling
backend. The approved network-enabled retry succeeded. No dependency declaration or
lockfile was changed.

## Coverage of required cases

Real temporary Git repositories cover fail-to-pass, pass-to-pass, after mismatch,
exact stored command/tampering, allow/forbid/max/deletion policies, one-byte stale,
exact restoration, untracked stale, detached HEAD, committed post-baseline changes,
state mutation during verification, evidence corruption, repeated immutable runs,
latest/exact run selection, JSON/Markdown/verbose output, and dangerous state-check
opt-out.

Unit coverage includes schema equality/round trip, golden receipt hashing, hash
self-field exclusion, canonical-hash tampering, evidence tampering, policy rename
paths, final-run immutability, interrupted final JSON publication, active
atomicity, and missing-state read-only behavior.

Milestones 1–2 retain real tests for staged/unstaged/combined state, untracked
text/binary, deletion, rename, spaces, Unicode, detached HEAD, CRLF/LF,
symlink/junction safety, one-byte fingerprint divergence, command quoting, exact
exit expectations, shell opt-in, output bounds, cancellation, timeout, missing
executables, atomic active replacement, and Windows descendant termination.

## Tests not run

- The remote GitHub Actions matrix on Windows, Linux, macOS, and Python 3.11–3.14
  was not run because no push or workflow execution was requested.
- Linux/macOS process-group and filesystem publication behavior was therefore not
  exercised in this local Windows session.
- A physical interactive Ctrl+C was not performed. Cancellation is injected in
  unit tests; real timeout/descendant termination is covered locally.
- A clean-environment installation from the newly built wheel was not performed;
  package build and the installed development console-script smoke test passed.

No local test was skipped.

## Known limitations

- `receipt clean` is not implemented.
- Protected tests/CI, dependency additions, skip/xfail, removed assertions, and
  increased timeout/retry heuristics remain later work.
- `tests_may_change` and `ci_may_change` are stored but do not affect M3 verdicts.
- M3's canonical change diff compares the stored baseline commit with the verified
  tree. Dirty changes already present at `start` remain in scope because M2 did not
  preserve a complete baseline content copy.
- Scope matching is deterministic, case-sensitive `fnmatch` over normalised `/`
  paths. It is not Git pathspec syntax.
- Snapshot bracketing detects persistent repository changes, not a transient edit
  fully reverted while the check runs.
- An approved command is not sandboxed and may access the user's files, environment,
  or network.
- Full exact output and diff evidence may contain secrets.
- Attempts blocked by state mutation can leave orphan diagnostic evidence without a
  run JSON; such evidence is never treated as a valid receipt.
- Receipt-owned untracked `.receipt/` data is excluded from fingerprints. If the
  user stages or commits it despite the warning, it becomes ordinary tracked
  evidence.
- Only Windows 11, Python 3.11, and Git 2.51 were validated locally; the broader
  support matrix awaits CI.

## Later milestones excluded

Milestone 3 did not implement cleanup or advanced anti-greenwashing rules for
protected tests/CI, dependency changes, skips/xfails, assertions, timeouts, or
retries. It did not add any top-level command.

No agent integration, orchestration, LLM, generic review, source writing, test
generation, worktree management, PR/push/commit automation, telemetry, plugins,
workflow engine, cloud service, dashboard, HTTP API, database, account, upload, or
semantic-correctness claim was added.
