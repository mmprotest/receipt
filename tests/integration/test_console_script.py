"""Installed console-script smoke tests, including Windows-sensitive paths."""

import os
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from receipt import __version__


def run_receipt(
    executable: str, *arguments: str, cwd: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [executable, *arguments],
        cwd=cwd,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        text=True,
    )


def test_distribution_metadata_matches_package_version() -> None:
    assert version("receipt-evidence") == __version__


def test_console_script_from_space_and_unicode_path(tmp_path: Path) -> None:
    executable = shutil.which("receipt")
    if executable is None:
        sibling = Path(sys.executable).with_name(
            "receipt.exe" if os.name == "nt" else "receipt"
        )
        executable = str(sibling) if sibling.is_file() else None
    assert executable is not None

    working_directory = tmp_path / "space and ünicode"
    working_directory.mkdir()

    version_result = run_receipt(executable, "--version", cwd=working_directory)
    help_result = run_receipt(executable, "--help", cwd=working_directory)

    assert version_result.returncode == 0
    assert version_result.stdout.strip() == f"receipt {__version__}"
    assert help_result.returncode == 0
    for command_name in ("start", "verify", "show", "clean"):
        assert command_name in help_result.stdout
    assert not (working_directory / ".receipt").exists()
