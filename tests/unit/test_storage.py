"""Unit tests for safe staging, evidence verification, locks, and active writes."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

import receipt.storage as storage_module
from receipt.errors import AtomicWriteError, StorageLockError, StorageSafetyError
from receipt.hashing import calculate_active_sha256
from receipt.models import (
    ActiveSession,
    CommandExecution,
    CommandExpectation,
    CommandOutcome,
    CommandSpec,
    GitState,
    OutputEvidence,
    PolicyConfiguration,
    ShellMode,
    StartRequest,
    WorkingTreeFingerprint,
)
from receipt.storage import RepositoryStorage, generate_run_id

RUN_ID = "20260729-120000-deadbeef"
EMPTY_SHA = hashlib.sha256(b"").hexdigest()


def output(path: str, content: bytes) -> OutputEvidence:
    return OutputEvidence(
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
        bytes=len(content),
        terminal_output_truncated=False,
    )


def active_session(
    run_id: str,
    stdout: OutputEvidence,
    stderr: OutputEvidence,
    *,
    claim: str = "Fix auth",
) -> ActiveSession:
    timestamp = datetime(2026, 7, 29, 12, 0, tzinfo=UTC)
    command = CommandSpec(
        name=None,
        argv=("python", "-c", "pass"),
        shell_mode=ShellMode.DIRECT,
        shell_command=None,
        display="python -c pass",
        working_directory=".",
        timeout_seconds=10,
    )
    expectation = CommandExpectation.parse("pass")
    execution = CommandExecution(
        command=command,
        expectation=expectation,
        outcome=CommandOutcome.COMPLETED,
        started_at=timestamp,
        ended_at=timestamp,
        exit_code=0,
        expectation_met=True,
        timed_out=False,
        cancelled=False,
        launch_error=None,
        stdout=stdout,
        stderr=stderr,
    )
    fingerprint = WorkingTreeFingerprint(
        schema_version="working-tree-v1",
        algorithm="sha256",
        sha256=EMPTY_SHA,
        canonical_json="{}",
    )
    active = ActiveSession(
        schema_version="active-v1",
        tool_version="0.1.0",
        run_id=run_id,
        repository_root=".",
        started_at=timestamp,
        request=StartRequest(
            claim=claim,
            command=command,
            before=expectation,
            after=CommandExpectation.parse("pass"),
            policies=PolicyConfiguration(
                allowed_paths=(),
                forbidden_paths=(),
                max_files=None,
                tests_may_change=False,
                ci_may_change=False,
            ),
        ),
        baseline_state=GitState(
            base_commit="a" * 40,
            branch="main",
            detached_head=False,
            fingerprint_sha256=EMPTY_SHA,
            staged_diff_sha256=EMPTY_SHA,
            unstaged_diff_sha256=EMPTY_SHA,
            untracked_files=(),
        ),
        baseline_fingerprint=fingerprint,
        baseline_execution=execution,
        active_sha256="0" * 64,
    )
    return active.model_copy(update={"active_sha256": calculate_active_sha256(active)})


def commit_outputs(
    storage: RepositoryStorage,
    run_id: str,
    stdout_content: bytes = b"out",
    stderr_content: bytes = b"err",
) -> tuple[OutputEvidence, OutputEvidence]:
    staging = storage.create_staging(run_id)
    staging.baseline_stdout.write_bytes(stdout_content)
    staging.baseline_stderr.write_bytes(stderr_content)
    stdout = output(staging.baseline_stdout_reference, stdout_content)
    stderr = output(staging.baseline_stderr_reference, stderr_content)
    storage.commit_evidence(staging)
    return stdout, stderr


def test_staged_evidence_is_committed_and_reverified(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)

    stdout, stderr = commit_outputs(storage, RUN_ID)

    storage.verify_output(stdout)
    storage.verify_output(stderr)
    assert (
        repository / ".receipt" / "evidence" / RUN_ID / "baseline.stdout.txt"
    ).read_bytes() == b"out"
    assert not (repository / ".receipt" / ".staging" / RUN_ID).exists()


def test_active_write_round_trips_and_replaces_atomically(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    stdout, stderr = commit_outputs(storage, RUN_ID)
    first = active_session(RUN_ID, stdout, stderr)

    storage.write_active(first)

    assert storage.load_active() == first

    second_run = "20260729-120001-cafebabe"
    second_stdout, second_stderr = commit_outputs(storage, second_run)
    second = active_session(
        second_run,
        second_stdout,
        second_stderr,
        claim="Replacement",
    )
    storage.write_active(second)

    assert storage.load_active() == second
    assert not tuple((repository / ".receipt").glob(".active.*.tmp"))


def test_legacy_active_without_allow_no_change_loads_with_safe_default(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    stdout, stderr = commit_outputs(storage, RUN_ID)
    session = active_session(RUN_ID, stdout, stderr)
    legacy_hash = calculate_active_sha256(
        session,
        legacy_without_allow_no_change=True,
    )
    payload = session.model_dump(mode="json")
    del payload["request"]["allow_no_change"]
    payload["active_sha256"] = legacy_hash
    storage.active_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    loaded = storage.load_active()

    assert loaded.request.allow_no_change is False
    assert loaded.active_sha256 == legacy_hash


def test_start_lock_rejects_concurrent_holder(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)

    with (
        storage.start_lock(),
        pytest.raises(StorageLockError),
        RepositoryStorage(repository).start_lock(),
    ):
        pass


def test_output_tampering_blocks_active_publication(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    stdout, stderr = commit_outputs(storage, RUN_ID)
    session = active_session(RUN_ID, stdout, stderr)
    evidence_path = (
        repository / ".receipt" / "evidence" / RUN_ID / "baseline.stdout.txt"
    )
    evidence_path.write_bytes(b"tampered")

    with pytest.raises(StorageSafetyError):
        storage.write_active(session)

    assert storage.active_exists() is False


def test_oversized_replacement_preserves_existing_active(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    stdout, stderr = commit_outputs(storage, RUN_ID)
    first = active_session(RUN_ID, stdout, stderr)
    storage.write_active(first)
    original = storage.active_path.read_bytes()

    second_run = "20260729-120001-cafebabe"
    second_stdout, second_stderr = commit_outputs(storage, second_run)
    second = active_session(
        second_run,
        second_stdout,
        second_stderr,
        claim="Replacement",
    )
    monkeypatch.setattr(storage_module, "_ACTIVE_MAX_BYTES", 10)

    with pytest.raises(AtomicWriteError):
        storage.write_active(second)

    assert storage.active_path.read_bytes() == original


def test_receipt_symlink_outside_repository_is_rejected(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        os.symlink(outside, repository / ".receipt", target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Directory symlinks are unavailable: {error}")

    with pytest.raises(StorageSafetyError):
        RepositoryStorage(repository).prepare()


def test_generate_run_id_matches_active_contract() -> None:
    run_id = generate_run_id()

    assert len(run_id) == len("20260729-120000-deadbeef")
    assert run_id[8] == "-"
    assert run_id[15] == "-"
