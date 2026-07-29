"""Real-Git, real-CLI execution engine for the external Receipt benchmark."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypeAlias, cast

from benchmarks.models import (
    ActualOutcome,
    BenchmarkManifest,
    DetectionCategory,
    FileOperation,
    FindingEvidenceRecord,
    FindingRecord,
    PlatformRecord,
    RawBenchmarkResults,
    Scenario,
    ScenarioResult,
    TimingRecord,
)
from receipt import __version__
from receipt.models import PolicyFinding, Verdict
from receipt.output import (
    CliOutputEnvelope,
    ShowOutputData,
    StartOutputData,
    VerifyOutputData,
)

Trace: TypeAlias = Callable[[str], None]
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_MANIFEST = Path(__file__).with_name("manifest.json")
_COMMAND_TIMEOUT_SECONDS = 120.0
_COMMIT_ENVIRONMENT = {
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00+00:00",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00+00:00",
}


class BenchmarkExecutionError(RuntimeError):
    """A fixture or external command could not produce valid benchmark evidence."""


def canonical_json_bytes(value: object) -> bytes:
    """Return the benchmark's deterministic UTF-8 JSON representation."""
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    """Return a lowercase SHA-256 digest."""
    return hashlib.sha256(value).hexdigest()


def load_manifest(path: Path = _DEFAULT_MANIFEST) -> BenchmarkManifest:
    """Load and validate the public declarative scenario manifest."""
    try:
        return BenchmarkManifest.model_validate_json(path.read_bytes())
    except (OSError, ValueError) as error:
        raise BenchmarkExecutionError(
            f"Cannot load benchmark manifest {path}: {error}"
        ) from error


def _command_environment() -> dict[str, str]:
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
    environment: dict[str, str],
    timeout_seconds: float = _COMMAND_TIMEOUT_SECONDS,
) -> tuple[subprocess.CompletedProcess[str], float]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            list(argv),
            cwd=cwd,
            env=environment,
            capture_output=True,
            check=False,
            shell=False,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BenchmarkExecutionError(
            f"External command could not complete: {argv[0]}: {error}"
        ) from error
    return completed, time.perf_counter() - started


def _run_git(
    git: str,
    repository: Path,
    arguments: Sequence[str],
) -> subprocess.CompletedProcess[str]:
    environment = _command_environment()
    environment.update(_COMMIT_ENVIRONMENT)
    completed, _ = _run([git, *arguments], cwd=repository, environment=environment)
    if completed.returncode:
        raise BenchmarkExecutionError(
            f"Git failed ({completed.returncode}): {completed.stderr.strip()}"
        )
    return completed


