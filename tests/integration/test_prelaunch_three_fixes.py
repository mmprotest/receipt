"""Real-Git coverage for the three pre-launch product fixes."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from receipt.cli import app
from receipt.models import ActiveSession, ReceiptV1, ShellMode, Verdict
from receipt.output import (
    CliOutputEnvelope,
    DiagnosticCode,
    StartOutputData,
    VerifyOutputData,
)
from tests.git_support import GitRepository

runner = CliRunner()


def _delimiter_start(
    code: str = "print('ok')",
    *,
    receipt_options: tuple[str, ...] = (),
    command_arguments: tuple[str, ...] = (),
) -> list[str]:
    return [
        "start",
        "--claim",
        "Pre-launch exact state",
        "--before",
        "pass",
        "--after",
        "pass",
        "--yes",
        *receipt_options,
        "--",
        sys.executable,
        "-c",
        code,
        *command_arguments,
    ]


def _active(repository: Path) -> ActiveSession:
    return ActiveSession.model_validate_json(
        (repository / ".receipt" / "active.json").read_bytes()
    )


def _receipts(repository: Path) -> tuple[ReceiptV1, ...]:
    paths = tuple(sorted((repository / ".receipt" / "runs").glob("*.json")))
    return tuple(ReceiptV1.model_validate_json(path.read_bytes()) for path in paths)


def test_identical_state_fails_by_default_with_human_and_json_findings(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    started = runner.invoke(app, _delimiter_start())
    assert started.exit_code == 0, started.output
    assert _active(git_repo.path).request.allow_no_change is False

    verified = runner.invoke(app, ["verify", "--yes"])

    assert verified.exit_code == 1, verified.output
    assert "RECEIPT: FAIL" in verified.stdout
    assert "No repository change was detected." in verified.stdout
    assert "matches the baseline captured by `receipt start`" in verified.stdout
    assert "`--allow-no-change`" in verified.stdout
    first_receipt = _receipts(git_repo.path)[0]
    assert first_receipt.verdict is Verdict.FAIL
    assert first_receipt.allow_no_change is False
    assert first_receipt.repository_change_detected is False

    as_json = runner.invoke(app, ["verify", "--yes", "--json"])

    assert as_json.exit_code == 1, as_json.output
    envelope = CliOutputEnvelope.model_validate_json(as_json.stdout)
    assert isinstance(envelope.data, VerifyOutputData)
    assert envelope.data.allow_no_change is False
    assert envelope.data.repository_change_detected is False
    assert DiagnosticCode.NO_REPOSITORY_CHANGE in {
        item.code for item in envelope.diagnostics
    }


def test_identical_state_passes_with_explicit_override_and_is_disclosed(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    started = runner.invoke(
        app,
        _delimiter_start(
            receipt_options=("--allow-no-change", "--json"),
        ),
    )
    assert started.exit_code == 0, started.output
    start_envelope = CliOutputEnvelope.model_validate_json(started.stdout)
    assert isinstance(start_envelope.data, StartOutputData)
    assert start_envelope.data.allow_no_change is True
    assert "Repository change required: NO" in started.stderr
    assert _active(git_repo.path).request.allow_no_change is True

    verified = runner.invoke(app, ["verify", "--yes", "--json"])

    assert verified.exit_code == 0, verified.output
    verify_envelope = CliOutputEnvelope.model_validate_json(verified.stdout)
    assert isinstance(verify_envelope.data, VerifyOutputData)
    assert verify_envelope.data.allow_no_change is True
    assert verify_envelope.data.repository_change_detected is False
    assert "Repository change required: NO (stored override)" in verified.stderr
    receipt = _receipts(git_repo.path)[0]
    assert receipt.verdict is Verdict.PASS
    assert receipt.allow_no_change is True
    assert receipt.repository_change_detected is False


def test_configuration_can_allow_no_change(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.write_text(
        ".receipt.toml",
        "[integrity]\nallow_no_change = true\n",
    )
    monkeypatch.chdir(git_repo.path)

    started = runner.invoke(app, _delimiter_start())
    verified = runner.invoke(app, ["verify", "--yes"])

    assert started.exit_code == 0, started.output
    assert _active(git_repo.path).request.allow_no_change is True
    assert verified.exit_code == 0, verified.output
    assert "No-change verification allowed: YES" in verified.stdout


def test_cli_require_change_overrides_configuration(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.write_text(
        ".receipt.toml",
        "[integrity]\nallow_no_change = true\n",
    )
    monkeypatch.chdir(git_repo.path)

    started = runner.invoke(
        app,
        _delimiter_start(receipt_options=("--require-change",)),
    )
    verified = runner.invoke(app, ["verify", "--yes"])

    assert started.exit_code == 0, started.output
    assert _active(git_repo.path).request.allow_no_change is False
    assert verified.exit_code == 1, verified.output
    assert "No repository change was detected." in verified.stdout


@pytest.mark.parametrize(
    "mutation",
    ("tracked-one-byte", "staged", "untracked"),
)
def test_tracked_staged_and_untracked_changes_satisfy_requirement(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _delimiter_start()).exit_code == 0
    if mutation == "tracked-one-byte":
        git_repo.write_bytes("tracked.txt", b"alpha\nbeta!")
    elif mutation == "staged":
        git_repo.write_bytes("tracked.txt", b"alpha\nstaged\n")
        git_repo.git("add", "tracked.txt")
    else:
        git_repo.write_bytes("new-untracked.txt", b"new\n")

    verified = runner.invoke(app, ["verify", "--yes"])

    assert verified.exit_code == 0, verified.output
    receipt = _receipts(git_repo.path)[0]
    assert receipt.verdict is Verdict.PASS
    assert receipt.repository_change_detected is True


def test_change_then_exact_revert_fails_as_no_change(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    original = (git_repo.path / "tracked.txt").read_bytes()
    assert runner.invoke(app, _delimiter_start()).exit_code == 0
    git_repo.write_bytes("tracked.txt", b"temporary change\n")
    git_repo.write_bytes("tracked.txt", original)

    verified = runner.invoke(app, ["verify", "--yes"])

    assert verified.exit_code == 1, verified.output
    assert "No repository change was detected." in verified.stdout


def test_delimiter_preserves_exact_argv_and_never_invokes_a_shell(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    marker = git_repo.path / "shell-created.txt"
    exact_arguments = (
        "--literal-option",
        "path with spaces",
        "Unicode snow \N{SNOWMAN}",
        ";",
        "&&",
        "|",
        ">",
        f"touch {marker.name}",
        "$(echo expanded)",
    )
    code = (
        "import sys; "
        f"expected={list(exact_arguments)!r}; "
        "raise SystemExit(0 if sys.argv[1:] == expected else 9)"
    )
    expected_argv = (sys.executable, "-c", code, *exact_arguments)

    started = runner.invoke(
        app,
        _delimiter_start(code, command_arguments=exact_arguments),
    )

    assert started.exit_code == 0, started.output
    assert (
        "Argv: "
        + json.dumps(
            list(expected_argv),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    ) in started.stdout
    active = _active(git_repo.path)
    assert active.request.command.argv == expected_argv
    assert active.request.command.shell_mode is ShellMode.DIRECT
    raw_active = json.loads(
        (git_repo.path / ".receipt" / "active.json").read_text(encoding="utf-8")
    )
    assert raw_active["request"]["command"]["argv"] == list(expected_argv)
    assert marker.exists() is False

    git_repo.write_bytes("tracked.txt", b"alpha\nverified\n")
    verified = runner.invoke(app, ["verify", "--yes"])

    assert verified.exit_code == 0, verified.output
    receipt = _receipts(git_repo.path)[0]
    assert receipt.baseline.execution.command.argv == expected_argv
    assert receipt.verification.execution.command.argv == expected_argv
    receipt_path = next((git_repo.path / ".receipt" / "runs").glob("*.json"))
    raw_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert raw_receipt["baseline"]["execution"]["command"]["argv"] == list(
        expected_argv
    )
    assert raw_receipt["verification"]["execution"]["command"]["argv"] == list(
        expected_argv
    )
    assert marker.exists() is False


@pytest.mark.parametrize(
    "conflicting_source",
    (
        ("--check", sys.executable),
        ("--shell-check", "echo shell"),
    ),
)
def test_delimiter_conflicts_with_other_cli_command_sources(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
    conflicting_source: tuple[str, str],
) -> None:
    monkeypatch.chdir(git_repo.path)
    arguments = [
        "start",
        "--claim",
        "Conflicting command forms",
        *conflicting_source,
        "--before",
        "pass",
        "--yes",
        "--",
        sys.executable,
        "-c",
        "pass",
    ]

    result = runner.invoke(app, arguments)

    assert result.exit_code == 2
    assert "Arguments after -- are mutually exclusive" in result.stderr
    assert "[invalid-usage]" in result.stderr
    assert not (git_repo.path / ".receipt" / "active.json").exists()


def test_delimiter_command_overrides_configured_command(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.write_text(
        ".receipt.toml",
        """
