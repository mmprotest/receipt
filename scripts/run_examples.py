"""Run and verify the three shipped example repositories."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_ROOT = PROJECT_ROOT / "examples"
_COMMIT_ENVIRONMENT = {
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+00:00",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+00:00",
}


class ExampleError(RuntimeError):
    """A shipped example did not reproduce its documented output."""


@dataclass(frozen=True)
class ExampleSpec:
    """One shipped example's exact lifecycle."""

    identifier: str
    claim: str
    check_path: str
    before: str
    start_flags: tuple[str, ...]
    verify_status: str
    finding_rule: str | None = None
    stale_script: str | None = None


EXAMPLES: tuple[ExampleSpec, ...] = (
    ExampleSpec(
        identifier="bug-fix",
        claim="Fix expired token refresh",
        check_path="check.py",
        before="fail",
        start_flags=(),
        verify_status="PASS",
    ),
    ExampleSpec(
        identifier="test-greenwashing",
        claim="Fix behavior without weakening its test",
        check_path="tests/test_auth.py",
        before="fail",
        start_flags=("--tests-may-change",),
        verify_status="FAIL",
        finding_rule="removed-assertion-like-calls",
    ),
    ExampleSpec(
        identifier="stale-receipt",
        claim="Record a valid state change",
        check_path="check.py",
        before="pass",
        start_flags=(),
        verify_status="PASS",
        stale_script="alter_one_byte.py",
    ),
)


def _environment() -> dict[str, str]:
    environment = os.environ.copy()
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
        raise ExampleError(
            f"command failed ({completed.returncode}): {argv!r}\n"
            f"stdout={completed.stdout}\nstderr={completed.stderr}"
        )
    return completed


def _git(git: str, repository: Path, *arguments: str) -> None:
    environment = _environment()
    environment.update(_COMMIT_ENVIRONMENT)
    _run((git, *arguments), cwd=repository, environment=environment)


def _console_receipt() -> Path:
    name = "receipt.exe" if os.name == "nt" else "receipt"
    candidate = Path(sys.executable).with_name(name)
    if not candidate.is_file():
        found = shutil.which("receipt")
        if found is None:
            raise ExampleError("receipt console command was not found")
        return Path(found)
    return candidate


def _invoke_receipt(
    receipt: Path,
    repository: Path,
    command: str,
    arguments: tuple[str, ...],
    *,
    expected_exit_codes: tuple[int, ...] = (0,),
) -> dict[str, object]:
    completed = _run(
        (str(receipt), command, "--json", *arguments),
        cwd=repository,
        expected_exit_codes=expected_exit_codes,
    )
    try:
        envelope = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise ExampleError(f"receipt {command} emitted invalid JSON") from error
    if (
        not isinstance(envelope, dict)
        or envelope.get("exit_code") != completed.returncode
    ):
        raise ExampleError(f"receipt {command} envelope/process disagreement")
    return envelope


def _status(envelope: dict[str, object]) -> str:
    status = envelope.get("status")
    if not isinstance(status, str):
        raise ExampleError("Receipt envelope has no status")
    return status


def _verification_result(envelope: dict[str, object]) -> str:
    data = envelope.get("data")
    if not isinstance(data, dict):
        raise ExampleError("verify envelope has no data")
    result = data.get("verification_result")
    if not isinstance(result, str):
        raise ExampleError("verify envelope has no verification result")
    return result


def _receipt_findings(envelope: dict[str, object]) -> tuple[tuple[str, str], ...]:
    data = envelope.get("data")
    if not isinstance(data, dict):
        raise ExampleError("show envelope has no data")
    receipt = data.get("receipt")
    if not isinstance(receipt, dict):
        raise ExampleError("show envelope has no receipt")
    policies = receipt.get("policies")
    if not isinstance(policies, dict):
        raise ExampleError("receipt has no policies")
    findings = policies.get("findings")
    if not isinstance(findings, list):
        raise ExampleError("receipt has no findings")
    values: list[tuple[str, str]] = []
    for finding in findings:
        if not isinstance(finding, dict):
            raise ExampleError("receipt finding is malformed")
        rule = finding.get("rule")
        path = finding.get("file")
        if isinstance(rule, str) and isinstance(path, str):
            values.append((rule, path))
    return tuple(values)


def _initialise_example(spec: ExampleSpec, repository: Path, git: str) -> None:
    source = EXAMPLES_ROOT / spec.identifier / "fixture"
    shutil.copytree(source, repository)
    _git(git, repository, "init", "-b", "main")
    _git(git, repository, "config", "user.name", "Receipt Example")
    _git(
        git,
        repository,
        "config",
        "user.email",
        "example@receipt.invalid",
    )
    _git(git, repository, "config", "commit.gpgSign", "false")
    _git(git, repository, "config", "core.autocrlf", "false")
    _git(git, repository, "add", "--all")
    _git(git, repository, "commit", "-m", f"{spec.identifier} baseline")


