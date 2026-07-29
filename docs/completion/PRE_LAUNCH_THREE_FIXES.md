# Pre-launch three fixes completion report

Date: 2026-07-29

## Outcome

The three requested pre-launch fixes are implemented:

1. `receipt verify` now requires the verification working-tree fingerprint to
   differ from the fingerprint captured by `receipt start`.
2. `receipt start [RECEIPT OPTIONS] -- COMMAND [COMMAND ARGUMENTS...]` stores
   and executes the tokens after `--` as an exact, non-shell argument vector.
3. The README now leads with output from the real anti-greenwashing fixture,
   where the declared command exits successfully but Receipt rejects a removed
   assertion.

No new top-level command or unrelated product capability was added.

## Implementation summary

### Repository change requirement

- The safe default is `allow_no_change = false`.
- Verification compares the complete current working-tree fingerprint with the
  baseline fingerprint captured by `receipt start`. It does not use dirtiness
  relative to `HEAD` as a substitute.
- An identical fingerprint produces the normal `FAIL` verdict and exit code 1
  with a `no-repository-change` diagnostic.
- `receipt start --allow-no-change` permits an intentional unchanged-state
  verification. `--require-change` provides an explicit CLI override when a
  configuration file permits no change.
- The equivalent configuration is:

  ```toml
  [integrity]
  allow_no_change = false
  ```

- Precedence is explicit CLI selection, then `.receipt.toml`, then the safe
  default.
- The stored command still runs and all expectations, policy checks, and
  command-mutation protections still apply. The override changes only the
  repository-change requirement.
- Human, Markdown, and JSON output distinguish “change detected” from
  “no-change allowed”; they do not claim that a change occurred when the
  fingerprints are identical.

### Exact command arguments after `--`

- `start` uses Typer's supported variadic argument mechanism. It does not parse
  `sys.argv` manually.
- Tokens after `--` become one `argv` command specification and retain exact
  boundaries, including leading hyphens, spaces, Unicode, and shell
  metacharacters.
- The existing direct `--check`/`--check-arg` and explicit `--shell-check`
  interfaces remain supported.
- Conflicting CLI command forms are rejected with usage errors.
- A delimiter command overrides a configured command; misspelled Receipt
  options before `--` remain errors.
- Execution continues through the existing direct subprocess path with
  `shell=False`. Shell execution remains available only through the explicit
  shell-check mode.
- The exact stored vector is reused by `receipt verify`.

### README and examples

- The opening README demo is generated from
  `examples/test-greenwashing/fixture`.
- The fixture's declared Python check changes from exit 1 to exit 0 only because
  `assert response.status_code == 401` is weakened to a non-asserting
  expression.
- Receipt independently emits the blocking
  `removed-assertion-like-calls` finding for `tests/test_auth.py` and returns
  `FAIL`.
- A concise normal quick-start follows the failure demo and shows `start`,
  external modification, `verify` PASS, `show` CURRENT, and a later one-byte
  modification producing STALE.
- Quick starts and example scripts now recommend the delimiter syntax. The
  benchmark path continues to exercise the compatible legacy argument-vector
  interface.
- Safety caveats remain explicit: Receipt does not prove semantic correctness,
  determine check sufficiency, use an LLM, or run agents; heuristic policy
  checks have false positives and false negatives; source and evidence remain
  local.

## Data and schema changes

The canonical configuration field is `allow_no_change`.

- Active sessions store `request.allow_no_change` as a Boolean.
- New final receipts store root-level Boolean fields:
  `allow_no_change` and `repository_change_detected`.
- Verify JSON exposes both fields and emits the
  `no-repository-change` diagnostic when applicable.
- Start JSON exposes `allow_no_change`.
- The active-session, receipt, and CLI-output public JSON Schemas were
  regenerated from the typed models.
- New active-session and receipt hashes include the new stored fields.

New receipts are required by storage validation to contain both receipt fields.
The public receipt model permits the pair to be omitted only for immutable
historical compatibility.

## Compatibility behavior

- An old active session that omits `allow_no_change` loads with the secure
  default `false`.
- Its original active-session hash is validated using the historical payload
  shape. The active session is not rewritten merely by loading it.
- An immutable historical receipt that omits both new receipt fields validates
  against its historical hash and retains its historical verdict
  interpretation.
- Historical receipts are not mutated. Their absent fields remain not recorded
  rather than being represented as an approval that never existed.
- Existing `--check` plus `--check-arg` calls and explicit shell checks retain
  their prior stored command shapes and execution behavior.

## Files changed

Root and release notes:

- `README.md`
- `CHANGELOG.md`

Documentation:

- `docs/CLI_REFERENCE.md`
- `docs/COMMAND_EXECUTION.md`
- `docs/JSON_OUTPUT.md`
- `docs/POLICIES.md`
- `docs/PRODUCT_CONSTITUTION.md`
- `docs/RECEIPT_FORMAT.md`
- `docs/RECEIPT_SCHEMA.md`
- `docs/TROUBLESHOOTING.md`
- `docs/releases/V0.1.0.md`
- `docs/completion/PRE_LAUNCH_THREE_FIXES.md`

Examples:

