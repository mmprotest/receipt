"""Tests for terminal-safe rendering of untrusted command output."""

import io
import sys

import pytest

from receipt.presentation import (
    neutralize_untrusted_text,
    output_console,
    render_status,
)


class _TtyBuffer(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_neutralize_untrusted_text_removes_ansi_and_controls() -> None:
    raw = b"\x1b[31mred\x1b[0m\x1b]0;host-secret\x07\rnext\x00" + "\u202eevil".encode()

    safe = neutralize_untrusted_text(raw)

    assert safe == "red\nnext��evil"
    assert "\x1b" not in safe
    assert "\x00" not in safe
    assert "\u202e" not in safe


@pytest.mark.parametrize("environment_name", ("NO_COLOR", "CI"))
def test_environment_disables_rich_control_sequences(
    environment_name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = _TtyBuffer()
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.setenv(environment_name, "")

    render_status(output_console(), "RECEIPT", "PASS")

    assert stream.getvalue() == "RECEIPT: PASS\n"


def test_non_tty_output_is_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("CI", raising=False)

    render_status(output_console(), "RECEIPT", "STALE")

    assert stream.getvalue() == "RECEIPT: STALE\n"