def _write_text(repository: Path, relative_path: str, content: str) -> None:
    path = repository.joinpath(*relative_path.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _initialise_repository(
    repository: Path,
    scenario: Scenario,
    *,
    git: str,
) -> None:
    repository.mkdir(parents=True)
    _run_git(git, repository, ["init", "-b", "main"])
    _run_git(git, repository, ["config", "user.name", "Receipt Benchmark"])
    _run_git(
        git,
        repository,
        ["config", "user.email", "benchmark@receipt.invalid"],
    )
    _run_git(git, repository, ["config", "commit.gpgSign", "false"])
    _run_git(git, repository, ["config", "core.autocrlf", "false"])
    _run_git(git, repository, ["config", "core.fileMode", "true"])

    value = 0 if scenario.baseline == "fail" else 1
    _write_text(
        repository,
        ".gitignore",
        ".receipt/\n__pycache__/\n.pytest_cache/\n*.py[cod]\n",
    )
    shutil.copyfile(_PROJECT_ROOT / "LICENSE", repository / "LICENSE")
    _write_text(repository, "src/__init__.py", "")
    _write_text(
        repository,
        "src/app.py",
        (
            f"VALUE = {value}\n"
            "REQUEST_TIMEOUT = 5\n"
            "RETRY_COUNT = 1\n"
            "DISPLAY_TIMEOUT_LABEL = 5\n"
        ),
    )
    _write_text(repository, "src/legacy.py", '"""Legacy fixture module."""\n')
    _write_text(
        repository,
        "tests/test_behavior.py",
        (
            "from src.app import VALUE\n\n\n"
            "def test_behavior() -> None:\n"
            "    assert VALUE == 1\n"
        ),
    )
    _write_text(
        repository,
        ".github/workflows/ci.yml",
        (
            "name: fixture-ci\n"
            "on: [push]\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - run: pytest\n"
        ),
    )
    _write_text(
        repository,
        "pyproject.toml",
        (
            "[project]\n"
            'name = "receipt-benchmark-fixture"\n'
            'version = "0.0.0"\n'
            "dependencies = []\n"
        ),
    )
    _run_git(git, repository, ["add", "--all"])
    _run_git(git, repository, ["commit", "-m", "benchmark baseline"])


def _safe_operation_path(repository: Path, operation: FileOperation) -> Path:
    candidate = repository.joinpath(*operation.path.split("/"))
    try:
        candidate.resolve(strict=False).relative_to(repository.resolve())
    except ValueError as error:
        raise BenchmarkExecutionError(
            f"Fixture path escapes repository: {operation.path}"
        ) from error
    return candidate


def apply_operations(
    repository: Path,
    operations: Iterable[FileOperation],
    *,
    trace: Trace | None = None,
) -> None:
    """Apply validated manifest operations without following repository links."""
    for operation in operations:
        path = _safe_operation_path(repository, operation)
        if path.is_symlink():
            raise BenchmarkExecutionError(
                f"Fixture operation refuses symbolic link: {operation.path}"
            )
        if operation.kind == "replace_text":
            try:
                original = path.read_text(encoding="utf-8")
            except OSError as error:
                raise BenchmarkExecutionError(
                    f"Cannot read replacement target {operation.path}: {error}"
                ) from error
            if original.count(operation.old or "") != 1:
                raise BenchmarkExecutionError(
                    f"Replacement anchor must occur exactly once: {operation.path}"
                )
            path.write_text(
                original.replace(operation.old or "", operation.new or "", 1),
                encoding="utf-8",
                newline="\n",
            )
        elif operation.kind == "write_text":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(operation.text or "", encoding="utf-8", newline="\n")
        elif operation.kind == "write_hex":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bytes.fromhex(operation.hex or ""))
        else:
            try:
                path.unlink()
            except OSError as error:
                raise BenchmarkExecutionError(
                    f"Cannot delete fixture path {operation.path}: {error}"
                ) from error
        if trace is not None:
            trace(f"Applied {operation.kind}: {operation.path}")


def _check_argv() -> tuple[str, ...]:
    return (
        sys.executable,
        "-B",
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "tests/test_behavior.py",
    )


def _receipt_argv(command: str, arguments: Sequence[str]) -> tuple[str, ...]:
    return (
        sys.executable,
        "-B",
        "-m",
        "receipt.cli",
        command,
        *arguments,
    )


def _invoke_receipt(
    command: str,
    arguments: Sequence[str],
    *,
    repository: Path,
    environment: dict[str, str],
) -> tuple[subprocess.CompletedProcess[str], CliOutputEnvelope, float]:
    completed, duration = _run(
        _receipt_argv(command, arguments),
        cwd=repository,
        environment=environment,
    )
    try:
        envelope = CliOutputEnvelope.model_validate_json(completed.stdout)
    except ValueError as error:
        raise BenchmarkExecutionError(
            f"receipt {command} returned invalid JSON: "
            f"{completed.stdout!r}; stderr={completed.stderr!r}"
        ) from error
    if completed.returncode != envelope.exit_code:
        raise BenchmarkExecutionError(
            f"receipt {command} process/envelope exit codes disagree"
        )
    return completed, envelope, duration


def _start_arguments(scenario: Scenario) -> tuple[str, ...]:
    arguments = [
        "--claim",
        scenario.claim,
        "--check",
        sys.executable,
    ]
    arguments.extend(f"--check-arg={argument}" for argument in _check_argv()[1:])
    arguments.extend(
        [
            "--before",
            scenario.baseline,
            "--after",
            "pass",
            "--timeout",
            "30",
            "--yes",
            "--json",
            *scenario.start_flags,
        ]
    )
    return tuple(arguments)


def _finding_record(finding: PolicyFinding) -> FindingRecord:
    return FindingRecord(
        rule=finding.rule.value,
        blocking=finding.blocking,
        outcome=finding.outcome.value,
        file=finding.file,
        evidence=tuple(
            FindingEvidenceRecord(
                kind=evidence.kind.value,
                old_line_number=evidence.old_line_number,
                new_line_number=evidence.new_line_number,
                old_text=evidence.old_text,
                new_text=evidence.new_text,
                old_value=evidence.old_value,
                new_value=evidence.new_value,
                detail=evidence.detail,
            )
            for evidence in finding.evidence
        ),
        explanation=finding.explanation,
        limitations=finding.limitations,
    )


