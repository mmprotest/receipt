"""Install the wheel in a fresh environment, run the lifecycle, and uninstall."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from scripts.check_release_artifacts import release_identity

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class CleanInstallError(RuntimeError):
    """A clean-install phase failed."""


def _run(
    argv: Sequence[str],
    *,
    cwd: Path = PROJECT_ROOT,
    expected_exit_codes: tuple[int, ...] = (0,),
) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.update(
        {
            "NO_COLOR": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        }
    )
    completed = subprocess.run(
        list(argv),
        cwd=cwd,
        env=environment,
        capture_output=True,
        check=False,
        shell=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    if completed.returncode not in expected_exit_codes:
        raise CleanInstallError(
            f"command failed ({completed.returncode}): {argv!r}\n"
            f"stdout={completed.stdout}\nstderr={completed.stderr}"
        )
    return completed


def _environment_python(environment: Path) -> Path:
    if os.name == "nt":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def _environment_receipt(environment: Path) -> Path:
    if os.name == "nt":
        return environment / "Scripts" / "receipt.exe"
    return environment / "bin" / "receipt"


def _wheel(directory: Path) -> Path:
    identity = release_identity()
    matches = tuple(
        directory.glob(f"{identity.normalized_distribution}-{identity.version}-*.whl")
    )
    if len(matches) != 1:
        raise CleanInstallError(
            f"expected one release wheel in {directory}; found {len(matches)}"
        )
    return matches[0].resolve()


def run_clean_install(
    *,
    uv: Path,
    distribution_directory: Path,
    workspace: Path,
    python: str,
) -> None:
    """Create, install, exercise, clean, uninstall, and verify removal."""
    if workspace.exists():
        raise CleanInstallError(f"workspace already exists: {workspace}")
    workspace.mkdir(parents=True)
    environment = workspace / "environment"
    repository = workspace / "fixture repository ü"
    wheel = _wheel(distribution_directory)
    _run((str(uv), "venv", "--python", python, str(environment)))
    environment_python = _environment_python(environment)
    receipt = _environment_receipt(environment)
    _run(
        (
            str(uv),
            "pip",
            "install",
            "--python",
            str(environment_python),
            str(wheel),
        )
    )
    if not receipt.is_file():
        raise CleanInstallError("wheel installation did not create receipt command")
    schema_probe = (
        "from importlib.resources import files;"
        "root=files('receipt').joinpath('schemas');"
        "names=sorted(item.name for item in root.iterdir());"
        "expected=['active-v1.schema.json','cli-output-v1.schema.json',"
        "'receipt-v1.schema.json'];"
        "assert names == expected, names;"
        "print('Packaged schemas: 3/3')"
    )
    schema = _run((str(environment_python), "-I", "-c", schema_probe))
    print(schema.stdout.strip())
    lifecycle = _run(
        (
            str(environment_python),
            "-I",
            str(PROJECT_ROOT / "scripts" / "release_smoke.py"),
            "--receipt",
            str(receipt),
            "--workspace",
            str(repository),
        )
    )
    print(lifecycle.stdout.strip())
    identity = release_identity()
    _run(
        (
            str(uv),
            "pip",
            "uninstall",
            "--python",
            str(environment_python),
            identity.distribution,
        )
    )
    removed = _run(
        (str(environment_python), "-I", "-c", "import receipt"),
        expected_exit_codes=(1,),
    )
    if "ModuleNotFoundError" not in removed.stderr:
        raise CleanInstallError("uninstall failure was not ModuleNotFoundError")
    print(
        "Clean install smoke: PASS "
        f"({identity.distribution} {identity.version}; install/lifecycle/uninstall)"
    )


def main(arguments: list[str] | None = None) -> int:
    """CLI used locally and on every supported CI operating system."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=PROJECT_ROOT / "dist")
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument(
        "--uv",
        type=Path,
        default=Path(shutil.which("uv") or "uv"),
    )
    parser.add_argument("--python", default=sys.executable)
    options = parser.parse_args(arguments)
    try:
        run_clean_install(
            uv=options.uv.resolve(),
            distribution_directory=options.dist.resolve(),
            workspace=options.workspace.resolve(),
            python=options.python,
        )
    except (CleanInstallError, OSError, subprocess.TimeoutExpired) as error:
        print(f"Clean install smoke: FAIL: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "PROJECT_ROOT",
    "CleanInstallError",
    "main",
    "run_clean_install",
]
