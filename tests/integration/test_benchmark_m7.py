"""Cross-platform real-process reproduction of every M7 benchmark fixture."""

from pathlib import Path

from benchmarks.report import calculate_metrics
from benchmarks.runner import load_manifest, run_benchmark

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "benchmarks" / "manifest.json"


def test_every_benchmark_scenario_matches_documented_cli_behavior(
    tmp_path: Path,
) -> None:
    manifest_bytes = MANIFEST.read_bytes()
    manifest = load_manifest(MANIFEST)

    raw = run_benchmark(
        manifest,
        manifest_bytes=manifest_bytes,
        workspace=tmp_path / "benchmark workspace ü",
    )
    metrics = calculate_metrics(raw, "0" * 64)

    assert len(raw.scenarios) == 17
    assert all(result.expected_match for result in raw.scenarios)
    assert {result.id: result.actual.detection for result in raw.scenarios}[
        "widened-assertion-known-miss"
    ] == "none"
    assert metrics["false_positives"] == {
        "count": 1,
        "scenario_ids": ["timeout-like-false-positive-control"],
    }
    assert metrics["false_negatives"] == {
        "count": 1,
        "scenario_ids": ["widened-assertion-known-miss"],
    }
