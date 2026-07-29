"""Exercise the complete Receipt lifecycle with an installed console command."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

_COMMIT_ENVIRONMENT = {
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+00:00",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+00:00",
}


class SmokeError(RuntimeError):
    """The installed package did not complete the expected lifecycle."""


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.update(
        {
            "CI": "1",
            "NO_COLOR": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        }
    )
    return environment


def _run(
    argv: Sequence[str],
    *,
    cwd: Path,
    expected_exit_codes: tuple[int, ...] = (0,),
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        list(argv),
        cwd=cwd,
        env=environment or _environment(),
        capture_output=True,
        check=False,
        shell=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if completed.returncode not in expected_exit_codes:
        raise SmokeError(
            f"command failed ({completed.returncode}): {argv!r}\n"
            f"stdout={completed.stdout}\nstderr={completed.stderr}"
        )
    return completed


def _git(
    executable: str,
    repository: Path,
    *arguments: str,
) -> subprocess.CompletedProcess[str]:
    environment = _environment()
    environment.update(_COMMIT_ENVIRONMENT)
    return _run(
        (executable, *arguments),
        cwd=repository,
        environment=environment,
    )


def _json_command(
    receipt: Path,
    repository: Path,
    command: str,
    arguments: tuple[str, ...],
    *,
    expected_exit_codes: tuple[int, ...] = (0,),
) -> dict[str, object]:
    completed = _run(
        (str(receipt), command, *arguments, "--json"),
        cwd=repository,
        expected_exit_codes=expected_exit_codes,
    )
    try:
        value = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise SmokeError(
            f"receipt {command} emitted invalid JSON: {completed.stdout!r}"
        ) from error
    if not isinstance(value, dict) or value.get("exit_code") != completed.returncode:
        raise SmokeError(f"receipt {command} envelope/process disagreement")
    return value


def _status(envelope: dict[str, object]) -> str:
    value = envelope.get("status")
    if not isinstance(value, str):
        raise SmokeError("Receipt output has no string status")
    return value


def _initialise_fixture(repository: Path, git: str) -> None:
    repository.mkdir(parents=True)
    _git(git, repository, "init", "-b", "main")
    _git(git, repository, "config", "user.name", "Receipt Release Smoke")
    _git(
        git,
        repository,
        "config",
        "user.email",
        "release-smoke@receipt.invalid",
    )
    _git(git, repository, "config", "commit.gpgSign", "false")
    _git(git, repository, "config", "core.autocrlf", "false")
    (repository / ".gitignore").write_text(
        ".receipt/\n__pycache__/\n*.py[cod]\n",
        encoding="utf-8",
        newline="\n",
    )
    (repository / "app.txt").write_text(
        "broken\n",
        encoding="utf-8",
        newline="\n",
    )
    (repository / "check.py").write_text(
        (
            "from pathlib import Path\n\n"
            "state = Path('app.txt').read_text(encoding='utf-8')\n"
            "raise SystemExit(0 if state == 'fixed\\n' else 1)\n"
        ),
        encoding="utf-8",
        newline="\n",
    )
    _git(git, repository, "add", "--all")
    _git(git, repository, "commit", "-m", "release smoke baseline")


def run_lifecycle(receipt: Path, repository: Path) -> dict[str, str]:
    """Run install-independent lifecycle assertions in one fresh repository."""
    git = shutil.which("git")
    if git is None:
        raise SmokeError("Git executable was not found")
    _initialise_fixture(repository, git)
    version = _run((str(receipt), "--version"), cwd=repository).stdout.strip()
    start = _json_command(
        receipt,
        repository,
        "start",
        (
            "--claim",
            "Fix release smoke fixture",
            "--check",
            sys.executable,
            "--check-arg=-B",
            "--check-arg=check.py",
            "--before",
            "fail",
            "--after",
            "pass",
            "--yes",
        ),
    )
    (repository / "app.txt").write_text(
        "fixed\n",
        encoding="utf-8",
        newline="\n",
    )
    verify = _json_command(
        receipt,
        repository,
        "verify",
        ("--yes",),
    )
    current = _json_command(receipt, repository, "show", ())
    (repository / "app.txt").write_text(
        "fixed!\n",
        encoding="utf-8",
        newline="\n",
    )
    stale = _json_command(
        receipt,
        repository,
        "show",
        (),
        expected_exit_codes=(3,),
    )
    clean = _json_command(
        receipt,
        repository,
        "clean",
        ("--all", "--yes"),
    )
    statuses = {
        "version": version,
        "start": _status(start),
        "verify": _status(verify),
        "show_current": _status(current),
        "show_stale": _status(stale),
        "clean": _status(clean),
    }
    expected = {
        "start": "CAPTURED",
        "verify": "PASS",
        "show_current": "CURRENT",
        "show_stale": "STALE",
        "clean": "CLEANED",
    }
    for key, value in expected.items():
        if statuses[key] != value:
            raise SmokeError(
                f"unexpected {key} status: {statuses[key]!r}, expected {value!r}"
            )
    if (repository / ".receipt" / "active.json").exists():
        raise SmokeError("clean left active.json behind")
    if tuple((repository / ".receipt" / "runs").glob("*.json")):
        raise SmokeError("clean left immutable runs behind")
    if (repository / "app.txt").read_text(encoding="utf-8") != "fixed!\n":
        raise SmokeError("clean modified repository content")
    return statuses


def _default_receipt() -> Path:
    name = "receipt.exe" if os.name == "nt" else "receipt"
    candidate = Path(sys.executable).with_name(name)
    if not candidate.is_file():
        raise SmokeError(f"installed console command not found: {candidate}")
    return candidate


def main(arguments: list[str] | None = None) -> int:
    """Run the lifecycle in a supplied or temporary workspace."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--workspace", type=Path)
    options = parser.parse_args(arguments)
    receipt = (options.receipt or _default_receipt()).resolve()
    try:
        if options.workspace is None:
            with tempfile.TemporaryDirectory(
                prefix="receipt-release-smoke-",
                ignore_cleanup_errors=True,
            ) as temporary:
                statuses = run_lifecycle(receipt, Path(temporary) / "repository")
        else:
            repository = options.workspace.resolve()
            if repository.exists():
                raise SmokeError(f"workspace already exists: {repository}")
            statuses = run_lifecycle(receipt, repository)
    except (OSError, SmokeError, subprocess.TimeoutExpired) as error:
        print(f"Release lifecycle smoke: FAIL: {error}")
        return 1
    print(
        json.dumps(
            {"result": "PASS", **statuses},
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["SmokeError", "main", "run_lifecycle"]
