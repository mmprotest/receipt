"""Real-process tests for the three shipped M8 examples."""

import os
from pathlib import Path

from scripts.release_smoke import run_lifecycle
from scripts.run_examples import run_examples


def _receipt_console() -> Path:
    import sys

    name = "receipt.exe" if os.name == "nt" else "receipt"
    return Path(sys.executable).with_name(name)


def test_all_shipped_examples_match_captured_real_output(tmp_path: Path) -> None:
    mismatches = run_examples(
        write=False,
        workspace=tmp_path / "example repositories ü",
    )

    assert mismatches == ()


def test_release_lifecycle_reaches_stale_then_cleans_repository_data(
    tmp_path: Path,
) -> None:
    statuses = run_lifecycle(
        _receipt_console(),
        tmp_path / "release lifecycle repository ü",
    )

    assert statuses == {
        "version": "receipt 0.1.0",
        "start": "CAPTURED",
        "verify": "PASS",
        "show_current": "CURRENT",
        "show_stale": "STALE",
        "clean": "CLEANED",
    }
