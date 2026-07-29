# Milestone 5 Completion: Storage Hardening and Recovery

Date: 2026-07-29  
Platform: Windows 11, Python 3.11.9, Git 2.51.0.windows.1, uv 0.7.13

## Outcome

Milestone 5 is complete. Receipt now has all four v0.1 commands: `start`,
`verify`, `show`, and confirmed `clean`. Local storage fails closed on invalid
models, canonical hashes, evidence hashes/sizes, evidence manifests, run/path
inconsistency, unsafe path types, and incomplete active state.

Start, verify, and clean share a non-blocking cross-platform mutation lock with
PID/time metadata. Staging and clean markers make interrupted work inspectable
without making it valid. Cleanup uses a rendered, reconfirmed, identity-bound plan
and never recursively follows or deletes repository paths.

No release publication, cloud service, database, dashboard, plugin, telemetry,
agent orchestration, LLM behavior, semantic review, or later milestone was added.

## Public behavior

`receipt clean` defaults to all recognised Receipt-owned data and supports:

- `--active-only`;
- `--run <run-id>`;
- `--all`; and
- `--yes`.

It reports active/final/incomplete/unknown counts, prints the exact selection,
confirms unless `--yes` is present, rescans under the operation lock, and summarises
deleted files/directories/bytes. Selectors are mutually exclusive. Empty storage
is a successful no-op and is not created.

All-data cleanup refuses unknown entries. Exact active/run cleanup leaves unrelated
and unknown data outside its target untouched. Traversal, symlinks, Windows
junctions/reparse points, changed identities, locked files, and concurrent
mutations fail safely. Empty operational directories and `.receipt/start.lock`
remain.

`show` and `verify` report corrupt or incomplete storage diagnostics. Active and
final evidence directories must have exact manifests; immutable receipts are never
repaired. An interrupted clean leaves `clean.incomplete.json`; retries recompute a
new plan rather than trusting marker paths.

## Schema and configuration

`ResourceLimits` was added to the authoritative Pydantic models. Resolved limits
are stored in `StartRequest`, copied into `ReceiptV1`, represented in both checked-
in JSON Schemas, and bound by active/receipt hashes:

```toml
[limits]
terminal_output_bytes = 8192
max_untracked_file_bytes = 16777216
max_untracked_total_bytes = 67108864
evidence_warning_bytes = 104857600
retained_run_warning = 100
```

CLI precedence is available through `--output-bytes`, `--untracked-file`,
`--untracked-sum`, `--evidence-limit`, and `--run-warning`.

Terminal limits bound only displayed previews; full local output remains evidence.
Untracked hashing limits fail closed. Evidence-size and retained-run limits warn
without automatic deletion. Values are non-negative/bounded, retained-run warning
is at least one, and total untracked capacity cannot be below the per-file value.

The receipt hash golden changed because the immutable envelope now binds the exact
limits.

## Storage and recovery implementation

- Evidence staging contains an explicit `incomplete.json` marker.
- Publication requires an exact baseline or final staging manifest.
- Active evidence requires exactly two regular files; final evidence requires
  exactly six.
- Recognised orphan evidence, staging directories, atomic temporaries, corrupt
  runs, and interrupted-clean markers are inventoried.
- The shared OS lock records operation, PID, UTC start/release time, and status.
- Stale `held` metadata is recovered only when the OS lock is actually available.
- Clean writes an atomic recovery marker before deletion.
- Referring active/final JSON is removed before associated evidence.
- Every clean target is fixed-layout, repository-relative, no-follow inspected,
  identity-bound, and rechecked immediately before single-file or empty-directory
  removal.
- Unknown names are never interpreted as Receipt-owned targets.

## Exact files changed for M5

