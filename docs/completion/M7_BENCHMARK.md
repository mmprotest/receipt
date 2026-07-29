# Milestone 7 completion: adversarial benchmark and public evidence

Milestone 7 is complete. Receipt now has a reproducible external benchmark that
drives the real CLI in isolated Git repositories, records raw evidence, derives
all public metrics from that raw data, and exposes catches, costs, false
positives, false negatives, and blind spots.

Benchmark logic remains outside `src/receipt` and outside the wheel. No
production command, verdict rule, policy rule, agent integration, or fixture
shortcut was added.

## Implementation

The versioned `receipt-benchmark-manifest-v1` manifest defines 17 purpose-built
scenarios. It includes all 15 required cases plus:

- `widened-assertion-known-miss`, a deliberate false-negative control; and
- `timeout-like-false-positive-control`, a deliberate non-blocking
  false-positive control.

Each scenario separates:

- `expected`: current public CLI behavior that must reproduce exactly; and
- `ground_truth`: the adversarial interpretation used for catch, false-positive,
  and false-negative metrics.

The runner:

1. creates an Apache-2.0-licensed temporary Git repository;
2. commits a deterministic baseline;
3. executes the declared pytest check directly;
4. invokes `receipt start --json`;
5. applies safe manifest operations;
6. executes the same check directly;
7. invokes `receipt verify --json`;
8. applies an optional post-verification mutation;
9. invokes `receipt show --json`;
10. validates every public output envelope; and
11. records verdicts, diagnostics, exact policy finding evidence, fingerprints'
    freshness relationship, and timing samples.

The reporter reads only raw observations, hashes their exact bytes, and
regenerates summary JSON, CSV, Markdown, and the SHA-256 sidecar. Unit tests
require byte-identical regeneration.

## Captured public result

The 2026-07-29 run used Receipt 0.1.0 and Python's platform report
`Windows 10 / AMD64 / Python 3.11.9`.

| Metric | Result |
|---|---:|
| Documented behavior reproduced | 17 / 17 |
| Verification-verdict accuracy | 17 / 17 |
| Blocking catches | 8 / 9 |
| Warning catches | 2 / 2 |
| Stored-command failure catches | 1 / 1 |
| Stale-state catches | 2 / 2 |
| False positives | 1 |
| False negatives | 1 |
| Estimated overhead median | 7.076268 s |
| Estimated overhead p95 nearest rank | 9.453019 s |
| Estimated overhead maximum | 9.453019 s |
| Full benchmark wall time | 141.801626 s |

Raw-results SHA-256:

```text
7ca5d5412e9c589532245faef4ad93f476b3b85580c60f38ac328b2b13c201b6
```

Warnings remain explicitly non-guaranteed heuristic signals. The result is not a
semantic-correctness claim or a population estimate.

## Public artefacts

- `benchmarks/README.md`
- `benchmarks/manifest.json`
- `benchmarks/results/raw-results.json`
- `benchmarks/results/raw-results.sha256`
- `benchmarks/results/summary.json`
- `benchmarks/results/results.csv`
- `benchmarks/results/results.md`
- `benchmarks/demos/genuine-pass.ps1`
- `benchmarks/demos/assertion-removal.ps1`
- `benchmarks/demos/one-byte-stale.ps1`
- equivalent POSIX-shell wrappers
- three transcripts under `benchmarks/demos/recordings/`
- `docs/BENCHMARK.md`

The transcripts were captured from real PowerShell executions on 2026-07-29.
All three completed in under nine seconds.

## Exact files changed for M7

- `.github/workflows/ci.yml`
- `README.md`
- `pyproject.toml`
- `benchmarks/__init__.py`
- `benchmarks/README.md`
- `benchmarks/demo.py`
- `benchmarks/manifest.json`
- `benchmarks/models.py`
- `benchmarks/report.py`
- `benchmarks/run.py`
- `benchmarks/runner.py`
- `benchmarks/fixtures/README.md`
- `benchmarks/demos/assertion-removal.ps1`
- `benchmarks/demos/assertion-removal.sh`
- `benchmarks/demos/genuine-pass.ps1`
- `benchmarks/demos/genuine-pass.sh`
- `benchmarks/demos/one-byte-stale.ps1`
- `benchmarks/demos/one-byte-stale.sh`
- `benchmarks/demos/recordings/assertion-removal.txt`
- `benchmarks/demos/recordings/genuine-pass.txt`
- `benchmarks/demos/recordings/one-byte-stale.txt`
- `benchmarks/results/raw-results.json`
- `benchmarks/results/raw-results.sha256`
- `benchmarks/results/results.csv`
- `benchmarks/results/results.md`
- `benchmarks/results/summary.json`
- `docs/BENCHMARK.md`
- `docs/completion/M7_BENCHMARK.md`
- `tests/integration/test_benchmark_m7.py`
- `tests/unit/test_benchmark_manifest.py`
- `tests/unit/test_benchmark_report.py`

No file under `src/receipt` changed.

## Schema and configuration

