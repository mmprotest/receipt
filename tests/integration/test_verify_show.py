"""Real-Git verification, immutable receipt, and freshness integration tests."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from receipt.cli import app
from receipt.hashing import calculate_receipt_sha256
from receipt.models import ActiveSession, ReceiptV1, Verdict
from receipt.output import CliOutputEnvelope, ShowOutputData
from receipt.storage import RepositoryStorage
from tests.git_support import GitRepository
from tests.unit.test_storage import RUN_ID, active_session, commit_outputs

runner = CliRunner()


def _start_arguments(
    code: str,
    *,
    before: str = "pass",
    after: str = "pass",
    extra: tuple[str, ...] = (),
) -> list[str]:
    return [
        "start",
        "--claim",
        "Fix exact state ü",
        "--check",
        sys.executable,
        "--check-arg=-c",
        f"--check-arg={code}",
        "--before",
        before,
        "--after",
        after,
        "--yes",
        *extra,
    ]


def _receipt_runs(repository: Path) -> tuple[Path, ...]:
    runs = repository / ".receipt" / "runs"
    return tuple(sorted(runs.glob("*.json"))) if runs.exists() else ()


def _load_only_receipt(repository: Path) -> ReceiptV1:
    runs = _receipt_runs(repository)
    assert len(runs) == 1
    return ReceiptV1.model_validate_json(runs[0].read_bytes())


@pytest.mark.parametrize("command", (("verify", "--yes"), ("show",)))
def test_missing_state_fails_without_creating_receipt_storage(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
    command: tuple[str, ...],
) -> None:
    monkeypatch.chdir(git_repo.path)

    result = runner.invoke(app, list(command))

    assert result.exit_code == 2
    assert "RECEIPT: ERROR" in result.stderr
    assert not (git_repo.path / ".receipt").exists()


def test_fail_to_pass_receipt_is_current_then_stale_then_current(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    code = (
        "from pathlib import Path; import sys; "
        "sys.exit(0 if Path('fixed.txt').exists() else 7)"
    )
    started = runner.invoke(
        app,
        _start_arguments(code, before="fail", after="pass"),
    )
    assert started.exit_code == 0, started.output
    active_bytes = (git_repo.path / ".receipt" / "active.json").read_bytes()

    git_repo.write_text("fixed.txt", "fixed\n")
    verified = runner.invoke(app, ["verify", "--yes"])

    assert verified.exit_code == 0, verified.output
    assert "RECEIPT: PASS" in verified.stdout
    receipt = _load_only_receipt(git_repo.path)
    assert receipt.verdict is Verdict.PASS
    assert receipt.baseline.execution.exit_code == 7
    assert receipt.verification.execution.exit_code == 0
    assert receipt.verification.execution.command == receipt.baseline.execution.command
    assert receipt.receipt_sha256 == calculate_receipt_sha256(receipt)
    assert (git_repo.path / ".receipt" / "active.json").read_bytes() == active_bytes
    evidence = git_repo.path.joinpath(*receipt.change.diff.path.split("/"))
    manifest = git_repo.path.joinpath(*receipt.change.changed_files.path.split("/"))
    assert (
        hashlib.sha256(evidence.read_bytes()).hexdigest() == receipt.change.diff.sha256
    )
    assert (
        hashlib.sha256(manifest.read_bytes()).hexdigest()
        == receipt.change.changed_files.sha256
    )

    current = runner.invoke(app, ["show"])
    assert current.exit_code == 0, current.output
    assert "RECEIPT: CURRENT" in current.stdout

    git_repo.write_text("fixed.txt", "fixed!\n")
    stale = runner.invoke(app, ["show"])
    assert stale.exit_code == 3
    assert "RECEIPT: STALE" in stale.stdout
    stale_json = runner.invoke(app, ["show", "--json"])
    assert stale_json.exit_code == 3
    stale_envelope = CliOutputEnvelope.model_validate_json(stale_json.stdout)
    assert isinstance(stale_envelope.data, ShowOutputData)
    assert stale_envelope.data.receipt == receipt
    assert stale_envelope.status == "STALE"

    git_repo.write_text("fixed.txt", "fixed\n")
    restored = runner.invoke(app, ["show", "--verbose"])
    assert restored.exit_code == 0, restored.output
    assert "RECEIPT: CURRENT" in restored.stdout
    assert "fixed.txt (added)" in restored.stdout

    git_repo.write_bytes("extra.bin", b"\x00")
    untracked_stale = runner.invoke(app, ["show"])
    assert untracked_stale.exit_code == 3


def test_show_json_markdown_run_selection_and_dangerous_opt_out(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    assert (
        runner.invoke(
            app,
            _start_arguments("print('ok')"),
        ).exit_code
        == 0
    )
    git_repo.write_text("tracked.txt", "changed\n")
    assert runner.invoke(app, ["verify", "--yes"]).exit_code == 0
    receipt = _load_only_receipt(git_repo.path)

    as_json = runner.invoke(app, ["show", "--run", receipt.run_id, "--json"])
    assert as_json.exit_code == 0, as_json.output
    show_envelope = CliOutputEnvelope.model_validate_json(as_json.stdout)
    assert isinstance(show_envelope.data, ShowOutputData)
    assert show_envelope.data.receipt == receipt

    markdown = runner.invoke(
        app,
        ["show", "--run", receipt.run_id, "--markdown", "--verbose"],
    )
    assert markdown.exit_code == 0
    assert "# Receipt: CURRENT" in markdown.stdout
    assert "## Changed files" in markdown.stdout

    git_repo.write_text("tracked.txt", "different\n")
    unchecked = runner.invoke(app, ["show", "--no-state-check"])
    assert unchecked.exit_code == 0
    assert "RECEIPT: NOT CHECKED" in unchecked.stdout
    assert "DANGEROUS" in unchecked.stderr


@pytest.mark.parametrize(
    ("after", "expected_exit", "expected_verdict"),
    (("pass", 0, Verdict.PASS), ("exit:9", 1, Verdict.FAIL)),
)
def test_pass_to_pass_and_after_mismatch(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
    after: str,
    expected_exit: int,
    expected_verdict: Verdict,
) -> None:
    monkeypatch.chdir(git_repo.path)
    started = runner.invoke(
        app,
        _start_arguments("print('always pass')", after=after),
    )
    assert started.exit_code == 0
    git_repo.write_text("tracked.txt", "updated\n")

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == expected_exit, result.output
    assert _load_only_receipt(git_repo.path).verdict is expected_verdict


def test_active_command_tampering_fails_closed_before_execution(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    marker = git_repo.path / "tampered-command-ran.txt"
    assert runner.invoke(app, _start_arguments("print('baseline')")).exit_code == 0
    active_path = git_repo.path / ".receipt" / "active.json"
    raw = json.loads(active_path.read_text(encoding="utf-8"))
    tampered_argv = [
        sys.executable,
        "-c",
        f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')",
    ]
    raw["request"]["command"]["argv"] = tampered_argv
    raw["baseline_execution"]["command"]["argv"] = tampered_argv
    active_path.write_text(json.dumps(raw), encoding="utf-8")

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 2
    assert "integrity hash does not match" in result.stderr
    assert marker.exists() is False
    assert not _receipt_runs(git_repo.path)


def test_check_that_changes_repository_cannot_publish_final_receipt(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    code = (
        "from pathlib import Path; "
        "path = Path('verification-count.txt'); "
        "path.write_text(str(int(path.read_text()) + 1) if path.exists() else '1')"
    )
    assert runner.invoke(app, _start_arguments(code)).exit_code == 2
    # Baseline mutation is already blocked, so use a state-dependent command.
    code = (
        "from pathlib import Path; "
        "marker = Path('enable-mutation.txt'); "
        "target = Path('mutated-by-verify.txt'); "
        "target.write_text('changed') if marker.exists() else None"
    )
    assert runner.invoke(app, _start_arguments(code)).exit_code == 0
    git_repo.write_text("enable-mutation.txt", "yes\n")

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 2
    assert "changed while the verification check ran" in result.stderr
    assert not _receipt_runs(git_repo.path)
    evidence_runs = tuple((git_repo.path / ".receipt" / "evidence").iterdir())
    assert len(evidence_runs) == 3


def test_evidence_corruption_returns_error(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start_arguments("print('ok')")).exit_code == 0
    git_repo.write_text("tracked.txt", "changed\n")
    assert runner.invoke(app, ["verify", "--yes"]).exit_code == 0
    receipt = _load_only_receipt(git_repo.path)
    path = git_repo.path.joinpath(*receipt.change.diff.path.split("/"))
    path.write_bytes(b"corrupt")

    shown = runner.invoke(app, ["show"])

    assert shown.exit_code == 2
    assert "evidence is missing or corrupted" in shown.stderr


def test_allow_forbid_and_max_file_policies_produce_fail_receipt(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    started = runner.invoke(
        app,
        _start_arguments(
            "print('ok')",
            extra=(
                "--allow-change",
                "src/**",
                "--forbid-change",
                "src/blocked/**",
                "--max-files",
                "1",
            ),
        ),
    )
    assert started.exit_code == 0
    git_repo.write_text("src/blocked/one.py", "one\n")
    git_repo.write_text("src/two.py", "two\n")

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 1, result.output
    receipt = _load_only_receipt(git_repo.path)
    assert receipt.verdict is Verdict.FAIL
    rules = {finding.rule.value for finding in receipt.policies.findings}
    assert rules == {"forbidden-paths", "maximum-files"}


def test_configured_deletion_blocking(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.write_text(
        ".receipt.toml",
        """