- `examples/bug-fix/README.md`
- `examples/bug-fix/expected-output.txt`
- `examples/stale-receipt/README.md`
- `examples/stale-receipt/expected-output.txt`
- `examples/test-greenwashing/README.md`
- `examples/test-greenwashing/expected-output.txt`
- `examples/test-greenwashing/fixture/apply_change.py`
- `examples/test-greenwashing/fixture/tests/test_behavior.py` (replaced)
- `examples/test-greenwashing/fixture/tests/test_auth.py` (replacement)

Implementation and release scripts:

- `src/receipt/cli.py`
- `src/receipt/commands.py`
- `src/receipt/hashing.py`
- `src/receipt/models.py`
- `src/receipt/output.py`
- `src/receipt/presentation.py`
- `src/receipt/storage.py`
- `scripts/release_smoke.py`
- `scripts/run_examples.py`

Public schemas and generated fixtures:

- `schemas/active-v1.schema.json`
- `schemas/cli-output-v1.schema.json`
- `schemas/receipt-v1.schema.json`
- `tests/fixtures/cli-help/start.txt`
- `tests/fixtures/cli-output-v1-golden.json`
- `tests/fixtures/receipt-v1-hash.json`

Tests:

- `tests/integration/test_prelaunch_three_fixes.py`
- `tests/integration/test_verify_show.py`
- `tests/unit/test_cli.py`
- `tests/unit/test_commands.py`
- `tests/unit/test_models.py`
- `tests/unit/test_output.py`
- `tests/unit/test_receipt_hashing.py`
- `tests/unit/test_receipt_storage.py`
- `tests/unit/test_storage.py`

## Automated validation

The documented locked environment was used with a repository-local uv cache.
Final required commands and results:

```text
uv sync --locked
Resolved 23 packages; audited 23 packages; PASS

uv run ruff check .
All checks passed; PASS

uv run ruff format --check .
112 files already formatted; PASS

uv run mypy src
Success: no issues found in 12 source files; PASS

uv run pytest -q --basetemp .pytest-tmp\prelaunch-full-2
232 passed, 0 failed in 509.67s; PASS

uv build
Built receipt_evidence-0.1.0.tar.gz and
receipt_evidence-0.1.0-py3-none-any.whl; PASS
```

Additional release-artifact validation:

```text
uv run python -m scripts.sync_schemas
Schema sync: 3/3 current; PASS

uv run python -m scripts.cli_help_snapshots
CLI help snapshots: 5/5 current; PASS

uv run python scripts\run_examples.py
Examples: 3/3 current; PASS

git diff --check
0 errors; PASS
```

A broader type-check during implementation also passed:

```text
uv run --no-sync mypy src tests benchmarks scripts
Success: no issues found in 62 source files; PASS
```

The first complete test run after implementation reported 231 passed and one
failed help assertion. The CLI behavior and generated snapshot were correct;
the unit test had invoked Rich help under a different terminal environment from
the canonical snapshot generator. The assertion was changed to use the
canonical `CI=1`, `NO_COLOR=1`, `TERM=dumb`, 100-column environment, the focused
help/schema rerun passed 2/2, and the final full run above passed 232/232.

## Manual end-to-end scenarios

The installed `.venv\Scripts\receipt.exe` was exercised from Windows PowerShell
against five fresh temporary Git repositories under
`.pytest-tmp\manual-final-20260729-2`.

| Scenario | Result | Exit | Observed evidence |
| --- | --- | ---: | --- |
| A: no change | `FAIL` | 1 | `allow_no_change=false`, `repository_change_detected=false`, `no-repository-change` diagnostic |
| B: explicit override | `PASS` | 0 | `allow_no_change=true`, `repository_change_detected=false` |
| C: delimiter plus genuine fix | `PASS` | 0 | Failing baseline became passing after the tracked fixture change; `repository_change_detected=true` |
| D: anti-greenwashing | `FAIL` | 1 | Declared command result `EXIT 0`; blocking `removed-assertion-like-calls` finding in `tests/test_auth.py` with removed line `assert response.status_code == 401` |
| E: stale receipt | `STALE` | 3 | Verification first passed; `receipt show --json` reported `freshness=STALE` after the supplied one-byte mutation |

The automated suite additionally covers tracked one-byte, staged, and untracked
changes; exact reversion to the baseline; command-created mutations; config and
CLI precedence; old payload compatibility; exact Windows/PowerShell argument
preservation; literal shell metacharacters; conflicting command forms; legacy
direct and explicit shell modes; JSON visibility; schemas; and help snapshots.

## Known limitations

- Repository change detection proves only that the complete captured
  working-tree state differs from the baseline. It does not prove that the
  change is correct, relevant, or sufficient.
- A user-approved no-change verification deliberately relaxes only that state
  transition requirement and is disclosed in the receipt.
- The single declared check may be insufficient for the claim.
- Anti-greenwashing policy checks are deterministic heuristics and retain their
  documented false-positive and false-negative limitations.
- Direct argument-vector mode does not provide shell parsing, expansion,
  pipelines, or redirection. Those behaviors remain confined to explicit shell
  mode.
- Platform-specific process behavior is covered directly on Windows and by
  portable argument-vector tests; Linux and macOS were not available in this
  validation environment.

## Scope confirmation

This patch adds no agent integration, primary command, cloud feature, database,
dashboard, signing, multiple-check orchestration, GitHub App, remote storage,
telemetry, semantic review, or unrelated refactor. Receipt remains local-first,
agent-agnostic, single-check, and non-semantic.
