"""Fail on a small deterministic set of high-confidence secret signatures."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_BYTES = 5 * 1024 * 1024
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private-key",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----"),
    ),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    (
        "pypi-token",
        re.compile(r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "openai-token",
        re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    ),
)


def repository_files(root: Path = PROJECT_ROOT) -> tuple[Path, ...]:
    """Return tracked and non-ignored untracked files for local/CI parity."""
    completed = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace").strip())
    paths = (
        root.joinpath(*item.decode("utf-8").split("/"))
        for item in completed.stdout.split(b"\0")
        if item
    )
    return tuple(sorted(paths, key=lambda item: item.as_posix().encode("utf-8")))


def scan_file(path: Path) -> tuple[tuple[str, int], ...]:
    """Return high-confidence signature IDs and line numbers."""
    data = path.read_bytes()
    if len(data) > MAX_FILE_BYTES or b"\0" in data:
        return ()
    text = data.decode("utf-8", errors="replace")
    findings: list[tuple[str, int]] = []
    for identifier, pattern in PATTERNS:
        for match in pattern.finditer(text):
            findings.append((identifier, text.count("\n", 0, match.start()) + 1))
    return tuple(findings)


def main() -> int:
    """Scan repository content without printing matched secret material."""
    findings: list[str] = []
    files = repository_files()
    for path in files:
        relative = path.relative_to(PROJECT_ROOT).as_posix()
        for identifier, line in scan_file(path):
            findings.append(f"{relative}:{line}: {identifier}")
    if findings:
        print("Potential secrets detected (matched values are intentionally hidden):")
        for finding in findings:
            print(f"  {finding}")
        return 1
    print(f"Secret signatures: none in {len(files)} repository files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "MAX_FILE_BYTES",
    "PATTERNS",
    "PROJECT_ROOT",
    "main",
    "repository_files",
    "scan_file",
]
