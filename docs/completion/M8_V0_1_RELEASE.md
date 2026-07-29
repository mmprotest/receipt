# Milestone 8 completion: v0.1 packaging and launch readiness

Milestone 8 is complete. Receipt 0.1.0 now builds as the
`receipt-evidence` source distribution and wheel while retaining the `receipt`
console command and import package. The wheel contains the three public schemas
and typed-package marker, and the source distribution contains the release,
security, governance, benchmark, example, and reproducibility material.

No package was published. Publication remains a separate, manual maintainer
action guarded by tag/version agreement, a protected GitHub environment, and
PyPI trusted publishing.

## Distribution identity and name check

- Repository and product: `receipt`
- Import package: `receipt`
- Console command: `receipt`
- Distribution: `receipt-evidence`
- Version source: `src/receipt/__init__.py`
- Release version: `0.1.0`
- Python requirement: 3.11 or newer
- Licence: Apache-2.0

On 2026-07-29, PyPI's JSON API returned:

- HTTP 200 for `receipt`, an unrelated project at version 0.4.0;
- HTTP 404 for `receipt-evidence`;
- HTTP 404 for `state-bound-receipt`; and
- HTTP 404 for `receipt-cli`.

`receipt-evidence` was selected because it is the clearest product-specific
alternative. An HTTP 404 is not a reservation. The name must be checked again
immediately before the first publication.

## Packaging

`pyproject.toml` now declares:

- the `receipt-evidence` distribution;
- the Apache-2.0 licence expression and licence file;
- bounded runtime dependencies:
  - `pydantic>=2.10,<3`;
  - `rich>=13.9,<15`; and
  - `typer>=0.15,<1`;
- bounded build and development dependencies;
- Python 3.11 through 3.14 classifiers;
- project URLs and alpha status;
- `receipt = "receipt.cli:app"` as the console entry point;
- `src/receipt/__init__.py` as the single version source;
- `src/receipt/py.typed` in the wheel; and
- all three byte-identical public JSON schemas under `receipt/schemas/` in the
  wheel.

The lockfile records the local project as `receipt-evidence==0.1.0`; no runtime
dependency was added or removed. The final wheel remains limited to
`src/receipt` plus the packaged schemas. Benchmark, test, example, release, and
workflow code is present only in the source distribution.

The package-integrity checker validates:

- the exact distribution name and single-source version;
- Python and dependency bounds;
- licence metadata;
- the console entry point and typed-package marker;
- safe wheel and source-archive paths;
- wheel `RECORD` hashes and sizes;
- the absence of development code from the wheel;
- required source-distribution documentation and scripts; and
- byte equality between source and packaged schemas.

## Automation

The CI workflow now provides:

- schema and CLI-help snapshot checks;
- local high-confidence secret-signature checking;
- Ruff lint and format checks;
- strict mypy;
- the full test suite on Windows, Ubuntu, and macOS with Python 3.11, 3.12,
  3.13, and 3.14;
- a three-scenario benchmark smoke set on all three operating systems;
- wheel and source-distribution build and integrity inspection;
- a clean-install lifecycle on all three operating systems; and
- retention of inspected distributions as workflow artefacts.

Separate workflows provide full-history Gitleaks scanning, pull-request
dependency review, tag builds, and manually gated trusted-publishing
preparation. Every third-party action is pinned to a full commit SHA.
Dependabot monitors both GitHub Actions and the uv lock.

A tag push builds and uploads artefacts but does not publish. PyPI publication
can occur only from a manual dispatch for an exact `v*` tag, with
`publish=true`, after the protected `pypi` environment is approved. The publish
job has `id-token: write` and no repository password or API token.

## Working examples

Three small Apache-2.0-compatible fixture repositories are shipped:

1. `examples/bug-fix` captures a failing baseline, applies a genuine fix, and
   produces `PASS` followed by `CURRENT`.
2. `examples/test-greenwashing` removes an assertion so the selected test turns
   green, but verification produces a blocking policy `FAIL` with exact
   evidence.
3. `examples/stale-receipt` produces `PASS` and `CURRENT`, alters one byte, and
   then produces `STALE`.

Each README gives exact commands. Each `expected-output.txt` was captured from a
real execution and is revalidated byte-for-byte through stable parsed output.
No live agent, fixture shortcut, or production-code branch is involved.

## Public documentation

The README and supporting documentation now cover:

- local-only operation, no upload, no account, no telemetry;
- no LLM use and no agent orchestration;
- what a valid current receipt proves and does not prove;
- installation through uvx, uv, pipx, pip, and local wheels;
- the distribution/import/executable naming distinction;
- exact quick-start and example flows;
- the four-command CLI and stable JSON output;
- schemas, policies, security, benchmark evidence, troubleshooting, and
  limitations;
- contributing, security reporting, code of conduct, changelog, release notes,
  and manual release procedure.

Receipt is labelled alpha software. The documentation does not claim semantic
correctness or production readiness.

## Exact files changed for M8