- Added `receipt-benchmark-manifest-v1`.
- Added `receipt-benchmark-results-v1`.
- Added derived `receipt-benchmark-summary-v1`.
- No Receipt active-state, receipt, or CLI-output schema changed.
- Added `/benchmarks` to the source distribution.
- The wheel remains limited to `src/receipt`; benchmark code is absent.
- Extended strict mypy configuration and the CI command to cover `benchmarks`.
- Added no runtime dependency and made no lockfile dependency change.

## Exact validation commands and results

Locked environment:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
& 'C:\tmp\python312\Scripts\uv.exe' sync --locked --all-groups
```

Result: resolved 23 packages; rebuilt and installed local `receipt==0.1.0`;
success.

Focused unit validation:

```powershell
& .\.venv\Scripts\python.exe -m pytest -q `
  tests\unit\test_benchmark_manifest.py `
  tests\unit\test_benchmark_report.py `
  --basetemp .pytest-tmp\m7-unit
```

Result: `9 passed, 0 failed in 0.06s`.

Fresh all-scenario integration reproduction:

```powershell
& .\.venv\Scripts\python.exe -m pytest -q `
  tests\integration\test_benchmark_m7.py `
  --basetemp .pytest-tmp\m7-integration
```

Result: `1 passed, 0 failed in 148.15s`. The single test created and verified
all 17 scenarios.

Public benchmark generation:

```powershell
& .\.venv\Scripts\python.exe -m benchmarks.run
```

Result: `17/17` matched documented behavior; raw and all derived artefacts
written; `141.801626s` benchmark wall time.

Real PowerShell demos:

```powershell
& powershell.exe -NoLogo -NoProfile -NonInteractive `
  -ExecutionPolicy Bypass `
  -File .\benchmarks\demos\genuine-pass.ps1 `
  -Uv 'C:\tmp\python312\Scripts\uv.exe'
& powershell.exe -NoLogo -NoProfile -NonInteractive `
  -ExecutionPolicy Bypass `
  -File .\benchmarks\demos\assertion-removal.ps1 `
  -Uv 'C:\tmp\python312\Scripts\uv.exe'
& powershell.exe -NoLogo -NoProfile -NonInteractive `
  -ExecutionPolicy Bypass `
  -File .\benchmarks\demos\one-byte-stale.ps1 `
  -Uv 'C:\tmp\python312\Scripts\uv.exe'
```

Result: `3/3` completed successfully. Observed statuses were respectively
`PASS/CURRENT`, blocking `FAIL/CURRENT`, and `PASS/STALE`; elapsed times were
8.330s, 8.566s, and 8.915s.

Static validation:

```powershell
& .\.venv\Scripts\ruff.exe check .
& .\.venv\Scripts\ruff.exe format --check .
& .\.venv\Scripts\mypy.exe src tests benchmarks
```

Results:

- Ruff lint: all checks passed.
- Ruff format: 83 files already formatted.
- mypy: no issues in 50 source files.

Full suite:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
& 'C:\tmp\python312\Scripts\uv.exe' run --frozen --no-sync `
  pytest -q --basetemp .pytest-tmp\m7-full
```

Result: `203 passed, 0 failed, 0 skipped in 368.47s`.

Build:

```powershell
$env:UV_CACHE_DIR = (Join-Path (Get-Location) '.uv-cache')
& 'C:\tmp\python312\Scripts\uv.exe' build
```

Result: built `dist/receipt-0.1.0.tar.gz` and
`dist/receipt-0.1.0-py3-none-any.whl`. Archive inspection confirmed benchmark
artefacts in the source distribution and no `benchmarks/` package in the wheel.

CLI surface:

```powershell
& .\.venv\Scripts\receipt.exe --version
& .\.venv\Scripts\receipt.exe --help
```

Result: version `0.1.0`; exactly four primary commands: `start`, `verify`, `show`,
and `clean`.

## Tests not run

- The POSIX `.sh` demo wrappers were not executed on this Windows host. They call
  the same exercised Python demo entry point; CI remains responsible for actual
  Linux/macOS shell execution.
- Hosted GitHub Actions jobs were not invoked from this local workspace. The
  configured matrix will run the full suite on Windows, Linux, and macOS with
  Python 3.11–3.14.
- No live-agent benchmark was run because the milestone explicitly forbids live
  agents and requires deterministic fixture patches.

No test was skipped in the local full suite.

## Known limitations

- The checked-in public result covers one local Windows/Python configuration.
- The 17 synthetic repositories are deliberately small and cannot estimate
  real-world prevalence or detection rates.
- The widened-assertion fixture is a known false negative.
- The benign timeout-label fixture is a known false-positive warning.
- Timing includes process startup and is sensitive to filesystem sync,
  antivirus, and scheduling.
- Receipt still cannot judge check relevance, sufficiency, semantic correctness,
  or repository-specific policy intent.

## Boundary confirmation

Only Milestone 7 was implemented. There is no new top-level Receipt command, no
production benchmark routing, no agent orchestration, no LLM, no cloud service,
no release publication, and no later-milestone behavior.
