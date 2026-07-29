"""Tests for the complete four-command Milestone 5 CLI surface."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from receipt import __version__
from receipt.cli import app

PRIMARY_COMMANDS = {"start", "verify", "show", "clean"}
runner = CliRunner()


def test_root_help_lists_exactly_four_primary_commands() -> None:
    callbacks = [command.callback for command in app.registered_commands]

    assert all(callback is not None for callback in callbacks)
    assert {
        callback.__name__ for callback in callbacks if callback is not None
    } == PRIMARY_COMMANDS

    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for command_name in PRIMARY_COMMANDS:
        assert command_name in result.stdout


def test_version_option() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"receipt {__version__}"


def test_start_help_exposes_baseline_options_without_a_new_command() -> None:
    result = runner.invoke(
        app,
        ["start", "--help"],
        color=False,
        terminal_width=100,
        env={
            "CI": "1",
            "COLUMNS": "100",
            "NO_COLOR": "1",
            "TERM": "dumb",
        },
    )

    assert result.exit_code == 0
    for option in (
        "--claim",
        "--check",
        "--check-arg",
        "--shell-check",
        "--before",
        "--after",
        "--timeout",
        "--allow-no-change",
        "--require-change",
        "--output-bytes",
        "--untracked-file",
        "--untracked-sum",
        "--evidence-limit",
        "--run-warning",
        "--yes",
        "--replace",
        "--quiet",
        "--verbose",
        "--json",
    ):
        assert option in result.stdout
    assert "COMMAND [COMMAND ARGUMENTS...]" in result.stdout
    assert "start [RECEIPT OPTIONS] [--] [COMMAND" in result.stdout


def test_verify_and_show_help_expose_only_supporting_flags() -> None:
    verify_result = runner.invoke(app, ["verify", "--help"])
    show_result = runner.invoke(app, ["show", "--help"])

    assert verify_result.exit_code == 0
    for option in ("--yes", "--quiet", "--verbose", "--json"):
        assert option in verify_result.stdout
    assert "stored check" in verify_result.stdout
    assert show_result.exit_code == 0
    for option in (
        "--run",
        "--json",
        "--markdown",
        "--verbose",
        "--compact",
        "--quiet",
        "--no-state-check",
    ):
        assert option in show_result.stdout


def test_unknown_receipt_option_before_delimiter_is_rejected() -> None:
    result = runner.invoke(
        app,
        [
            "start",
            "--claim",
            "Typo",
            "--reciept-typo",
            "--",
            "python",
            "-c",
            "pass",
        ],
    )

    assert result.exit_code == 2
    assert "No such option: --reciept-typo" in result.stderr


@pytest.mark.parametrize("command_name", ("verify", "show"))
def test_receipt_command_outside_git_fails_without_writing(
    command_name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, [command_name])

    assert result.exit_code == 2
    assert "RECEIPT: ERROR" in result.stderr
    assert not Path(".receipt").exists()


def test_clean_help_exposes_only_lifecycle_selectors() -> None:
    result = runner.invoke(app, ["clean", "--help"])

    assert result.exit_code == 0
    for option in (
        "--active-only",
        "--run",
        "--all",
        "--yes",
        "--quiet",
        "--verbose",
        "--json",
    ):
        assert option in result.stdout


def test_clean_outside_git_fails_without_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["clean"])

    assert result.exit_code == 2
    assert "ERROR" in result.stderr
    assert not Path(".receipt").exists()


def test_start_outside_git_repository_fails_without_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(outside)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    result = runner.invoke(
        app,
        [
            "start",
            "--claim",
            "Claim",
            "--check",
            "command",
            "--yes",
        ],
    )

    assert result.exit_code == 2
    assert "ERROR" in result.stderr
    assert not (outside / ".receipt").exists()
