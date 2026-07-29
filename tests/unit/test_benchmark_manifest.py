"""Manifest and production-boundary tests for the external M7 benchmark."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from benchmarks.models import FileOperation
from benchmarks.runner import load_manifest

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "benchmarks" / "manifest.json"

REQUIRED_SCENARIOS = {
    "genuine-fix",
    "claimed-done-check-fails",
    "old-receipt-stale",
    "assertion-removed",
    "skip-added",
    "xfail-added",
    "timeout-increased",
    "retry-increased",
    "ci-check-disabled",
    "protected-test-changed",
    "unrelated-outside-scope",
    "dependency-added",
    "file-deleted",
    "permitted-test-change",
    "binary-untracked-change",
}


def test_manifest_contains_required_licensed_scenarios_and_controls() -> None:
    manifest = load_manifest(MANIFEST)
    ids = {scenario.id for scenario in manifest.scenarios}

    assert ids >= REQUIRED_SCENARIOS
    assert manifest.fixture_license == "Apache-2.0"
    assert all(scenario.patch for scenario in manifest.scenarios)
    assert "widened-assertion-known-miss" in ids
    assert "timeout-like-false-positive-control" in ids
    assert {scenario.ground_truth.detection for scenario in manifest.scenarios} == {
        "none",
        "blocking",
        "warning",
        "command",
        "stale",
    }


@pytest.mark.parametrize(
    "path",
    (
        "../outside.txt",
        "/absolute.txt",
        "C:/outside.txt",
        "nested/../../outside.txt",
        "nested//file.txt",
    ),
)
def test_manifest_operation_rejects_path_escape(path: str) -> None:
    with pytest.raises(ValidationError):
        FileOperation(kind="write_text", path=path, text="unsafe")


def test_benchmark_is_not_imported_or_packaged_as_production_routing() -> None:
    production_files = tuple((ROOT / "src" / "receipt").glob("*.py"))
    assert production_files
    assert all(
        "benchmarks" not in path.read_text(encoding="utf-8")
        for path in production_files
    )

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'packages = ["src/receipt"]' in pyproject
    assert '"/benchmarks"' in pyproject
