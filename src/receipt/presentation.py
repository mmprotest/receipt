"""Bounded, control-neutral presentation of commands and captured output."""

import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import TextIO

from rich.console import Console
from rich.text import Text

from receipt.checks import CommandRunResult
from receipt.models import (
    CommandExpectation,
    CommandOutcome,
    CommandSpec,
    ShellMode,
    StartRequest,
)
from receipt.output import (
    CliCommand,
    CliOutputEnvelope,
    Diagnostic,
    output_json,
)

_CSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OSC_ESCAPE = re.compile(r"\x1b\].*?(?:\x07|\x1b\\)", re.DOTALL)
_SINGLE_ESCAPE = re.compile(r"\x1b(?:[@-_]|.)")


def _plain_terminal_output(stream: TextIO) -> bool:
    """Return whether Rich styling should be disabled for this stream."""
    return (
        "NO_COLOR" in os.environ
        or "CI" in os.environ
        or os.environ.get("TERM", "").lower() == "dumb"
        or not stream.isatty()
    )


def _console(stream: TextIO) -> Console:
    plain = _plain_terminal_output(stream)
    return Console(
        file=stream,
        force_terminal=False if plain else None,
        color_system=None if plain else "auto",
        highlight=False,
        markup=False,
        soft_wrap=True,
    )


def output_console() -> Console:
    """Create a Rich console bound to the current stdout."""
    return _console(sys.stdout)


def error_console() -> Console:
    """Create a Rich console bound to the current stderr."""
    return _console(sys.stderr)


@dataclass
class CommandOutput:
    """One command's human/machine presentation state."""

    command: CliCommand
    quiet: bool = False
    verbose: bool = False
    json_output: bool = False
    console: Console = field(default_factory=output_console)
    errors: Console = field(default_factory=error_console)
    notices: list[str] = field(default_factory=list)

    @property
    def preview_console(self) -> Console:
        """Keep compact stdout clean while preserving mandatory safety previews."""
        return self.errors if self.json_output or self.quiet else self.console

    def notice(self, message: str) -> None:
        """Record a notice and render it only in human non-quiet modes."""
        safe = neutralize_untrusted_text(message).replace("\n", r"\n")
        self.notices.append(safe)
        if not self.json_output and not self.quiet:
            self.errors.print(Text(f"WARNING: {safe}", style="yellow"))

    def emit(self, envelope: CliOutputEnvelope) -> None:
        """Emit exactly one deterministic JSON document on stdout."""
        self.console.file.write(output_json(envelope))
        self.console.file.flush()

    def diagnostic(self, value: Diagnostic, *, heading: str = "RECEIPT: ERROR") -> None:
        """Render one structured diagnostic safely for a human."""
        self.errors.print(Text(heading, style="bold red"))
        message = neutralize_untrusted_text(value.message).replace("\n", r"\n")
        action = neutralize_untrusted_text(value.action).replace("\n", r"\n")
        self.errors.print(Text(f"[{value.code.value}] {message}"))
        self.errors.print(Text(f"Next: {action}", style="bold"))


def render_heading(console: Console, value: str) -> None:
    """Render a compact section heading."""
    console.print(Text(value, style="bold"))


def render_status(console: Console, label: str, status: str) -> None:
    """Render a verdict/status line with TTY-aware Rich styling."""
    style = {
        "CAPTURED": "bold green",
        "PASS": "bold green",
        "CURRENT": "bold green",
        "CLEANED": "bold green",
        "FAIL": "bold red",
        "STALE": "bold yellow",
        "ERROR": "bold red",
        "NOT CAPTURED": "bold red",
    }.get(status, "bold")
    console.print(Text(f"{label}: {status}", style=style))


def neutralize_untrusted_text(value: bytes | str) -> str:
    """Decode output and remove terminal controls, ANSI escapes, and bidi controls."""
    text = (
        value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    )
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _OSC_ESCAPE.sub("", text)
    text = _CSI_ESCAPE.sub("", text)
    text = _SINGLE_ESCAPE.sub("", text)
    safe: list[str] = []
    for character in text:
        if character in {"\n", "\t"}:
            safe.append(character)
            continue
        category = unicodedata.category(character)
        if category in {"Cc", "Cf", "Cs"}:
            safe.append("�")
        else:
            safe.append(character)
    return "".join(safe)