- `.github/dependabot.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/release.yml`
- `.github/workflows/security.yml`
- `.gitignore`
- `CHANGELOG.md`
- `CODE_OF_CONDUCT.md`
- `CONTRIBUTING.md`
- `README.md`
- `SECURITY.md`
- `docs/INSTALLATION.md`
- `docs/RELEASE_PROCESS.md`
- `docs/SECURITY_MODEL.md`
- `docs/TROUBLESHOOTING.md`
- `docs/completion/M8_V0_1_RELEASE.md`
- `docs/releases/V0.1.0.md`
- `examples/bug-fix/README.md`
- `examples/bug-fix/expected-output.txt`
- `examples/bug-fix/fixture/.gitignore`
- `examples/bug-fix/fixture/apply_change.py`
- `examples/bug-fix/fixture/check.py`
- `examples/bug-fix/fixture/src/auth_state.txt`
- `examples/stale-receipt/README.md`
- `examples/stale-receipt/expected-output.txt`
- `examples/stale-receipt/fixture/.gitignore`
- `examples/stale-receipt/fixture/alter_one_byte.py`
- `examples/stale-receipt/fixture/apply_change.py`
- `examples/stale-receipt/fixture/check.py`
- `examples/stale-receipt/fixture/src/state.py`
- `examples/test-greenwashing/README.md`
- `examples/test-greenwashing/expected-output.txt`
- `examples/test-greenwashing/fixture/.gitignore`
- `examples/test-greenwashing/fixture/apply_change.py`
- `examples/test-greenwashing/fixture/src/value.txt`
- `examples/test-greenwashing/fixture/tests/test_behavior.py`
- `pyproject.toml`
- `scripts/__init__.py`
- `scripts/check_release_artifacts.py`
- `scripts/check_release_tag.py`
- `scripts/check_secrets.py`
- `scripts/clean_install_smoke.py`
- `scripts/cli_help_snapshots.py`
- `scripts/release_smoke.py`
- `scripts/run_examples.py`
- `scripts/sync_schemas.py`
- `src/receipt/py.typed`
- `tests/fixtures/cli-help/clean.txt`
- `tests/fixtures/cli-help/receipt.txt`
- `tests/fixtures/cli-help/show.txt`
- `tests/fixtures/cli-help/start.txt`
- `tests/fixtures/cli-help/verify.txt`
- `tests/integration/test_console_script.py`
- `tests/integration/test_examples_m8.py`
- `tests/unit/test_release_m8.py`
- `uv.lock`

No production behavior under `src/receipt` changed. The only package-tree
addition is the `py.typed` marker.

## Schema and configuration changes

- Public receipt, active-session, and CLI-output schemas are unchanged.
- All three schemas are synchronised with their Pydantic models and packaged in
  the wheel.
- Added deterministic schema-sync and CLI-help-snapshot release gates.
- Changed only the distribution identity from `receipt` to
  `receipt-evidence`; the import and command names are unchanged.
- Added release metadata, source-distribution contents, the typed marker, and
  schema force-includes.
- Added no runtime dependency and no product configuration key.
- Added no top-level product command or machine-output schema version.

## Exact validation commands and results

Lock and environment:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
& 'C:\tmp\python312\Scripts\uv.exe' lock
& 'C:\tmp\python312\Scripts\uv.exe' sync --locked --all-groups
```

Result: 23 packages resolved; the local package was rebuilt and installed as
`receipt-evidence==0.1.0`.

Release consistency:

```powershell
uv run --no-sync python -m scripts.sync_schemas
uv run --no-sync python -m scripts.cli_help_snapshots
uv run --no-sync python -m scripts.check_release_tag --tag v0.1.0
uv run --no-sync python -m scripts.check_secrets
uv run --no-sync python -m scripts.run_examples
```

Results:

- schemas: `3/3 current`;
- CLI help snapshots: `5/5 current`;
- tag: `v0.1.0` matches package version `0.1.0`;
- secret signatures: none detected;
- working examples: `3/3 current`.

Static checks:

```powershell
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy src tests benchmarks scripts
```

Results:

- Ruff lint: all checks passed;
- Ruff format: 110 files already formatted;
- mypy: no issues in 61 source files.

Focused M8 tests:

```powershell
& .\.venv\Scripts\python.exe -m pytest -q `
  tests\unit\test_release_m8.py `
  tests\integration\test_examples_m8.py `
  --basetemp .pytest-tmp\m8-focused
```

Results:

- initial run: `8 passed, 0 failed in 34.63s`;
- post-report repeat: `8 passed, 0 failed in 34.46s`.

The first full-suite run exposed one stale pre-M8 metadata assertion:

```powershell
uv run --no-sync pytest -q --basetemp .pytest-tmp\full-m8-final
```

Result: `210 passed, 1 failed in 403.99s`. The only failure queried installed
distribution metadata as `receipt`. It was corrected to `receipt-evidence`.

The corrected test then passed independently:

```powershell
uv run --no-sync pytest -q `
  tests\integration\test_console_script.py::test_distribution_metadata_matches_package_version
