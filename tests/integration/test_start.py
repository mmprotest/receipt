"""Real-Git integration tests for `receipt start` baseline capture."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from receipt.cli import app
from receipt.git_state import inspect_working_tree
from receipt.hashing import fingerprint_working_tree
from receipt.models import ActiveSession, CommandOutcome, ShellMode
from tests.git_support import GitRepository

runner = CliRunner()


def python_start_arguments(
    code: str,
    *,
    claim: str = "Fix auth ü",
    before: str = "pass",
    after: str | None = None,
    yes: bool = True,
    replace: bool = False,
    timeout: float | None = None,
    extra_arguments: tuple[str, ...] = (),
) -> list[str]:
    arguments = [
        "start",
        "--claim",
        claim,
        "--check",
        sys.executable,
        "--check-arg=-c",
        f"--check-arg={code}",
        "--before",
        before,
    ]
    if after is not None:
        arguments.extend(("--after", after))
    if timeout is not None:
        arguments.extend(("--timeout", str(timeout)))
    if yes:
        arguments.append("--yes")
    if replace:
        arguments.append("--replace")
    arguments.extend(extra_arguments)
    return arguments


def load_active(repository: Path) -> ActiveSession:
    return ActiveSession.model_validate_json(
        (repository / ".receipt" / "active.json").read_bytes()
    )


def evidence_path(repository: Path, relative: str) -> Path:
    return repository.joinpath(*relative.split("/"))


@pytest.mark.parametrize(
    ("code", "before", "expected_exit"),
    (
        ("print('baseline pass ü')", "pass", 0),
        ("import sys; print('expected failure'); sys.exit(7)", "fail", 7),
        ("import sys; sys.exit(9)", "exit:9", 9),
    ),
)
def test_start_captures_pass_fail_and_exact_exit_baselines(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
    code: str,
    before: str,
    expected_exit: int,
) -> None:
    monkeypatch.chdir(git_repo.path)
    before_fingerprint = fingerprint_working_tree(inspect_working_tree(git_repo.path))
    original_root_entries = {path.name for path in git_repo.path.iterdir()}

    result = runner.invoke(
        app,
        python_start_arguments(code, before=before),
    )

    assert result.exit_code == 0, result.output
    assert "BASELINE: CAPTURED" in result.stdout
    assert "Mode: argv (no shell)" in result.stdout
    assert "Sandboxed: NO" in result.stdout
    assert "WARNING: .receipt/ is not ignored" in result.stderr
    active = load_active(git_repo.path)
    assert active.request.claim == "Fix auth ü"
    assert active.request.command.argv == (sys.executable, "-c", code)
    assert active.request.command.shell_mode is ShellMode.DIRECT
    assert active.baseline_execution.exit_code == expected_exit
    assert active.baseline_execution.expectation_met is True
    for output in (
        active.baseline_execution.stdout,
        active.baseline_execution.stderr,
    ):
        content = evidence_path(git_repo.path, output.path).read_bytes()
        assert len(content) == output.bytes
        assert hashlib.sha256(content).hexdigest() == output.sha256
    after_fingerprint = fingerprint_working_tree(inspect_working_tree(git_repo.path))
    assert after_fingerprint.sha256 == before_fingerprint.sha256
    assert {path.name for path in git_repo.path.iterdir()} == (
        original_root_entries | {".receipt"}
    )
    assert not (git_repo.path / ".gitignore").exists()


def test_mismatched_baseline_keeps_no_active_but_retains_full_evidence(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    code = "import sys; print('mismatch output'); sys.exit(7)"

    result = runner.invoke(
        app,
        python_start_arguments(code, before="pass"),
    )

    assert result.exit_code == 1
    assert "BASELINE: NOT CAPTURED" in result.stderr
    assert "Expected pass, observed EXIT 7" in result.stderr
    assert not (git_repo.path / ".receipt" / "active.json").exists()
    evidence_runs = tuple((git_repo.path / ".receipt" / "evidence").iterdir())
    assert len(evidence_runs) == 1
    assert (evidence_runs[0] / "baseline.stdout.txt").read_text(
        encoding="utf-8"
    ) == "mismatch output\n"


def test_timeout_and_missing_executable_never_create_active_state(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)

    timeout_result = runner.invoke(
        app,
        python_start_arguments(
            "import time; time.sleep(60)",
            timeout=0.15,
        ),
    )

    assert timeout_result.exit_code == 2
    assert "[command-timeout]" in timeout_result.stderr
    assert not (git_repo.path / ".receipt" / "active.json").exists()

    missing_result = runner.invoke(
        app,
        [
            "start",
            "--claim",
            "Missing executable",
            "--check",
            "receipt-missing-executable-83f2",
            "--before",
            "fail",
            "--yes",
        ],
    )

    assert missing_result.exit_code == 2
    assert "[missing-command]" in missing_result.stderr
    assert not (git_repo.path / ".receipt" / "active.json").exists()


def test_check_that_changes_repository_cannot_publish_active_state(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    code = (
        "from pathlib import Path; "
        "Path('tracked.txt').write_text('changed by check\\n', encoding='utf-8')"
    )

    result = runner.invoke(
        app,
        python_start_arguments(code),
    )

    assert result.exit_code == 2
    assert "BASELINE: NOT CAPTURED" in result.stderr
    assert "changed while the baseline check ran" in result.stderr
    assert not (git_repo.path / ".receipt" / "active.json").exists()
    evidence_runs = tuple((git_repo.path / ".receipt" / "evidence").iterdir())
    assert len(evidence_runs) == 1
    assert (evidence_runs[0] / "baseline.stdout.txt").is_file()
    assert (evidence_runs[0] / "baseline.stderr.txt").is_file()


def test_declined_confirmation_runs_nothing(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    marker = git_repo.path / "should-not-run.txt"
    code = (
        "from pathlib import Path; "
        f"Path({str(marker)!r}).write_text('ran', encoding='utf-8')"
    )

    result = runner.invoke(
        app,
        python_start_arguments(code, yes=False),
        input="n\n",
    )

    assert result.exit_code == 2
    assert "Cancelled. No check was run." in result.stderr
    assert marker.exists() is False
    assert not (git_repo.path / ".receipt" / "active.json").exists()
    assert not tuple((git_repo.path / ".receipt" / "evidence").iterdir())


def test_active_conflict_and_safe_replacement(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    first_result = runner.invoke(
        app,
        python_start_arguments("print('first')", claim="First"),
    )
    assert first_result.exit_code == 0
    old_active_bytes = (git_repo.path / ".receipt" / "active.json").read_bytes()
    old_active = load_active(git_repo.path)
    marker = git_repo.path / "conflict-command-ran.txt"
    marker_code = (
        "from pathlib import Path; "
        f"Path({str(marker)!r}).write_text('ran', encoding='utf-8')"
    )

    conflict = runner.invoke(
        app,
        python_start_arguments(marker_code, claim="Conflict"),
    )

    assert conflict.exit_code == 2
    assert "active Receipt session already exists" in conflict.stderr
    assert marker.exists() is False
    assert (git_repo.path / ".receipt" / "active.json").read_bytes() == old_active_bytes

    failed_replacement = runner.invoke(
        app,
        python_start_arguments(
            "import sys; sys.exit(4)",
            claim="Failed replacement",
            before="pass",
            replace=True,
        ),
    )

    assert failed_replacement.exit_code == 1
    assert (git_repo.path / ".receipt" / "active.json").read_bytes() == old_active_bytes

    replacement = runner.invoke(
        app,
        python_start_arguments(
            "print('replacement')",
            claim="Replacement",
            replace=True,
        ),
    )

    assert replacement.exit_code == 0
    new_active = load_active(git_repo.path)
    assert new_active.run_id != old_active.run_id
    assert new_active.request.claim == "Replacement"
    assert (git_repo.path / ".receipt" / "evidence" / old_active.run_id).is_dir()


def test_config_precedence_is_persisted_without_running_config_command(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    git_repo.write_text(
        ".receipt.toml",
        """