claim = "Block deletion"

[[checks]]
command = ["python", "-c", "print('ok')"]
before = "pass"
after = "pass"

[integrity]
block_deleted_files = true
""".strip(),
    )
    git_repo.commit_all("configure receipt")
    monkeypatch.chdir(git_repo.path)
    started = runner.invoke(
        app,
        [
            "start",
            "--check",
            sys.executable,
            "--check-arg=-c",
            "--check-arg=print('ok')",
            "--yes",
        ],
    )
    assert started.exit_code == 0, started.output
    (git_repo.path / "tracked.txt").unlink()

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 1
    receipt = _load_only_receipt(git_repo.path)
    assert receipt.policies.configuration.block_deleted_files is True
    assert {finding.rule.value for finding in receipt.policies.findings} == {
        "deleted-files"
    }


def test_detached_head_and_repeated_verification_keep_receipts_immutable(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.git("checkout", "--detach")
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start_arguments("print('ok')")).exit_code == 0
    active = ActiveSession.model_validate_json(
        (git_repo.path / ".receipt" / "active.json").read_bytes()
    )
    assert active.baseline_state.detached_head is True
    git_repo.write_text("tracked.txt", "detached\n")

    first = runner.invoke(app, ["verify", "--yes"])
    assert first.exit_code == 0, first.output
    first_path = _receipt_runs(git_repo.path)[0]
    first_bytes = first_path.read_bytes()
    second = runner.invoke(app, ["verify", "--yes"])

    assert second.exit_code == 0, second.output
    assert len(_receipt_runs(git_repo.path)) == 2
    assert first_path.read_bytes() == first_bytes
    assert (git_repo.path / ".receipt" / "active.json").is_file()
    receipts = [
        ReceiptV1.model_validate_json(path.read_bytes())
        for path in _receipt_runs(git_repo.path)
    ]
    latest = max(receipts, key=lambda item: (item.completed_at, item.run_id))
    shown = runner.invoke(app, ["show"])
    assert shown.exit_code == 0
    assert f"Run: {latest.run_id}" in shown.stdout


def test_committed_change_remains_in_manifest_when_worktree_is_clean(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start_arguments("print('ok')")).exit_code == 0
    git_repo.write_text("tracked.txt", "committed change\n")
    git_repo.git("add", "tracked.txt")
    git_repo.git("commit", "-m", "change after baseline")
    changed_commit = git_repo.git("rev-parse", "HEAD").stdout.decode().strip()

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 0, result.output
    receipt = _load_only_receipt(git_repo.path)
    assert receipt.verification.state.base_commit == changed_commit
    assert [(item.path, item.status.value) for item in receipt.change.files] == [
        ("tracked.txt", "modified")
    ]


def test_rename_paths_and_modes_are_recorded_in_final_manifest(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start_arguments("print('ok')")).exit_code == 0
    git_repo.git("mv", "tracked.txt", "renamed ü.txt")

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 0, result.output
    receipt = _load_only_receipt(git_repo.path)
    assert len(receipt.change.files) == 1
    changed = receipt.change.files[0]
    assert changed.path == "renamed ü.txt"
    assert changed.previous_path == "tracked.txt"
    assert changed.status.value == "renamed"
    assert changed.old_mode == "100644"
    assert changed.new_mode == "100644"


def test_concurrent_verify_is_rejected_before_the_stored_check_runs(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = RepositoryStorage(git_repo.path)
    stdout, stderr = commit_outputs(storage, RUN_ID)
    storage.write_active(active_session(RUN_ID, stdout, stderr))
    monkeypatch.chdir(git_repo.path)

    with storage.operation_lock("verify"):
        result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 2
    assert "Another Receipt operation is already running" in result.stderr
    assert not tuple(storage.runs_directory.glob("*.json"))


def test_retained_run_limit_warns_without_auto_deleting(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    start_result = runner.invoke(
        app,
        _start_arguments(
            "print('ok')",
            extra=("--run-warning", "1", "--allow-no-change"),
        ),
    )
    assert start_result.exit_code == 0

    verify_result = runner.invoke(app, ["verify", "--yes"])

    assert verify_result.exit_code == 0
    assert "1 final receipts are retained" in verify_result.stderr
    receipts = _receipt_runs(git_repo.path)
    assert len(receipts) == 1
    receipt = ReceiptV1.model_validate_json(receipts[0].read_bytes())
    assert receipt.limits.retained_run_warning == 1