def render_start_preview(console: Console, request: StartRequest) -> None:
    """Display an exact, unambiguous command declaration before execution."""
    render_heading(console, "Check to run")
    if request.command.shell_mode is ShellMode.DIRECT:
        console.print(Text("  Mode: argv (no shell)"))
        console.print(
            Text(
                "  Argv: "
                + json.dumps(
                    list(request.command.argv),
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )
        )
    else:
        console.print(Text("  Mode: explicit shell"))
        console.print(Text(f"  Shell executable: {request.command.shell_executable}"))
        console.print(
            Text(
                "  Shell text: "
                + json.dumps(
                    request.command.shell_command,
                    ensure_ascii=False,
                )
            )
        )
    console.print(Text("  Working directory: ."))
    console.print(Text(f"  Timeout: {request.command.timeout_seconds:g} seconds"))
    console.print(Text(f"  Expected before: {request.before.describe()}"))
    console.print(Text(f"  Expected after: {request.after.describe()}"))
    console.print(
        Text(
            "  Repository change required: "
            + ("NO (--allow-no-change)" if request.allow_no_change else "YES")
        )
    )
    console.print(Text("  Sandboxed: NO"))


def render_verification_preview(
    console: Console,
    command: CommandSpec,
    expectation: CommandExpectation,
    *,
    allow_no_change: bool,
) -> None:
    """Display the exact stored command before verification execution."""
    render_heading(console, "Stored check to run")
    if command.shell_mode is ShellMode.DIRECT:
        console.print(Text("  Mode: argv (no shell)"))
        console.print(
            Text(
                "  Argv: "
                + json.dumps(
                    list(command.argv),
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )
        )
    else:
        console.print(Text("  Mode: explicit shell"))
        console.print(Text(f"  Shell executable: {command.shell_executable}"))
        console.print(
            Text(
                "  Shell text: " + json.dumps(command.shell_command, ensure_ascii=False)
            )
        )
    console.print(Text("  Working directory: ."))
    console.print(Text(f"  Timeout: {command.timeout_seconds:g} seconds"))
    console.print(Text(f"  Expected after: {expectation.describe()}"))
    console.print(
        Text(
            "  Repository change required: "
            + ("NO (stored override)" if allow_no_change else "YES")
        )
    )
    console.print(Text("  Command source: stored active session"))
    console.print(Text("  Sandboxed: NO"))


def render_captured_output(console: Console, result: CommandRunResult) -> None:
    """Render only bounded, neutralised previews while retaining complete files."""
    for label, preview, evidence in (
        ("stdout", result.stdout_preview, result.execution.stdout),
        ("stderr", result.stderr_preview, result.execution.stderr),
    ):
        if not preview and evidence.bytes == 0:
            continue
        console.print(Text(f"{label} (bounded preview)"))
        safe = neutralize_untrusted_text(preview)
        if safe:
            console.print(Text(safe.rstrip("\n")))
        if evidence.terminal_output_truncated:
            console.print(
                Text(
                    f"  [... truncated in terminal; full {evidence.bytes} bytes "
                    "saved locally ...]"
                )
            )


def observed_result_text(result: CommandRunResult) -> str:
    """Return conservative result text without turning failures into verdicts."""
    execution = result.execution
    if execution.outcome is CommandOutcome.TIMED_OUT:
        return "TIMEOUT"
    if execution.outcome is CommandOutcome.CANCELLED:
        return "CANCELLED"
    if execution.outcome is CommandOutcome.LAUNCH_ERROR:
        return (
            execution.launch_error.value.upper().replace("-", "_")
            if execution.launch_error is not None
            else "LAUNCH_ERROR"
        )
    return f"EXIT {execution.exit_code}"


__all__ = [
    "CommandOutput",
    "error_console",
    "neutralize_untrusted_text",
    "observed_result_text",
    "output_console",
    "render_captured_output",
    "render_heading",
    "render_start_preview",
    "render_status",
    "render_verification_preview",
]