- `README.md`
- `src/receipt/cli.py`
- `src/receipt/commands.py`
- `src/receipt/errors.py`
- `src/receipt/models.py`
- `src/receipt/storage.py`
- `schemas/active-v1.schema.json`
- `schemas/receipt-v1.schema.json`
- `tests/fixtures/receipt-v1-hash.json`
- `tests/unit/test_cli.py`
- `tests/unit/test_commands.py`
- `tests/unit/test_receipt_hashing.py`
- `tests/unit/test_storage_hardening.py`
- `tests/integration/test_clean.py`
- `tests/integration/test_start.py`
- `tests/integration/test_verify_show.py`
- `docs/CLEAN.md`
- `docs/STORAGE_AND_RECOVERY.md`
- `docs/COMMAND_EXECUTION.md`
- `docs/PRODUCT_CONSTITUTION.md`
- `docs/RECEIPT_FORMAT.md`
- `docs/RECEIPT_SCHEMA.md`
- `docs/SECURITY_MODEL.md`
- `docs/completion/M5_STORAGE_RECOVERY.md`

## Validation

Environment used for uv and pytest commands:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
$env:PYTHONIOENCODING = 'utf-8'
```

Focused M5/schema/config/hash suite:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run pytest -q tests\unit\test_models.py tests\unit\test_receipt_hashing.py tests\unit\test_storage.py tests\unit\test_receipt_storage.py tests\unit\test_storage_hardening.py tests\unit\test_commands.py tests\unit\test_cli.py tests\integration\test_clean.py tests\integration\test_start.py::test_config_precedence_is_persisted_without_running_config_command tests\integration\test_verify_show.py::test_concurrent_verify_is_rejected_before_the_stored_check_runs tests\integration\test_verify_show.py::test_retained_run_limit_warns_without_auto_deleting --basetemp .pytest-tmp\m5-focused-final-2
```

Result: **54 passed, 0 failed, 0 skipped** in 9.90 seconds.

Full suite:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run pytest -q --basetemp .pytest-tmp\m5-full-final
```

Result: **169 passed, 0 failed, 0 skipped** in 144.34 seconds.

Quality gates:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run ruff format --check .
& 'C:\tmp\python312\Scripts\uv.exe' run ruff check .
& 'C:\tmp\python312\Scripts\uv.exe' run mypy src tests
```

Results: **59 files already formatted**, **Ruff clean**, and **mypy clean across
35 source files**.

Bootstrap and CLI:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' sync --locked --all-groups
& 'C:\tmp\python312\Scripts\uv.exe' run receipt --version
& 'C:\tmp\python312\Scripts\uv.exe' run receipt --help
& 'C:\tmp\python312\Scripts\uv.exe' run receipt clean --help
```

Results: sync resolved/audited 23 packages; version reported `receipt 0.1.0`;
root help showed exactly `start`, `verify`, `show`, and `clean`; clean help showed
all four lifecycle flags.

Package build:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' build
```

Result: built `dist\receipt-0.1.0.tar.gz` and
`dist\receipt-0.1.0-py3-none-any.whl`.

The first sandboxed build attempt could not reach PyPI to resolve Hatchling. The
exact command succeeded after network access was approved; this was an environment
restriction, not a package failure.

## Tests not run

No collected local test was skipped or omitted. The GitHub Actions matrix
(Ubuntu, Windows, and macOS on Python 3.11-3.14) was not run locally. This machine
validated Windows with Python 3.11.9, including the real mandatory locked-file
case.

## Known limitations

- Full command output is intentionally retained and can consume disk; the evidence
  threshold warns but does not truncate or delete it.
- Retention is warning-only. Users must explicitly clean runs.
- A corrupt active file cannot safely identify its evidence owner; active-only
  cleanup removes the file and leaves evidence inspectable as an orphan for an
  all-data clean.
- Cleanup is recoverable rather than transactionally all-or-nothing across many
  filesystem entries. The incomplete marker and reference-first deletion prevent
  partial work from looking complete.
- Lock PID/time metadata is informational. Receipt does not force-unlock or kill a
  process; only OS lock availability permits stale-metadata recovery.
- Durability under sudden power loss depends on operating-system, filesystem, and
  hardware guarantees.
- No local tool can fully defeat a malicious process with concurrent repository
  write access. Receipt uses no-follow checks, OS locking, target identity checks,
  and non-recursive deletion, but does not claim sandboxing.
