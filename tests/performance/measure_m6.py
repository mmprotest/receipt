"""Measure representative Receipt operations without enforcing flaky thresholds."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from receipt.checks import run_command
from receipt.git_state import inspect_working_tree
from receipt.hashing import fingerprint_working_tree
from receipt.models import CommandExpectation, CommandSpec, ShellMode
from tests.git_support import GitRepository, create_git_repository

OUTPUT_BYTES = 10 * 1024 * 1024


def _summary(samples: list[float]) -> dict[str, object]:
    return {
        "iterations": len(samples),
        "median_seconds": round(statistics.median(samples), 6),
        "minimum_seconds": round(min(samples), 6),
        "maximum_seconds": round(max(samples), 6),
    }


def _measure(iterations: int, operation: Callable[[], object]) -> dict[str, object]:
    samples: list[float] = []
    for _ in range(iterations):
        started = time.perf_counter()
        operation()
        samples.append(time.perf_counter() - started)
    return _summary(samples)


def _fingerprint(repository: GitRepository) -> str:
    snapshot = inspect_working_tree(repository.path)
    return fingerprint_working_tree(snapshot).sha256


def _prepare_modest_diff(repository: GitRepository) -> None:
    for index in range(8):
        lines = "".join(f"line {line}: changed {index}\n" for line in range(80))
        repository.write_text(f"src/module_{index}.py", lines)
    repository.write_text("tracked.txt", "alpha changed\nbeta\n")


def _prepare_many_untracked(repository: GitRepository, count: int) -> None:
    for index in range(count):
        repository.write_text(
            f"untracked/group_{index % 20}/file_{index:05d}.txt",
            f"record {index}\n",
        )


def _output_operation(repository: GitRepository) -> Callable[[], object]:
    counter = 0
    command = CommandSpec(
        name="10 MiB output capture",
        argv=(
            sys.executable,
            "-c",
            f"import sys; sys.stdout.buffer.write(b'x' * {OUTPUT_BYTES})",
        ),
        shell_mode=ShellMode.DIRECT,
        shell_command=None,
        shell_executable=None,
        display=f"{sys.executable} -c <10-MiB-output>",
        working_directory=".",
        timeout_seconds=60,
    )
    expectation = CommandExpectation.parse("pass")

    def execute() -> object:
        nonlocal counter
        run_name = f"output-{counter}"
        counter += 1
        evidence = repository.path / ".receipt" / "evidence" / run_name
        evidence.mkdir(parents=True)
        result = run_command(
            command,
            expectation,
            repository.path,
            stdout_path=evidence / "verification.stdout.txt",
            stderr_path=evidence / "verification.stderr.txt",
            stdout_evidence_path=(
                f".receipt/evidence/{run_name}/verification.stdout.txt"
            ),
            stderr_evidence_path=(
                f".receipt/evidence/{run_name}/verification.stderr.txt"
            ),
            terminal_output_bytes=8 * 1024,
        )
        if (
            not result.execution.expectation_met
            or result.execution.stdout.bytes != OUTPUT_BYTES
        ):
            raise RuntimeError("10 MiB output measurement did not capture exact bytes")
        return result.execution.stdout.sha256

    return execute


def measure(
    workspace: Path,
    *,
    iterations: int,
    untracked_files: int,
) -> dict[str, object]:
    """Run all M6 measurements in isolated real Git repositories."""
    with tempfile.TemporaryDirectory(
        prefix="receipt performance ü ",
        dir=workspace,
    ) as temporary:
        root = Path(temporary)
        clean = create_git_repository(root / "clean repository")
        modest = create_git_repository(root / "modest diff repository")
        many = create_git_repository(root / "many untracked repository")
        output = create_git_repository(root / "output repository")
        _prepare_modest_diff(modest)
        _prepare_many_untracked(many, untracked_files)

        measurements = {
            "clean_fingerprint": _measure(
                iterations,
                lambda: _fingerprint(clean),
            ),
            "many_untracked_fingerprint": _measure(
                iterations,
                lambda: _fingerprint(many),
            ),
            "modest_diff_fingerprint": _measure(
                iterations,
                lambda: _fingerprint(modest),
            ),
            "output_capture_10_mib": _measure(
                iterations,
                _output_operation(output),
            ),
        }
    return {
        "schema_version": "receipt-performance-v1",
        "environment": {
            "operating_system": platform.system(),
            "python": platform.python_version(),
            "machine": platform.machine(),
        },
        "parameters": {
            "iterations": iterations,
            "many_untracked_files": untracked_files,
            "output_bytes": OUTPUT_BYTES,
        },
        "measurements": measurements,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Measure representative Receipt M6 operations.",
    )
    parser.add_argument("--iterations", type=int, default=3)
    parser.add_argument("--untracked-files", type=int, default=500)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    arguments = parser.parse_args()
    if arguments.iterations < 1:
        parser.error("--iterations must be at least 1")
    if arguments.untracked_files < 1:
        parser.error("--untracked-files must be at least 1")
    workspace = arguments.workspace.resolve(strict=True)
    if not workspace.is_dir():
        parser.error("--workspace must be a directory")
    result = measure(
        workspace,
        iterations=arguments.iterations,
        untracked_files=arguments.untracked_files,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
