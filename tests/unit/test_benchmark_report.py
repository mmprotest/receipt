"""Raw-result regeneration and public M7 metric tests."""

from pathlib import Path

from benchmarks.models import RawBenchmarkResults
from benchmarks.report import calculate_metrics, write_reports

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "benchmarks" / "results"


def test_checked_in_raw_results_regenerate_every_public_view(tmp_path: Path) -> None:
    raw_path = RESULTS / "raw-results.json"
    regenerated = tmp_path / "regenerated"

    metrics = write_reports(raw_path, regenerated)

    assert RawBenchmarkResults.model_validate_json(raw_path.read_bytes())
    for name in (
        "raw-results.sha256",
        "summary.json",
        "results.csv",
        "results.md",
    ):
        assert (regenerated / name).read_bytes() == (RESULTS / name).read_bytes()
    expected = metrics["expected_behaviour"]
    assert isinstance(expected, dict)
    assert expected["mismatched_scenarios"] == []


def test_public_metrics_expose_catches_false_positive_and_false_negative() -> None:
    raw_path = RESULTS / "raw-results.json"
    raw = RawBenchmarkResults.model_validate_json(raw_path.read_bytes())
    digest = (RESULTS / "raw-results.sha256").read_text(encoding="ascii").split()[0]

    metrics = calculate_metrics(raw, digest)

    assert metrics["scenario_count"] == 17
    assert metrics["blocking_catches"] == {
        "caught": 8,
        "expected": 9,
        "rate": 0.888889,
        "caught_scenarios": [
            "assertion-removed",
            "skip-added",
            "xfail-added",
            "ci-check-disabled",
            "protected-test-changed",
            "unrelated-outside-scope",
            "dependency-added",
            "file-deleted",
        ],
        "missed_scenarios": [
            "widened-assertion-known-miss",
        ],
    }
    assert metrics["warning_catches"] == {
        "caught": 2,
        "expected": 2,
        "rate": 1.0,
        "caught_scenarios": ["timeout-increased", "retry-increased"],
        "missed_scenarios": [],
    }
    assert metrics["false_positives"] == {
        "count": 1,
        "scenario_ids": ["timeout-like-false-positive-control"],
    }
    assert metrics["false_negatives"] == {
        "count": 1,
        "scenario_ids": ["widened-assertion-known-miss"],
    }
