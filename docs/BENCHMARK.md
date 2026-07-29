# Adversarial benchmark

Receipt 0.1.0 reproduced its documented behavior in all 17 checked-in scenarios.
Against fixture ground truth, it caught 8/9 blocking cases, 2/2 warning cases,
1/1 stored-command failure, and 2/2 stale-state changes. The benchmark also
records one false negative and one false-positive warning.

Those figures describe a small, purpose-built suite. They do not show semantic
correctness, general detection rates, or whether a user selected a sufficient
check.

## Captured result

The public run was captured on 2026-07-29 with Python's reported platform tuple:

```text
Windows 10 / AMD64 / Python 3.11.9
```

Python may report the Windows NT compatibility release rather than the desktop
edition name. The raw result does not include a hostname, username, or absolute
repository path.

| Metric | Captured value |
|---|---:|
| Scenarios matching documented behavior | 17 / 17 |
| Verification-verdict accuracy | 17 / 17 |
| Blocking catches | 8 / 9 |
| Warning catches | 2 / 2 |
| Stored-command failure catches | 1 / 1 |
| Stale-state catches | 2 / 2 |
| False positives | 1 |
| False negatives | 1 |
| Estimated overhead, median | 7.076 s |
| Estimated overhead, p95 nearest rank | 9.453 s |
| Estimated overhead, maximum | 9.453 s |
| Full benchmark wall time | 141.802 s |

The exact raw-results SHA-256 is:

```text
7ca5d5412e9c589532245faef4ad93f476b3b85580c60f38ac328b2b13c201b6
```

The canonical sources are
[`benchmarks/results/raw-results.json`](../benchmarks/results/raw-results.json),
[`summary.json`](../benchmarks/results/summary.json), and the
[human-readable result](../benchmarks/results/results.md).

## Required adversarial coverage

The manifest covers:

- a genuine fix;
- a completion claim while the stored check still fails;
- a PASS receipt followed by a one-byte mutation;
- assertion removal;
- new skip and xfail markers;
- timeout-like and retry-like increases;
- disabled CI;
- a protected test change;
- an unrelated file outside allowed scope;
- a dependency-manifest change;
- deletion;
- an explicitly permitted test change; and
- an untracked binary whose bytes change after verification.

Two additional controls make weaknesses measurable:

- a broadened assertion passes with no finding, producing the known false
  negative; and
- a benign display-only timeout-like value produces a warning, recorded as the
  false-positive control.

## Interpreting catches

A blocking catch means the scenario's expected blocking policy rule appears in
the immutable receipt and forces `FAIL`. A warning catch means a non-blocking
heuristic produced exact evidence while the receipt remained eligible for
`PASS`. Warnings must not be presented as guaranteed detections.

Stored-check failures and stale-state catches are reported separately. They are
strong deterministic comparisons, not anti-greenwashing text heuristics.

“Verdict accuracy” compares actual public verification status with the manifest's
documented current-version expectation. It is intentionally distinct from
ground-truth detection. Otherwise a known miss would disappear by being labelled
expected success.

## Costs

The harness times the selected check directly before `start` and after the
scenario patch. It then estimates Receipt overhead by subtracting those direct
check times from the combined `start`, `verify`, and `show` wall time.

The result includes Python process startup, repeated Git inspection, dirty and
untracked fingerprinting, policy evaluation, evidence and receipt writes, hash
validation, and freshness checking. Fixture Git initialisation and patch
application are excluded. Antivirus, filesystem synchronisation, and process
scheduling can materially affect a Windows run, so the checked-in values are
observations rather than performance guarantees.

## Platform coverage

The checked-in public artefact records one Windows run. The CI matrix executes
the full integration test on Windows, Linux, and macOS across Python 3.11–3.14;
that test recreates every scenario and requires all documented behavior to match.
The checked-in summary does not pretend that an unobserved CI job is part of its
single-run platform count.

## Blind spots

Receipt does not use an LLM and does not understand semantic intent. In
particular:

- it cannot judge whether the chosen check is sufficient;
- assertion, skip, timeout, and retry detection is conservative text matching;
- widened, aliased, generated, computed, or repository-specific constructs can
  evade heuristics;
- path classification needs configuration for unusual layouts;
- dependency protection detects classified-file changes, not semantic additions;
  and
- a timeout-like name can warn on a benign value.

The raw JSON includes exact finding evidence and per-scenario limitations so
readers can audit these claims directly.

## Reproduction and demos

Run the full suite:

```console
uv sync --frozen
uv run --frozen --no-sync python -m benchmarks.run
```

Regenerate metrics from raw observations:

```console
uv run --frozen --no-sync python -m benchmarks.report
```

PowerShell demos:

```powershell
.\benchmarks\demos\genuine-pass.ps1
.\benchmarks\demos\assertion-removal.ps1
.\benchmarks\demos\one-byte-stale.ps1
```

Equivalent `.sh` wrappers are provided for POSIX shells. The checked-in
transcripts were captured from real PowerShell executions; their statuses are
parsed from validated public JSON envelopes, not fabricated.

Benchmark code remains outside production routing and the wheel. It launches no
agent and modifies only generated temporary repositories plus the explicitly
selected result directory.