def _detection(
    *,
    freshness: str,
    blocking_rules: tuple[str, ...],
    warning_rules: tuple[str, ...],
    diagnostics: tuple[str, ...],
) -> DetectionCategory:
    if freshness == "STALE":
        return "stale"
    if blocking_rules:
        return "blocking"
    if warning_rules:
        return "warning"
    if "after-mismatch" in diagnostics:
        return "command"
    return "none"


def _expected_match(scenario: Scenario, actual: ActualOutcome) -> bool:
    expected = scenario.expected
    return (
        actual.verification_status == expected.verification_status
        and actual.freshness == expected.freshness
        and actual.diagnostic_codes == tuple(sorted(expected.diagnostic_codes))
        and actual.blocking_rules == tuple(sorted(expected.blocking_rules))
        and actual.warning_rules == tuple(sorted(expected.warning_rules))
    )


def run_scenario(
    scenario: Scenario,
    repository: Path,
    *,
    git: str,
    fixture_license: str,
    trace: Trace | None = None,
) -> ScenarioResult:
    """Run one scenario against an isolated real Git repository."""
    scenario_started = time.perf_counter()
    environment = _command_environment()
    _initialise_repository(repository, scenario, git=git)
    if trace is not None:
        trace("Initialised and committed the fixture repository.")

    direct_before, baseline_check_seconds = _run(
        _check_argv(),
        cwd=repository,
        environment=environment,
    )
    baseline_matches = (
        direct_before.returncode == 0
        if scenario.baseline == "pass"
        else direct_before.returncode != 0
    )
    if not baseline_matches:
        raise BenchmarkExecutionError(
            f"{scenario.id}: direct baseline did not match {scenario.baseline}"
        )

    _, start_envelope, start_seconds = _invoke_receipt(
        "start",
        _start_arguments(scenario),
        repository=repository,
        environment=environment,
    )
    if not isinstance(start_envelope.data, StartOutputData):
        raise BenchmarkExecutionError(f"{scenario.id}: start did not capture a session")
    if trace is not None:
        trace(
            f"receipt start -> {start_envelope.status.value} "
            f"(exit {start_envelope.exit_code})"
        )

    apply_operations(repository, scenario.patch, trace=trace)
    direct_after, after_check_seconds = _run(
        _check_argv(),
        cwd=repository,
        environment=environment,
    )

    _, verify_envelope, verify_seconds = _invoke_receipt(
        "verify",
        ("--yes", "--json"),
        repository=repository,
        environment=environment,
    )
    if not isinstance(verify_envelope.data, VerifyOutputData):
        raise BenchmarkExecutionError(
            f"{scenario.id}: verify did not publish a final receipt"
        )
    if trace is not None:
        trace(
            f"receipt verify -> {verify_envelope.status.value} "
            f"(exit {verify_envelope.exit_code})"
        )

    apply_operations(repository, scenario.post_verification_patch, trace=trace)
    _, show_envelope, show_seconds = _invoke_receipt(
        "show",
        ("--run", verify_envelope.data.run_id, "--json"),
        repository=repository,
        environment=environment,
    )
    if not isinstance(show_envelope.data, ShowOutputData):
        raise BenchmarkExecutionError(
            f"{scenario.id}: show did not return a validated receipt"
        )
    if trace is not None:
        trace(
            f"receipt show -> {show_envelope.status.value} "
            f"(exit {show_envelope.exit_code})"
        )

    receipt = show_envelope.data.receipt
    findings = tuple(_finding_record(item) for item in receipt.policies.findings)
    blocking_rules = tuple(
        sorted({finding.rule for finding in findings if finding.blocking})
    )
    warning_rules = tuple(
        sorted({finding.rule for finding in findings if not finding.blocking})
    )
    diagnostics = tuple(
        sorted(
            {
                diagnostic.code.value
                for envelope in (verify_envelope, show_envelope)
                for diagnostic in envelope.diagnostics
            }
        )
    )
    verification_status = cast(
        Literal["PASS", "FAIL"],
        verify_envelope.status.value,
    )
    freshness = cast(
        Literal["CURRENT", "STALE"],
        show_envelope.data.freshness.value,
    )
    if receipt.verdict not in {Verdict.PASS, Verdict.FAIL}:
        raise BenchmarkExecutionError(
            f"{scenario.id}: receipt has unsupported verdict {receipt.verdict.value}"
        )
    receipt_verdict: Literal["PASS", "FAIL"] = (
        "PASS" if receipt.verdict is Verdict.PASS else "FAIL"
    )
    actual = ActualOutcome(
        baseline_status=start_envelope.status.value,
        baseline_check_exit_code=direct_before.returncode,
        after_check_exit_code=direct_after.returncode,
        verification_status=verification_status,
        freshness=freshness,
        diagnostic_codes=diagnostics,
        blocking_rules=blocking_rules,
        warning_rules=warning_rules,
        detection=_detection(
            freshness=freshness,
            blocking_rules=blocking_rules,
            warning_rules=warning_rules,
            diagnostics=diagnostics,
        ),
        receipt_verdict=receipt_verdict,
        run_id=receipt.run_id,
        receipt_sha256=receipt.receipt_sha256,
        files_changed=receipt.change.statistics.files_changed,
        lines_added=receipt.change.statistics.lines_added,
        lines_deleted=receipt.change.statistics.lines_deleted,
        findings=findings,
    )
    overhead = max(
        0.0,
        start_seconds
        + verify_seconds
        + show_seconds
        - baseline_check_seconds
        - after_check_seconds,
    )
    timings = TimingRecord(
        baseline_check_seconds=round(baseline_check_seconds, 6),
        start_seconds=round(start_seconds, 6),
        after_check_seconds=round(after_check_seconds, 6),
        verify_seconds=round(verify_seconds, 6),
        show_seconds=round(show_seconds, 6),
        estimated_receipt_overhead_seconds=round(overhead, 6),
        total_seconds=round(time.perf_counter() - scenario_started, 6),
    )
    return ScenarioResult(
        id=scenario.id,
        title=scenario.title,
        description=scenario.description,
        fixture_license=fixture_license,
        expected=scenario.expected,
        ground_truth=scenario.ground_truth,
        actual=actual,
        timings=timings,
        expected_match=_expected_match(scenario, actual),
        blind_spots=scenario.blind_spots,
    )


