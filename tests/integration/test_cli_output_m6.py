"""Milestone 6 machine-output, quiet-mode, and portability integration tests."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from receipt.cli import app
from receipt.output import (
    CleanOutputData,
    CliOutputEnvelope,
    DiagnosticCode,
    ShowOutputData,
    StartOutputData,
    VerifyOutputData,
)
from tests.git_support import GitRepository, create_git_repository

runner = CliRunner()


def _start_json_arguments(
    *,
    claim: str = "Fix machine output ü",
    after: str = "pass",
    extra: tuple[str, ...] = (),
) -> list[str]:
    return [
        "start",
        "--claim",
        claim,
        "--check",
        sys.executable,
        "--check-arg=-c",
        "--check-arg=print('ok')",
        "--before",
        "pass",
        "--after",
        after,
        "--yes",
        "--json",
        *extra,
    ]


def _parse_envelope(output: str) -> CliOutputEnvelope:
    assert output.startswith("{")
    assert output.endswith("}\n")
    assert "\x1b" not in output
    json.loads(output)
    return CliOutputEnvelope.model_validate_json(output)


def test_all_four_commands_emit_one_uncontaminated_json_envelope(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)

    started = runner.invoke(app, _start_json_arguments())
    assert started.exit_code == 0, started.output
    start_envelope = _parse_envelope(started.stdout)
    assert isinstance(start_envelope.data, StartOutputData)
    assert start_envelope.command == "start"
    assert "Check to run" not in started.stdout
    assert "Check to run" in started.stderr
    assert any(
        ".receipt/ is not ignored" in notice for notice in start_envelope.notices
    )

    git_repo.write_text("changed.txt", "change\n")
    verified = runner.invoke(app, ["verify", "--yes", "--json"])
    assert verified.exit_code == 0, verified.output
    verify_envelope = _parse_envelope(verified.stdout)
    assert isinstance(verify_envelope.data, VerifyOutputData)
    assert verify_envelope.command == "verify"
    assert "Stored check to run" not in verified.stdout
    assert "Stored check to run" in verified.stderr

    shown = runner.invoke(app, ["show", "--json"])
    assert shown.exit_code == 0, shown.output
    show_envelope = _parse_envelope(shown.stdout)
    assert isinstance(show_envelope.data, ShowOutputData)
    assert show_envelope.command == "show"
    assert shown.stderr == ""

    cleaned = runner.invoke(
        app,
        [
            "clean",
            "--run",
            show_envelope.data.run_id,
            "--yes",
            "--json",
        ],
    )
    assert cleaned.exit_code == 0, cleaned.output
    clean_envelope = _parse_envelope(cleaned.stdout)
    assert isinstance(clean_envelope.data, CleanOutputData)
    assert clean_envelope.command == "clean"
    assert "Deletion scope" not in cleaned.stdout
    assert "Deletion scope" in cleaned.stderr


def test_json_error_is_typed_and_stdout_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(outside)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    result = runner.invoke(app, ["show", "--json"])

    assert result.exit_code == 2
    envelope = _parse_envelope(result.stdout)
    assert envelope.status == "ERROR"
    assert envelope.diagnostics[0].code is DiagnosticCode.NOT_A_REPOSITORY
    assert result.stderr == ""
    assert not (outside / ".receipt").exists()


def test_json_baseline_mismatch_and_timeout_have_stable_diagnostics(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    mismatch = runner.invoke(
        app,
        [
            "start",
            "--claim",
            "Mismatch",
            "--check",
            sys.executable,
            "--check-arg=-c",
            "--check-arg=raise SystemExit(7)",
            "--before",
            "pass",
            "--yes",
            "--json",
        ],
    )
    assert mismatch.exit_code == 1
    mismatch_envelope = _parse_envelope(mismatch.stdout)
    assert mismatch_envelope.diagnostics[0].code is DiagnosticCode.BASELINE_MISMATCH

    timeout = runner.invoke(
        app,
        [
            "start",
            "--claim",
            "Timeout",
            "--check",
            sys.executable,
            "--check-arg=-c",
            "--check-arg=import time; time.sleep(30)",
            "--before",
            "pass",
            "--timeout",
            "0.05",
            "--yes",
            "--json",
        ],
    )
    assert timeout.exit_code == 2
    timeout_envelope = _parse_envelope(timeout.stdout)
    assert timeout_envelope.diagnostics[0].code is DiagnosticCode.COMMAND_TIMEOUT
    assert not (git_repo.path / ".receipt" / "active.json").exists()


@pytest.mark.parametrize(
    ("after", "extra", "changed_path", "expected_code"),
    (
        ("exit:9", (), "changed.txt", DiagnosticCode.AFTER_MISMATCH),
        (
            "pass",
            ("--forbid-change", "blocked.txt"),
            "blocked.txt",
            DiagnosticCode.POLICY_FAILURE,
        ),
    ),
)
def test_json_verification_failures_are_typed(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
    after: str,
    extra: tuple[str, ...],
    changed_path: str,
    expected_code: DiagnosticCode,
) -> None:
    monkeypatch.chdir(git_repo.path)
    started = runner.invoke(
        app,
        _start_json_arguments(after=after, extra=extra),
    )
    assert started.exit_code == 0, started.output
    git_repo.write_text(changed_path, "changed\n")

    verified = runner.invoke(app, ["verify", "--yes", "--json"])

    assert verified.exit_code == 1, verified.output
    envelope = _parse_envelope(verified.stdout)
    assert isinstance(envelope.data, VerifyOutputData)
    assert expected_code in {item.code for item in envelope.diagnostics}


def test_json_missing_command_and_internal_error_are_fail_closed(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    missing = runner.invoke(
        app,
        ["start", "--claim", "No check", "--yes", "--json"],
    )
    assert missing.exit_code == 2
    missing_envelope = _parse_envelope(missing.stdout)
    assert missing_envelope.diagnostics[0].code is DiagnosticCode.MISSING_COMMAND

    def unexpected_failure(_: Path) -> None:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr("receipt.commands.discover_repository", unexpected_failure)
    internal = runner.invoke(app, ["show", "--json"])
    assert internal.exit_code == 2
    internal_envelope = _parse_envelope(internal.stdout)
    assert internal_envelope.diagnostics[0].code is DiagnosticCode.INTERNAL_ERROR
    assert "secret internal detail" not in internal.stdout + internal.stderr


def test_quiet_mode_keeps_only_status_on_stdout_and_neutralizes_claim(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    claim = "\x1b[31mFix ANSI injection\x1b[0m"

    started = runner.invoke(
        app,
        [
            *_start_json_arguments(claim=claim)[:-1],
            "--quiet",
        ],
    )

    assert started.exit_code == 0, started.output
    assert started.stdout == "BASELINE: CAPTURED\n"
    assert "Check to run" in started.stderr
    assert "\x1b" not in started.stdout + started.stderr

    git_repo.write_text("quiet-change.txt", "changed\n")
    verified = runner.invoke(app, ["verify", "--yes", "--quiet"])
    assert verified.exit_code == 0, verified.output
    assert verified.stdout == "RECEIPT: PASS\n"
    assert "Stored check to run" in verified.stderr

    shown = runner.invoke(app, ["show", "--quiet"])
    assert shown.exit_code == 0, shown.output
    assert shown.stdout == "RECEIPT: CURRENT\n"

    cleaned = runner.invoke(
        app,
        ["clean", "--active-only", "--yes", "--quiet"],
    )
    assert cleaned.exit_code == 0, cleaned.output
    assert cleaned.stdout == "RECEIPT DATA: CLEANED\n"
    assert "Deletion scope" in cleaned.stderr


def test_nested_invocation_without_upstream_uses_repository_root(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nested = git_repo.path / "nested path" / "子"
    nested.mkdir(parents=True)
    upstream = git_repo.git("rev-parse", "--abbrev-ref", "@{upstream}", check=False)
    assert upstream.returncode
    monkeypatch.chdir(nested)

    result = runner.invoke(app, _start_json_arguments())

    assert result.exit_code == 0, result.output
    assert (git_repo.path / ".receipt" / "active.json").is_file()
    assert not (nested / ".receipt").exists()


def test_git_worktree_is_supported_as_the_users_repository(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main = create_git_repository(tmp_path / "main repository")
    worktree = tmp_path / "linked worktree ü"
    main.git("worktree", "add", "-b", "receipt-worktree-test", str(worktree))
    monkeypatch.chdir(worktree)

    result = runner.invoke(app, _start_json_arguments())

    assert result.exit_code == 0, result.output
    envelope = _parse_envelope(result.stdout)
    assert isinstance(envelope.data, StartOutputData)
    assert (worktree / ".receipt" / "active.json").is_file()
    assert not (main.path / ".receipt").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell-specific invocation")
def test_console_script_is_callable_from_windows_powershell(tmp_path: Path) -> None:
    powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    receipt_executable = shutil.which("receipt.exe") or shutil.which("receipt")
    if receipt_executable is None:
        sibling = Path(sys.executable).with_name("receipt.exe")
        receipt_executable = str(sibling) if sibling.is_file() else None
    assert powershell is not None
    assert receipt_executable is not None
    script = tmp_path / "invoke receipt.ps1"
    script.write_text(
        "param([string]$ReceiptExecutable)\n"
        "& $ReceiptExecutable --version\n"
        "exit $LASTEXITCODE\n",
        encoding="utf-8",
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
            receipt_executable,
        ],
        capture_output=True,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip().startswith("receipt ")