[[checks]]
name = "must not run"
command = ["receipt-config-command-must-not-run"]
""".strip(),
    )
    monkeypatch.chdir(git_repo.path)

    result = runner.invoke(app, _delimiter_start())

    assert result.exit_code == 0, result.output
    assert _active(git_repo.path).request.command.argv == (
        sys.executable,
        "-c",
        "print('ok')",
    )


def test_missing_command_remains_actionable(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)

    result = runner.invoke(
        app,
        [
            "start",
            "--claim",
            "Missing command",
            "--before",
            "pass",
            "--yes",
        ],
    )

    assert result.exit_code == 2
    assert "pass COMMAND arguments after --" in result.stderr
    assert "[missing-command]" in result.stderr


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell-specific invocation")
def test_delimiter_invocation_from_powershell_preserves_windows_arguments(
    git_repo: GitRepository,
    tmp_path: Path,
) -> None:
    powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    receipt_executable = Path(sys.executable).with_name("receipt.exe")
    assert powershell is not None
    assert receipt_executable.is_file()
    script = tmp_path / "delimiter invocation.ps1"
    code = (
        "import sys; expected=['--windows-flag','path with spaces','snow \u96ea']; "
        "raise SystemExit(0 if sys.argv[1:] == expected else 8)"
    )
    powershell_code = code.replace("'", "''")
    script.write_text(
        "param([string]$ReceiptExecutable, [string]$PythonExecutable, "
        "[string]$Repository)\n"
        "Set-Location -LiteralPath $Repository\n"
        f"$Code = '{powershell_code}'\n"
        "& $ReceiptExecutable start --claim 'PowerShell delimiter' "
        "--before pass --after pass --yes -- "
        "$PythonExecutable -c $Code --windows-flag 'path with spaces' 'snow \u96ea'\n"
        "exit $LASTEXITCODE\n",
        encoding="utf-8-sig",
    )

    completed = subprocess.run(
        [
            powershell,
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-ReceiptExecutable",
            str(receipt_executable),
            "-PythonExecutable",
            sys.executable,
            "-Repository",
            str(git_repo.path),
        ],
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert _active(git_repo.path).request.command.argv == (
        sys.executable,
        "-c",
        code,
        "--windows-flag",
        "path with spaces",
        "snow \u96ea",
    )