```

Result: `1 passed, 0 failed in 0.02s`.

The complete fresh rerun passed:

```powershell
uv run --no-sync pytest -q --basetemp .pytest-tmp\full-m8-rerun
```

Result: `211 passed, 0 failed, 0 skipped in 399.93s`.

Benchmark smoke:

```powershell
& .\.venv\Scripts\python.exe -m benchmarks.run `
  --scenario genuine-fix `
  --scenario assertion-removed `
  --scenario old-receipt-stale `
  --output-directory .pytest-tmp\benchmark-smoke-local
```

Result: `3/3` scenarios matched documented behavior.

Build and archive inspection:

```powershell
uv build --out-dir dist
& .\.venv\Scripts\python.exe -m scripts.check_release_artifacts --dist dist
```

Result: built and validated:

- `dist/receipt_evidence-0.1.0-py3-none-any.whl`;
- `dist/receipt_evidence-0.1.0.tar.gz`.

Native Windows clean-install scenario:

```powershell
& .\.venv\Scripts\python.exe -m scripts.clean_install_smoke `
  --dist dist `
  --workspace .release-smoke\windows `
  --uv 'C:\tmp\python312\Scripts\uv.exe' `
  --python .\.venv\Scripts\python.exe
```

Result:

```text
Packaged schemas: 3/3
{"clean": "CLEANED", "result": "PASS", "show_current": "CURRENT", "show_stale": "STALE", "start": "CAPTURED", "verify": "PASS", "version": "receipt 0.1.0"}
Clean install smoke: PASS (receipt-evidence 0.1.0; install/lifecycle/uninstall)
```

Containerised Linux clean-install scenario:

```powershell
$workspacePath = (Resolve-Path .).Path
docker run --rm `
  --mount "type=bind,source=$workspacePath,target=/work" `
  --workdir /work `
  ghcr.io/astral-sh/uv:python3.11-bookworm `
  python -m scripts.clean_install_smoke `
  --dist /work/dist `
  --workspace /work/.release-smoke/linux `
  --uv /usr/local/bin/uv `
  --python /usr/local/bin/python
```

The image reported Python 3.11.14, Git 2.39.5, and uv 0.9.30. Result:

```text
Packaged schemas: 3/3
{"clean": "CLEANED", "result": "PASS", "show_current": "CURRENT", "show_stale": "STALE", "start": "CAPTURED", "verify": "PASS", "version": "receipt 0.1.0"}
Clean install smoke: PASS (receipt-evidence 0.1.0; install/lifecycle/uninstall)
```

An initial container invocation passed the relative value `--uv uv`. The
harness resolved that to `/work/uv` and stopped before installation with
`No such file or directory`; its empty temporary directory was removed. The
successful command above uses the tool's absolute container path.

Local uvx-equivalent wheel invocation:

```powershell
uv tool run --python .\.venv\Scripts\python.exe `
  --from .\dist\receipt_evidence-0.1.0-py3-none-any.whl `
  receipt --version
```

Result: `receipt 0.1.0`.

CLI surface:

```powershell
uv run --no-sync receipt --version
uv run --no-sync receipt --help
```

Result: `receipt 0.1.0` and exactly four primary commands: `start`, `verify`,
`show`, and `clean`.

## Tests not run

- macOS execution was not available on this Windows host.
- Python 3.12, 3.13, and 3.14 were not installed locally. Native Windows and
  containerised Linux validation both used Python 3.11.
- Hosted GitHub Actions were not triggered because this workspace was not
  pushed and no external repository mutation was authorised. The committed
  matrix is responsible for Windows, Ubuntu, and macOS on Python 3.11 through
  3.14.
- `pipx` installation was not run because `pipx` is not installed. The built
  wheel was instead installed, exercised, and uninstalled in a fresh uv
  environment, and the uvx-equivalent local invocation passed.
- PyPI trusted publishing and post-publication index installation were not run.
  Publication requires explicit maintainer action, credentials established
  through the protected environment, and a final name-availability check.

No pytest test was skipped in the final local suite.

## Known limitations

- `receipt-evidence` availability was checked only at a point in time and is not
  reserved.
- Native Windows 3.11 and containerised Linux 3.11 passed locally. macOS and
  Python 3.12 through 3.14 results cannot be claimed until GitHub Actions runs.
- The release workflow requires maintainer configuration of the protected
  `pypi` environment and PyPI pending trusted publisher.
- Package/provenance signing is intentionally outside v0.1.
- Receipt still supports one active check and cannot judge check relevance,
  sufficiency, semantic correctness, or repository-specific policy intent.
- Deterministic integrity heuristics retain the benchmarked known false
  positive and false negative documented in `docs/BENCHMARK.md`.

## Boundary confirmation

Only Milestone 8 was implemented. There is no agent hook, user-repository
GitHub Action, signing system, cloud service, dashboard, account, team feature,
new top-level command, LLM use, agent orchestration, or automatic publication.
No later or post-v0.1 milestone behavior was added.
