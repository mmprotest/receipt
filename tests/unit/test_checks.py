"""Unit tests for controlled command execution and process-tree cleanup."""

import hashlib
import sys
import threading
import time
from pathlib import Path

import pytest

import receipt.checks as checks
from receipt.checks import CommandRunResult, default_shell_executable, run_command
from receipt.models import (
    CommandExpectation,
    CommandLaunchError,
    CommandOutcome,
    CommandSpec,
    ShellMode,
)

RUN_ID = "20260729-120000-deadbeef"


def command_spec(
    argv: tuple[str, ...],
    *,
    timeout_seconds: float = 5,
) -> CommandSpec:
    return CommandSpec(
        name=None,
        argv=argv,
        shell_mode=ShellMode.DIRECT,
        shell_command=None,
        display="test command",
        working_directory=".",
        timeout_seconds=timeout_seconds,
    )


def run_in_repository(
    tmp_path: Path,
    command: CommandSpec,
    expectation: CommandExpectation,
    *,
    terminal_output_bytes: int = 8 * 1024,
    cancellation_event: threading.Event | None = None,
) -> tuple[CommandRunResult, Path, Path]:
    repository = tmp_path / "repository with spaces ü"
    stage = repository / ".receipt" / ".staging" / RUN_ID
    stage.mkdir(parents=True)
    stdout = stage / "baseline.stdout.txt"
    stderr = stage / "baseline.stderr.txt"
    result = run_command(
        command,
        expectation,
        repository,
        stdout_path=stdout,
        stderr_path=stderr,
        stdout_evidence_path=(f".receipt/evidence/{RUN_ID}/baseline.stdout.txt"),
        stderr_evidence_path=(f".receipt/evidence/{RUN_ID}/baseline.stderr.txt"),
        terminal_output_bytes=terminal_output_bytes,
        cancellation_event=cancellation_event,
    )
    return result, stdout, stderr


@pytest.mark.parametrize(
    ("expectation_text", "exit_code", "matches"),
    (
        ("pass", 0, True),
        ("pass", 1, False),
        ("fail", 9, True),
        ("fail", 0, False),
        ("exit:7", 7, True),
        ("exit:7", 8, False),
    ),
)
def test_expectation_matching(
    expectation_text: str,
    exit_code: int,
    matches: bool,
) -> None:
    expectation = CommandExpectation.parse(expectation_text)

    assert expectation.matches(exit_code) is matches
    assert expectation.describe() == expectation_text


@pytest.mark.parametrize("invalid", ("", "ok", "exit:", "exit:nope"))
def test_expectation_rejects_invalid_syntax(invalid: str) -> None:
    with pytest.raises(ValueError):
        CommandExpectation.parse(invalid)


def test_argv_mode_preserves_shell_metacharacters_as_one_argument(
    tmp_path: Path,
) -> None:
    marker = tmp_path / "must-not-exist.txt"
    literal = f"value && echo injected > {marker}"
    command = command_spec(
        (
            sys.executable,
            "-c",
            "import sys; print(sys.argv[1])",
            literal,
        )
    )

    result, stdout, _ = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("pass"),
    )

    assert result.execution.expectation_met is True
    assert stdout.read_text(encoding="utf-8").strip() == literal
    assert marker.exists() is False


def test_full_output_is_hashed_while_terminal_preview_is_bounded(
    tmp_path: Path,
) -> None:
    command = command_spec(
        (
            sys.executable,
            "-c",
            (
                "import os; "
                "os.write(1, b'A' * 10000); "
                "os.write(2, b'\\x1b[31mERR\\x1b[0m')"
            ),
        )
    )

    result, stdout, stderr = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("pass"),
        terminal_output_bytes=32,
    )

    assert stdout.read_bytes() == b"A" * 10_000
    assert stderr.read_bytes() == b"\x1b[31mERR\x1b[0m"
    assert result.stdout_preview == b"A" * 32
    assert result.execution.stdout.terminal_output_truncated is True
    assert result.execution.stdout.bytes == 10_000
    assert result.execution.stdout.sha256 == hashlib.sha256(b"A" * 10_000).hexdigest()
    assert (
        result.execution.stderr.sha256
        == hashlib.sha256(b"\x1b[31mERR\x1b[0m").hexdigest()
    )


