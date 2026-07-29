"""Fast contract tests for the opt-in M6 performance harness."""

from tests.performance.measure_m6 import _summary


def test_performance_summary_is_stable_and_threshold_free() -> None:
    result = _summary([0.3, 0.1, 0.2])

    assert result == {
        "iterations": 3,
        "median_seconds": 0.2,
        "minimum_seconds": 0.1,
        "maximum_seconds": 0.3,
    }
