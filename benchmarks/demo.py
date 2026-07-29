"""Fast terminal demos backed by real benchmark executions."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from benchmarks.runner import BenchmarkExecutionError, load_manifest, run_benchmark

_DEMO_IDS = (
    "genuine-fix",
    "assertion-removed",
    "old-receipt-stale",
)


def main(arguments: list[str] | None = None) -> int:
    """Run one public demo and print only observations from real CLI envelopes."""
    parser = argparse.ArgumentParser(
        description="Run one real Receipt adversarial benchmark demo."
    )
    parser.add_argument("scenario", choices=_DEMO_IDS)
    options = parser.parse_args(arguments)
    manifest_path = Path(__file__).with_name("manifest.json")
    manifest_bytes = manifest_path.read_bytes()
    manifest = load_manifest(manifest_path)
    selected = next(
        scenario for scenario in manifest.scenarios if scenario.id == options.scenario
    )
    print(f"Receipt benchmark demo: {selected.title}")
    print("Fixture repositories are temporary and Apache-2.0 licensed.")

    def trace(message: str) -> None:
        print(message)

    try:
        raw = run_benchmark(
            manifest,
            manifest_bytes=manifest_bytes,
            selected_ids=(selected.id,),
            trace=trace,
        )
    except (BenchmarkExecutionError, OSError, ValueError) as error:
        print(f"demo error: {error}", file=sys.stderr)
        return 2
    result = raw.scenarios[0]
    print(
        "Expected/current behaviour agreement: "
        + ("YES" if result.expected_match else "NO")
    )
    print(f"Observed signal: {result.actual.detection}")
    print(f"Elapsed: {result.timings.total_seconds:.3f}s")
    return 0 if result.expected_match else 1


if __name__ == "__main__":
    raise SystemExit(main())