def test_binary_output_is_preserved_exactly(tmp_path: Path) -> None:
    binary = b"\x00\xff\xfe\x80binary\n"
    command = command_spec(
        (
            sys.executable,
            "-c",
            f"import os; os.write(1, {binary!r})",
        )
    )

    result, stdout, stderr = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("pass"),
    )

    assert stdout.read_bytes() == binary
    assert stderr.read_bytes() == b""
    assert result.stdout_preview == binary
    assert result.execution.stdout.sha256 == hashlib.sha256(binary).hexdigest()


def test_missing_executable_is_a_typed_launch_error(tmp_path: Path) -> None:
    command = command_spec(("receipt-executable-that-does-not-exist-5b8f",))

    result, stdout, stderr = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("fail"),
    )

    assert result.execution.outcome is CommandOutcome.LAUNCH_ERROR
    assert result.execution.launch_error is CommandLaunchError.EXECUTABLE_NOT_FOUND
    assert result.execution.expectation_met is False
    assert stdout.read_bytes() == b""
    assert stderr.read_bytes() == b""


def test_timeout_is_typed_and_terminates_process(tmp_path: Path) -> None:
    command = command_spec(
        (sys.executable, "-c", "import time; time.sleep(60)"),
        timeout_seconds=0.15,
    )

    result, _, _ = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("fail"),
    )

    assert result.execution.outcome is CommandOutcome.TIMED_OUT
    assert result.execution.timed_out is True
    assert result.execution.expectation_met is False


def test_cancellation_event_is_typed_and_terminates_process(
    tmp_path: Path,
) -> None:
    command = command_spec(
        (sys.executable, "-c", "import time; time.sleep(60)"),
        timeout_seconds=10,
    )
    cancellation = threading.Event()
    timer = threading.Timer(0.15, cancellation.set)
    timer.start()
    try:
        result, _, _ = run_in_repository(
            tmp_path,
            command,
            CommandExpectation.parse("pass"),
            cancellation_event=cancellation,
        )
    finally:
        timer.cancel()

    assert result.execution.outcome is CommandOutcome.CANCELLED
    assert result.execution.cancelled is True


def test_keyboard_interrupt_is_recorded_as_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    command = command_spec(
        (sys.executable, "-c", "import time; time.sleep(60)"),
        timeout_seconds=10,
    )

    def interrupt_wait(*args: object, **kwargs: object) -> CommandOutcome:
        raise KeyboardInterrupt

    monkeypatch.setattr(checks, "_wait_for_process", interrupt_wait)

    result, _, _ = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("pass"),
    )

    assert result.execution.outcome is CommandOutcome.CANCELLED


def test_timeout_kills_spawned_descendant(tmp_path: Path) -> None:
    marker = tmp_path / "descendant-survived.txt"
    child_code = (
        "import pathlib,sys,time; "
        "time.sleep(0.8); "
        "pathlib.Path(sys.argv[1]).write_text('alive', encoding='utf-8')"
    )
    parent_code = (
        "import subprocess,sys,time; "
        "subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]]); "
        "time.sleep(60)"
    )
    command = command_spec(
        (
            sys.executable,
            "-c",
            parent_code,
            child_code,
            str(marker),
        ),
        timeout_seconds=0.2,
    )

    result, _, _ = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("pass"),
    )
    time.sleep(1)

    assert result.execution.outcome is CommandOutcome.TIMED_OUT
    assert marker.exists() is False


def test_explicit_shell_mode_uses_shell_syntax(tmp_path: Path) -> None:
    shell_text = "echo shell-mode"
    command = CommandSpec(
        name=None,
        argv=(),
        shell_mode=ShellMode.EXPLICIT_SHELL,
        shell_command=shell_text,
        shell_executable=default_shell_executable(),
        display=shell_text,
        working_directory=".",
        timeout_seconds=5,
    )

    result, stdout, _ = run_in_repository(
        tmp_path,
        command,
        CommandExpectation.parse("pass"),
    )

    assert result.execution.expectation_met is True
    assert b"shell-mode" in stdout.read_bytes()
