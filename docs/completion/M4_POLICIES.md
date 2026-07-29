# Milestone 4 Completion: Transparent Anti-Greenwashing Policies

Date: 2026-07-29  
Platform: Windows 11, Python 3.11.9, Git 2.51.0.windows.1, uv 0.7.13

## Outcome

Milestone 4 is complete. Receipt now evaluates deterministic scope and integrity
rules over the canonical Git change manifest, exact unified-diff lines, and safely
captured untracked text. Blocking findings affect the final verdict; timeout-like
and retry-like increases are warnings by default. Every result, finding, evidence
record, explanation, and limitation is bound into immutable receipt JSON.

No LLM, semantic review, orchestration, cloud service, database, plugin, cleanup
implementation, or other later-milestone behavior was added.

## Implementation

- Added recorded, configurable repository-agnostic classifiers for tests, CI,
  dependency manifests, and lockfiles.
- Added typed `PASS`, `FAIL`, `WARNING`, and `NOT_APPLICABLE` rule results.
- Added typed changed-file, exact added/removed line, value-increase, and file-count
  evidence.
- Implemented protected test/CI/dependency checks, deletion blocking, new common
  skip/xfail detection, possible assertion-removal detection, and numeric
  timeout/retry increase detection.
- Preserved safely captured bounded untracked bytes in the internal snapshot so
  policies do not reopen or follow paths after Git inspection.
- Added fail-closed canonical unified-diff parsing, including Git C-quoted
  spaces/Unicode paths.
- Added an Integrity section to verification and show output with bounded,
  control-neutralised exact evidence.
- Kept warnings distinct from blocking failures and made timeout/retry severity
  configurable without changing detector behavior.

## Public behavior

`receipt start` accepts the M4 policy and classifier flags and resolves them with
CLI > `.receipt.toml` > safe-default precedence. `receipt verify` evaluates the
stored policy configuration and always executes the exact stored command. A met
command expectation plus warning-only findings can produce `PASS`; any blocking
finding produces `FAIL`; missing required policy evidence produces `ERROR`.

`receipt show`, Markdown output, and receipt JSON expose the recorded Integrity
results without mutating an immutable receipt. The top-level CLI remains exactly
`start`, `verify`, `show`, and placeholder `clean`.

## Schema and configuration

The authoritative Pydantic models and both checked-in generated schemas remain
versioned as `active-v1` and `receipt-v1` and now include:

- `PolicyClassification`;
- expanded `PolicyConfiguration`;
- `PolicyOutcome`, `PolicyRuleResult`, `PolicyEvidence`, and expanded
  `PolicyFinding`; and
- ordered results plus concrete findings in `PolicyEvaluation`.

The exact M4 integrity keys are:

```toml
[integrity]
tests_may_change = false
ci_may_change = false
dependencies_may_change = false
block_deleted_files = true
block_new_skips = true
block_removed_assertions = true
block_increased_timeouts = false
block_increased_retries = false
```

Optional `[classification]` arrays replace the generic defaults by category,
including with an explicitly empty array. The prior
`deleted_files_may_change` field was replaced by the prompt-defined positive
`block_deleted_files` field. The canonical receipt-hash golden changed because the
policy envelope is now richer.

## Validation

Environment used for all commands:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
$env:PYTHONIOENCODING = 'utf-8'
```

Focused M4/schema/config/hash suite:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run pytest -q tests\unit\test_policies.py tests\unit\test_commands.py tests\unit\test_models.py tests\unit\test_receipt_hashing.py tests\integration\test_policies_m4.py --basetemp .pytest-tmp\m4-focused-final
```

Result: **30 passed, 0 failed, 0 skipped** in 25.33 seconds.

Full suite:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run pytest -q --basetemp .pytest-tmp\m4-full-final
```

Result: **152 passed, 0 failed, 0 skipped** in 164.53 seconds.

Quality gates:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' run ruff format --check .
& 'C:\tmp\python312\Scripts\uv.exe' run ruff check .
& 'C:\tmp\python312\Scripts\uv.exe' run mypy src\receipt tests
```

Results: 54 files formatted, Ruff clean, and mypy clean across 33 source files.

Bootstrap, CLI, and package:

```powershell
& 'C:\tmp\python312\Scripts\uv.exe' sync --locked --all-groups
& 'C:\tmp\python312\Scripts\uv.exe' run receipt --version
& 'C:\tmp\python312\Scripts\uv.exe' run receipt --help
& 'C:\tmp\python312\Scripts\uv.exe' build
```

Results: sync resolved/audited 23 packages; version reported `receipt 0.1.0`; help
showed exactly four primary commands; build produced
`dist\receipt-0.1.0.tar.gz` and
`dist\receipt-0.1.0-py3-none-any.whl`.

The isolated build initially could not fetch Hatchling under restricted network
access. The exact build command succeeded after network access was approved; this
was an environment restriction, not a package failure.

## Tests not run

No collected local test was skipped or omitted. The GitHub Actions matrix
(Ubuntu, Windows, and macOS on Python 3.11-3.14) was not run locally; this machine
validated Windows with Python 3.11.9. The checked-in CI continues to run the full
matrix.

## Known limitations

- Classification is case-sensitive glob matching and can miss custom conventions.
- Protected dependency detection conservatively reports any classified manifest or
  lockfile change rather than inferring semantic dependency intent.
- Skip/assertion checks recognise common line-oriented syntax and have documented
  false positives and misses.
- Assertion replacement pairing reduces routine-edit noise but can miss a removed
  assertion replaced by an unrelated assertion-like line.
- Timeout/retry checks compare only direct numeric literal assignments with
  recognisable keys; they do not infer units, expressions, or runtime behavior.
- Binary/generated content is not semantically inspected. Structural findings still
  record the file, while exact complete patch evidence remains local.
- `clean` remains the required non-destructive placeholder; M4 does not remove
  `.receipt/`.

## Exact files changed for M4

- `README.md`
- `src/receipt/cli.py`
- `src/receipt/commands.py`
- `src/receipt/git_state.py`
- `src/receipt/models.py`
- `src/receipt/policies.py`
- `schemas/active-v1.schema.json`
- `schemas/receipt-v1.schema.json`
- `tests/unit/test_commands.py`
- `tests/unit/test_hashing.py`
- `tests/unit/test_policies.py`
- `tests/unit/test_receipt_hashing.py`
- `tests/integration/test_policies_m4.py`
- `tests/integration/test_verify_show.py`
- `tests/fixtures/policies/adversarial-cases.json`
- `tests/fixtures/policy-findings-v1.json`
- `tests/fixtures/receipt-v1-hash.json`
- `docs/POLICIES.md`
- `docs/ANTI_GREENWASHING.md`
- `docs/COMMAND_EXECUTION.md`
- `docs/PRODUCT_CONSTITUTION.md`
- `docs/RECEIPT_FORMAT.md`
- `docs/RECEIPT_SCHEMA.md`
- `docs/SECURITY_MODEL.md`
- `examples/test-greenwashing/README.md`
- `docs/completion/M4_POLICIES.md`