claim = "Config claim"

[[checks]]
name = "must not run"
command = ["receipt-config-command-must-not-run"]
before = "fail"
after = "exit:6"
timeout_seconds = 50

[scope]
allowed = ["config/**"]
forbidden = [".github/**"]
max_files = 10

[integrity]
tests_may_change = true
ci_may_change = true

[limits]
terminal_output_bytes = 100
max_untracked_file_bytes = 2000
max_untracked_total_bytes = 3000
evidence_warning_bytes = 0
retained_run_warning = 5
""".strip(),
    )
    code = "print('cli command')"

    result = runner.invoke(
        app,
        python_start_arguments(
            code,
            claim="CLI claim",
            before="pass",
            timeout=2,
            extra_arguments=(
                "--allow-change",
                "cli/**",
                "--max-files",
                "3",
                "--no-tests-may-change",
                "--output-bytes",
                "4",
                "--untracked-sum",
                "5000",
            ),
        ),
    )

    assert result.exit_code == 0, result.output
    active = load_active(git_repo.path)
    assert active.request.claim == "CLI claim"
    assert active.request.command.argv == (sys.executable, "-c", code)
    assert active.request.command.timeout_seconds == 2
    assert active.request.after.exit_code == 6
    assert active.request.policies.allowed_paths == ("cli/**",)
    assert active.request.policies.forbidden_paths == (".github/**",)
    assert active.request.policies.max_files == 3
    assert active.request.policies.tests_may_change is False
    assert active.request.policies.ci_may_change is True
    assert active.request.limits.terminal_output_bytes == 4
    assert active.request.limits.max_untracked_file_bytes == 2000
    assert active.request.limits.max_untracked_total_bytes == 5000
    assert active.request.limits.evidence_warning_bytes == 0
    assert active.request.limits.retained_run_warning == 5
    assert active.baseline_execution.stdout.terminal_output_truncated is True
    assert "evidence set" in result.stderr


def test_explicit_shell_mode_is_recorded_exactly(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    shell_text = "echo shell-start-mode"

    result = runner.invoke(
        app,
        [
            "start",
            "--claim",
            "Shell syntax",
            "--shell-check",
            shell_text,
            "--before",
            "pass",
            "--yes",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Mode: explicit shell" in result.stdout
    active = load_active(git_repo.path)
    assert active.request.command.shell_mode is ShellMode.EXPLICIT_SHELL
    assert active.request.command.argv == ()
    assert active.request.command.shell_command == shell_text
    assert active.request.command.shell_executable is not None
    assert Path(active.request.command.shell_executable).is_absolute()
    assert active.baseline_execution.outcome is CommandOutcome.COMPLETED


def test_active_json_is_inspectable_versioned_json(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)

    result = runner.invoke(
        app,
        python_start_arguments("print('inspectable')"),
    )

    assert result.exit_code == 0
    raw = json.loads(
        (git_repo.path / ".receipt" / "active.json").read_text(encoding="utf-8")
    )
    assert raw["schema_version"] == "active-v1"
    assert raw["repository_root"] == "."
    assert raw["request"]["command"]["argv"] == [
        sys.executable,
        "-c",
        "print('inspectable')",
    ]
    serialised = json.dumps(raw)
    assert str(git_repo.path) not in serialised
    assert "environment" not in serialised.lower()