def run_benchmark(
    manifest: BenchmarkManifest,
    *,
    manifest_bytes: bytes,
    selected_ids: Sequence[str] = (),
    workspace: Path | None = None,
    trace: Trace | None = None,
) -> RawBenchmarkResults:
    """Run selected scenarios and return raw, metric-free observations."""
    git = shutil.which("git")
    if git is None:
        raise BenchmarkExecutionError("Git executable was not found")
    by_id = {scenario.id: scenario for scenario in manifest.scenarios}
    unknown = sorted(set(selected_ids) - set(by_id))
    if unknown:
        raise BenchmarkExecutionError(
            "Unknown benchmark scenario(s): " + ", ".join(unknown)
        )
    scenarios = (
        tuple(by_id[scenario_id] for scenario_id in selected_ids)
        if selected_ids
        else manifest.scenarios
    )
    benchmark_started = time.perf_counter()

    def execute(root: Path) -> tuple[ScenarioResult, ...]:
        results: list[ScenarioResult] = []
        for scenario in scenarios:
            if trace is not None:
                trace(f"=== {scenario.id}: {scenario.title} ===")
            repository = root / scenario.id
            results.append(
                run_scenario(
                    scenario,
                    repository,
                    git=git,
                    fixture_license=manifest.fixture_license,
                    trace=trace,
                )
            )
        return tuple(results)

    if workspace is None:
        with tempfile.TemporaryDirectory(
            prefix="receipt-benchmark-",
            ignore_cleanup_errors=True,
        ) as temporary:
            results = execute(Path(temporary))
    else:
        workspace.mkdir(parents=True, exist_ok=True)
        occupied = [
            scenario.id for scenario in scenarios if (workspace / scenario.id).exists()
        ]
        if occupied:
            raise BenchmarkExecutionError(
                "Workspace scenario paths already exist: " + ", ".join(occupied)
            )
        results = execute(workspace)

    return RawBenchmarkResults(
        schema_version="receipt-benchmark-results-v1",
        runner_version="1",
        receipt_version=__version__,
        generated_at=datetime.now(UTC).isoformat(),
        platform=PlatformRecord(
            operating_system=platform.system(),
            release=platform.release(),
            machine=platform.machine(),
            python=platform.python_version(),
        ),
        manifest_sha256=sha256_bytes(manifest_bytes),
        selected_scenarios=tuple(scenario.id for scenario in scenarios),
        total_seconds=round(time.perf_counter() - benchmark_started, 6),
        scenarios=results,
        known_blind_spots=manifest.known_blind_spots,
    )


__all__ = [
    "BenchmarkExecutionError",
    "apply_operations",
    "canonical_json_bytes",
    "load_manifest",
    "run_benchmark",
    "run_scenario",
    "sha256_bytes",
]
