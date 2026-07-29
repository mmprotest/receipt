"""Command-line entry point for the external adversarial benchmark."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from benchmarks.report import write_reports
from benchmarks.runner import (
    BenchmarkExecutionError,
    canonical_json_bytes,
    load_manifest,
    run_benchmark,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Receipt's external, manifest-driven adversarial benchmark."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path(__file__).with_name("manifest.json"),
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=Path(__file__).with_name("results"),
    )
    parser.add_argument(
        "--scenario",
        action="append",
        default=[],
        help="Run one scenario ID; repeat to preserve the requested order.",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        help="Keep generated fixture repositories under this empty directory.",
    )
    parser.add_argument("--trace", action="store_true")
    return parser


def main(arguments: list[str] | None = None) -> int:
    """Run fixtures, publish raw observations, then derive every metric."""
    options = _parser().parse_args(arguments)
    try:
        manifest_bytes = options.manifest.read_bytes()
        manifest = load_manifest(options.manifest)
        raw = run_benchmark(
            manifest,
            manifest_bytes=manifest_bytes,
            selected_ids=options.scenario,
            workspace=options.workspace,
            trace=print if options.trace else None,
        )
        options.output_directory.mkdir(parents=True, exist_ok=True)
        raw_path = options.output_directory / "raw-results.json"
        raw_path.write_bytes(canonical_json_bytes(raw.model_dump(mode="json")))
        metrics = write_reports(raw_path, options.output_directory)
    except (BenchmarkExecutionError, OSError, ValueError) as error:
        print(f"benchmark error: {error}", file=sys.stderr)
        return 2

    expected = metrics["expected_behaviour"]
    assert isinstance(expected, dict)
    mismatches = expected["mismatched_scenarios"]
    print(
        f"Benchmark complete: {expected['matched']}/{expected['total']} "
        f"scenarios matched documented behaviour."
    )
    print(f"Raw results: {raw_path}")
    if mismatches:
        print("Mismatches: " + ", ".join(mismatches), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
