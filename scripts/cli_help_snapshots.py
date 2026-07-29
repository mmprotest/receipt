"""Check or rewrite stable plain-text CLI help snapshots."""

from __future__ import annotations

import argparse
from pathlib import Path

from typer.testing import CliRunner

from receipt.cli import app

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DIRECTORY = PROJECT_ROOT / "tests" / "fixtures" / "cli-help"
INVOCATIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("receipt.txt", ("--help",)),
    ("start.txt", ("start", "--help")),
    ("verify.txt", ("verify", "--help")),
    ("show.txt", ("show", "--help")),
    ("clean.txt", ("clean", "--help")),
)


def render_help(arguments: tuple[str, ...]) -> str:
    """Render stable non-colour help at a fixed terminal width."""
    result = CliRunner().invoke(
        app,
        list(arguments),
        prog_name="receipt",
        color=False,
        terminal_width=100,
        env={
            "CI": "1",
            "COLUMNS": "100",
            "NO_COLOR": "1",
            "TERM": "dumb",
        },
    )
    if result.exit_code != 0:
        raise RuntimeError(f"Help invocation failed for {arguments}: {result.output}")
    return "\n".join(line.rstrip() for line in result.stdout.splitlines()) + "\n"


def sync_snapshots(*, write: bool) -> tuple[Path, ...]:
    """Return mismatched snapshot paths and optionally rewrite them."""
    mismatches: list[Path] = []
    for filename, arguments in INVOCATIONS:
        path = SNAPSHOT_DIRECTORY / filename
        expected = render_help(arguments)
        actual = path.read_text(encoding="utf-8") if path.is_file() else None
        if actual == expected:
            continue
        mismatches.append(path)
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(expected, encoding="utf-8", newline="\n")
    return tuple(mismatches)


def main(arguments: list[str] | None = None) -> int:
    """CLI used by contributors and CI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args(arguments)
    mismatches = sync_snapshots(write=options.write)
    if not mismatches:
        print("CLI help snapshots: 5/5 current.")
        return 0
    for path in mismatches:
        print(path.relative_to(PROJECT_ROOT).as_posix())
    if options.write:
        print(f"CLI help snapshots: rewrote {len(mismatches)} file(s).")
        return 0
    print("CLI help snapshots: mismatch; run with --write.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "INVOCATIONS",
    "PROJECT_ROOT",
    "SNAPSHOT_DIRECTORY",
    "main",
    "render_help",
    "sync_snapshots",
]
