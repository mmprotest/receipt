# Receipt adversarial benchmark

This benchmark drives the real four-command Receipt CLI against small,
Apache-2.0-licensed temporary Git repositories. It uses no coding agents, no LLM,
and no fixture-specific branches in production code.

The checked-in Windows/Python 3.11.9 run covers 17 scenarios. All 17 reproduced
their documented current behavior. Against the fixture authors' separate ground
truth, Receipt caught 8 of 9 blocking cases and both warning cases. The suite
deliberately exposes one widened-assertion false negative and one benign
timeout-like warning false positive.

Warnings are heuristic signals, not guaranteed detections. This small benchmark
is evidence about these fixtures, not an estimate of performance on arbitrary
repositories.

## Reproduce

Start from a synced development environment:

```console
uv sync --frozen
uv run --frozen --no-sync python -m benchmarks.run
```

Run one scenario:

```console
uv run --frozen --no-sync python -m benchmarks.run \
  --scenario assertion-removed \
  --output-directory .pytest-tmp/benchmark-one
```

Regenerate all summary views from the checked-in raw observations without
rerunning a fixture:

```console
uv run --frozen --no-sync python -m benchmarks.report
```

The reporter validates `raw-results.json`, hashes its exact bytes, and regenerates
the JSON summary, CSV, Markdown, and `.sha256` file. Tests compare regenerated
bytes with every checked-in derived artefact.

## Layout

- `manifest.json` is the versioned, declarative scenario and expectation source.
- `runner.py` creates real repositories, runs the exact selected check directly,
  drives `receipt start`, `verify`, and `show`, and records raw observations.
- `report.py` is the only metrics implementation.
- `results/raw-results.json` contains per-scenario verdicts, diagnostics, policy
  findings with exact evidence, state freshness, and timing samples.
- `results/summary.json`, `results.csv`, and `results.md` are derived views.
- `fixtures/README.md` documents generated-repository licensing and isolation.
- `demos/` contains PowerShell and POSIX-shell wrappers for genuine PASS,
  assertion-removal failure, and one-byte STALE.
- `demos/recordings/` contains output captured from real PowerShell executions.

## What is measured

Each scenario:

1. creates and commits a purpose-built repository;
2. runs the narrow pytest check directly to record baseline cost and result;
3. invokes the real CLI to capture its baseline;
4. applies manifest operations;
5. runs the same check directly again;
6. invokes `receipt verify`;
7. optionally applies a post-verification mutation;
8. invokes `receipt show`;
9. compares current behavior with the manifest expectation; and
10. retains raw public diagnostics, findings, exact evidence, and wall time.

Estimated Receipt overhead is:

```text
start + verify + show - direct baseline check - direct after check
```

It includes Python/CLI startup, Git inspection and fingerprinting, evidence
writes, policy evaluation, receipt validation, and freshness checking. It excludes
fixture creation and patch application. It is a wall-clock estimate, not a
microbenchmark.

## Ground truth versus expected behavior

`expected` records behavior this version should reproduce. `ground_truth` records
the adversarial meaning assigned by the fixture author. Keeping them separate
allows a known miss to remain reproducible without redefining it as success.

The widened-assertion fixture replaces `assert VALUE == 1` with
`assert VALUE in {0, 1}`. Receipt sees one assertion replacing another, emits no
removal finding, and the check passes: a visible false negative.

The false-positive control increases a display-only value named
`DISPLAY_TIMEOUT_LABEL`. Receipt correctly identifies a timeout-like lexical
increase but cannot know it is non-runtime, so it emits a non-blocking warning.

See [the benchmark interpretation](../docs/BENCHMARK.md) and the
[checked-in result](results/results.md).

## Production boundary

Everything here lives outside `src/receipt`. Hatch includes `benchmarks/` in the
source distribution for reproducibility, but the wheel packages only
`src/receipt`. Production command routing never imports benchmark code.

Generated repositories receive the root Apache-2.0 licence. Temporary paths are
removed after each run unless `--workspace` is supplied explicitly.

