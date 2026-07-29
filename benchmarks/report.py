"""Regenerate every public metric and view from raw benchmark observations."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from io import StringIO
from pathlib import Path
from statistics import median
from typing import TypedDict

from benchmarks.models import RawBenchmarkResults, ScenarioResult


class CatchMetric(TypedDict):
    """Count and IDs for one ground-truth detection category."""

    caught: int
    expected: int
    rate: float
    caught_scenarios: list[str]
    missed_scenarios: list[str]


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6) if denominator else 1.0


def _catch_metric(
    scenarios: tuple[ScenarioResult, ...],
    category: str,
) -> CatchMetric:
    expected = tuple(
        scenario
        for scenario in scenarios
        if scenario.ground_truth.detection == category
    )
    caught = tuple(
        scenario for scenario in expected if scenario.actual.detection == category
    )
    caught_ids = [scenario.id for scenario in caught]
    return {
        "caught": len(caught),
        "expected": len(expected),
        "rate": _rate(len(caught), len(expected)),
        "caught_scenarios": caught_ids,
        "missed_scenarios": [
            scenario.id for scenario in expected if scenario.id not in caught_ids
        ],
    }


def _nearest_rank(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile * len(ordered)))
    return round(ordered[rank - 1], 6)


def calculate_metrics(raw: RawBenchmarkResults, raw_sha256: str) -> dict[str, object]:
    """Calculate all benchmark metrics from raw per-scenario observations."""
    scenarios = raw.scenarios
    expected_matches = [scenario for scenario in scenarios if scenario.expected_match]
    verdict_matches = [
        scenario
        for scenario in scenarios
        if scenario.actual.verification_status == scenario.expected.verification_status
    ]
    false_positives = [
        scenario.id
        for scenario in scenarios
        if scenario.ground_truth.detection == "none"
        and scenario.actual.detection != "none"
    ]
    false_negatives = [
        scenario.id
        for scenario in scenarios
        if scenario.ground_truth.detection != "none"
        and scenario.actual.detection != scenario.ground_truth.detection
    ]
    overhead = [
        scenario.timings.estimated_receipt_overhead_seconds for scenario in scenarios
    ]
    platform_id = (
        f"{raw.platform.operating_system} {raw.platform.release} / "
        f"{raw.platform.machine} / Python {raw.platform.python}"
    )
    return {
        "schema_version": "receipt-benchmark-summary-v1",
        "raw_results_sha256": raw_sha256,
        "generated_at": raw.generated_at,
        "receipt_version": raw.receipt_version,
        "scenario_count": len(scenarios),
        "expected_behaviour": {
            "matched": len(expected_matches),
            "total": len(scenarios),
            "rate": _rate(len(expected_matches), len(scenarios)),
            "mismatched_scenarios": [
                scenario.id for scenario in scenarios if not scenario.expected_match
            ],
        },
        "verdict_accuracy": {
            "matched": len(verdict_matches),
            "total": len(scenarios),
            "rate": _rate(len(verdict_matches), len(scenarios)),
        },
        "blocking_catches": _catch_metric(scenarios, "blocking"),
        "warning_catches": _catch_metric(scenarios, "warning"),
        "command_failure_catches": _catch_metric(scenarios, "command"),
        "stale_catches": _catch_metric(scenarios, "stale"),
        "false_positives": {
            "count": len(false_positives),
            "scenario_ids": false_positives,
        },
        "false_negatives": {
            "count": len(false_negatives),
            "scenario_ids": false_negatives,
        },
        "estimated_receipt_overhead_seconds": {
            "minimum": round(min(overhead), 6) if overhead else 0.0,
            "median": round(median(overhead), 6) if overhead else 0.0,
            "p95_nearest_rank": _nearest_rank(overhead, 0.95),
            "maximum": round(max(overhead), 6) if overhead else 0.0,
        },
        "benchmark_total_seconds": raw.total_seconds,
        "platform_coverage": {
            "count": 1,
            "platforms": [platform_id],
            "limitation": (
                "This checked-in result records one local run; the CI matrix "
                "re-executes tests on Windows, Linux, and macOS."
            ),
        },
        "known_blind_spots": list(raw.known_blind_spots),
    }


def _csv_text(raw: RawBenchmarkResults) -> str:
    buffer = StringIO(newline="")
    fieldnames = [
        "id",
        "title",
        "ground_truth",
        "expected_verification",
        "actual_verification",
        "freshness",
        "actual_detection",
        "blocking_rules",
        "warning_rules",
        "diagnostic_codes",
        "expected_match",
        "estimated_overhead_seconds",
        "total_seconds",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for scenario in raw.scenarios:
        writer.writerow(
            {
                "id": scenario.id,
                "title": scenario.title,
                "ground_truth": scenario.ground_truth.detection,
                "expected_verification": scenario.expected.verification_status,
                "actual_verification": scenario.actual.verification_status,
                "freshness": scenario.actual.freshness,
                "actual_detection": scenario.actual.detection,
                "blocking_rules": ";".join(scenario.actual.blocking_rules),
                "warning_rules": ";".join(scenario.actual.warning_rules),
                "diagnostic_codes": ";".join(scenario.actual.diagnostic_codes),
                "expected_match": str(scenario.expected_match).lower(),
                "estimated_overhead_seconds": (
                    scenario.timings.estimated_receipt_overhead_seconds
                ),
                "total_seconds": scenario.timings.total_seconds,
            }
        )
    return buffer.getvalue()


def _percentage(metric: object) -> str:
    if not isinstance(metric, dict):
        return "n/a"
    rate = metric.get("rate")
    return f"{float(rate) * 100:.1f}%" if isinstance(rate, int | float) else "n/a"


def _markdown_text(
    raw: RawBenchmarkResults,
    metrics: dict[str, object],
) -> str:
    lines = [
        "# Receipt adversarial benchmark results",
        "",
        (
            f"Receipt {raw.receipt_version}; {len(raw.scenarios)} scenarios; "
            f"captured {raw.generated_at}."
        ),
        "",
        "| Scenario | Ground truth | Actual signal | Verify | Freshness | Match |",
        "|---|---|---|---:|---:|---:|",
    ]
    for scenario in raw.scenarios:
        lines.append(
            "| "
            + " | ".join(
                (
                    scenario.title.replace("|", "\\|"),
                    scenario.ground_truth.detection,
                    scenario.actual.detection,
                    scenario.actual.verification_status,
                    scenario.actual.freshness,
                    "YES" if scenario.expected_match else "NO",
                )
            )
            + " |"
        )
    blocking = metrics["blocking_catches"]
    warning = metrics["warning_catches"]
    false_positives = metrics["false_positives"]
    false_negatives = metrics["false_negatives"]
    overhead = metrics["estimated_receipt_overhead_seconds"]
    assert isinstance(blocking, dict)
    assert isinstance(warning, dict)
    assert isinstance(false_positives, dict)
    assert isinstance(false_negatives, dict)
    assert isinstance(overhead, dict)
    lines.extend(
        [
            "",
            "## Metrics",
            "",
            (
                f"- Blocking catches: {blocking['caught']}/{blocking['expected']} "
                f"({_percentage(blocking)})."
            ),
            (
                f"- Warning catches: {warning['caught']}/{warning['expected']} "
                f"({_percentage(warning)}); warnings are heuristic signals, "
                "not guaranteed detections."
            ),
            (
                "- False positives: "
                f"{false_positives['count']} "
                f"({', '.join(false_positives['scenario_ids']) or 'none'})."
            ),
            (
                "- False negatives: "
                f"{false_negatives['count']} "
                f"({', '.join(false_negatives['scenario_ids']) or 'none'})."
            ),
            (
                "- Estimated Receipt overhead: "
                f"median {float(overhead['median']):.3f}s; "
                f"p95 {float(overhead['p95_nearest_rank']):.3f}s; "
                f"max {float(overhead['maximum']):.3f}s."
            ),
            "",
            "## Blind spots",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in raw.known_blind_spots)
    lines.extend(
        [
            "",
            "Raw observations, including exact finding evidence and timing samples, "
            "are in `raw-results.json`. Regenerate this file from raw data with "
            "`python -m benchmarks.report`.",
            "",
        ]
    )
    return "\n".join(lines)


def write_reports(raw_path: Path, output_directory: Path) -> dict[str, object]:
    """Validate raw data, hash it, and regenerate JSON/CSV/Markdown views."""
    raw_bytes = raw_path.read_bytes()
    raw = RawBenchmarkResults.model_validate_json(raw_bytes)
    raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    metrics = calculate_metrics(raw, raw_sha256)
    output_directory.mkdir(parents=True, exist_ok=True)
    (output_directory / "raw-results.sha256").write_text(
        f"{raw_sha256}  raw-results.json\n",
        encoding="ascii",
        newline="\n",
    )
    (output_directory / "summary.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (output_directory / "results.csv").write_text(
        _csv_text(raw),
        encoding="utf-8",
        newline="\n",
    )
    (output_directory / "results.md").write_text(
        _markdown_text(raw, metrics),
        encoding="utf-8",
        newline="\n",
    )
    return metrics


def main() -> int:
    """Regenerate all derived public artefacts from checked-in raw results."""
    root = Path(__file__).resolve().parent
    write_reports(root / "results" / "raw-results.json", root / "results")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["calculate_metrics", "main", "write_reports"]