def run_example(
    spec: ExampleSpec,
    repository: Path,
    *,
    receipt: Path,
) -> str:
    """Run one example and return its stable observed transcript."""
    git = shutil.which("git")
    if git is None:
        raise ExampleError("Git executable was not found")
    _initialise_example(spec, repository, git)
    start_arguments = (
        "--claim",
        spec.claim,
        "--before",
        spec.before,
        "--after",
        "pass",
        "--yes",
        *spec.start_flags,
        "--",
        sys.executable,
        "-B",
        spec.check_path,
    )
    start = _invoke_receipt(receipt, repository, "start", start_arguments)
    patch = _run(
        (sys.executable, "-B", "apply_change.py"),
        cwd=repository,
    ).stdout.strip()
    verify_exit_codes = (0,) if spec.verify_status == "PASS" else (1,)
    verify = _invoke_receipt(
        receipt,
        repository,
        "verify",
        ("--yes",),
        expected_exit_codes=verify_exit_codes,
    )
    if spec.finding_rule is not None and _verification_result(verify) != "EXIT 0":
        raise ExampleError(
            "greenwashing fixture did not make the declared command pass"
        )
    show = _invoke_receipt(receipt, repository, "show", ())
    transcript = [
        (
            "$ receipt start "
            f'--claim "{spec.claim}" --before {spec.before} '
            "--after pass --yes"
            + (" " + " ".join(spec.start_flags) if spec.start_flags else "")
            + f" -- python -B {spec.check_path}"
        ),
        f"BASELINE: {_status(start)}",
        "$ python -B apply_change.py",
        patch,
        "$ receipt verify --yes",
        f"RECEIPT: {_status(verify)}",
    ]
    findings = _receipt_findings(show)
    if spec.finding_rule is not None:
        matching = tuple(
            (rule, path) for rule, path in findings if rule == spec.finding_rule
        )
        if len(matching) != 1:
            raise ExampleError(
                f"expected one {spec.finding_rule} finding; got {findings}"
            )
        transcript.append(f"FINDING: blocking {matching[0][0]} {matching[0][1]}")
    transcript.extend(
        [
            "$ receipt show",
            f"RECEIPT: {_status(show)}",
        ]
    )
    if spec.stale_script is not None:
        altered = _run(
            (sys.executable, "-B", spec.stale_script),
            cwd=repository,
        ).stdout.strip()
        stale = _invoke_receipt(
            receipt,
            repository,
            "show",
            (),
            expected_exit_codes=(3,),
        )
        transcript.extend(
            [
                f"$ python -B {spec.stale_script}",
                altered,
                "$ receipt show",
                f"RECEIPT: {_status(stale)}",
            ]
        )
    clean = _invoke_receipt(
        receipt,
        repository,
        "clean",
        ("--all", "--yes"),
    )
    transcript.extend(
        [
            "$ receipt clean --all --yes",
            f"RECEIPT DATA: {_status(clean)}",
            "",
        ]
    )
    return "\n".join(transcript)


def run_examples(
    *,
    selected_ids: tuple[str, ...] = (),
    write: bool,
    workspace: Path | None = None,
) -> tuple[str, ...]:
    """Run selected examples and check or update their expected transcripts."""
    by_id = {spec.identifier: spec for spec in EXAMPLES}
    unknown = sorted(set(selected_ids) - set(by_id))
    if unknown:
        raise ExampleError("unknown example(s): " + ", ".join(unknown))
    selected = (
        tuple(by_id[identifier] for identifier in selected_ids)
        if selected_ids
        else EXAMPLES
    )
    receipt = _console_receipt()
    mismatches: list[str] = []

    def execute(root: Path) -> None:
        for spec in selected:
            transcript = run_example(
                spec,
                root / spec.identifier,
                receipt=receipt,
            )
            expected_path = EXAMPLES_ROOT / spec.identifier / "expected-output.txt"
            expected = (
                expected_path.read_text(encoding="utf-8")
                if expected_path.is_file()
                else None
            )
            if expected == transcript:
                continue
            mismatches.append(spec.identifier)
            if write:
                expected_path.write_text(
                    transcript,
                    encoding="utf-8",
                    newline="\n",
                )

    if workspace is None:
        with tempfile.TemporaryDirectory(
            prefix="receipt-examples-",
            ignore_cleanup_errors=True,
        ) as temporary:
            execute(Path(temporary))
    else:
        if workspace.exists():
            raise ExampleError(f"workspace already exists: {workspace}")
        workspace.mkdir(parents=True)
        execute(workspace)
    return tuple(mismatches)


def main(arguments: list[str] | None = None) -> int:
    """CLI used by docs contributors, tests, and release validation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", action="append", default=[])
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--workspace", type=Path)
    options = parser.parse_args(arguments)
    try:
        mismatches = run_examples(
            selected_ids=tuple(options.scenario),
            write=options.write,
            workspace=options.workspace,
        )
    except (ExampleError, OSError, subprocess.TimeoutExpired) as error:
        print(f"Examples: FAIL: {error}")
        return 1
    if mismatches and not options.write:
        print("Examples: output mismatch: " + ", ".join(mismatches))
        return 1
    if mismatches:
        print("Examples: captured real output: " + ", ".join(mismatches))
    else:
        print(f"Examples: {len(options.scenario) or len(EXAMPLES)}/3 current.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "EXAMPLES",
    "EXAMPLES_ROOT",
    "PROJECT_ROOT",
    "ExampleError",
    "ExampleSpec",
    "main",
    "run_example",
    "run_examples",
]
