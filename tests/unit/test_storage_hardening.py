"""M5 corruption, recovery, cleanup, and lock hardening tests."""

import json
import os
from pathlib import Path

import pytest

from receipt.errors import (
    ActiveSessionReadError,
    ReceiptReadError,
    StorageCleanupError,
    StorageSafetyError,
)
from receipt.storage import RepositoryStorage
from tests.unit.test_receipt_storage import _materialise_receipt
from tests.unit.test_storage import (
    RUN_ID,
    active_session,
    commit_outputs,
)


def _published_active(storage: RepositoryStorage, run_id: str = RUN_ID) -> None:
    stdout, stderr = commit_outputs(storage, run_id)
    storage.write_active(active_session(run_id, stdout, stderr))


def test_active_and_receipt_evidence_directories_must_be_exact(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    _published_active(storage)
    active_evidence = storage.evidence_directory / RUN_ID
    (active_evidence / "unexpected.txt").write_text("not evidence", encoding="utf-8")

    with pytest.raises(ActiveSessionReadError, match="missing or corrupted"):
        storage.load_active()

    receipt_run = "20260729-120100-cafebabe"
    receipt = _materialise_receipt(storage, receipt_run)
    storage.write_receipt(receipt)
    final_evidence = storage.evidence_directory / receipt_run
    (final_evidence / "unexpected.txt").write_text("not evidence", encoding="utf-8")

    with pytest.raises(ReceiptReadError, match="missing or corrupted"):
        storage.load_receipt(receipt_run)

    (final_evidence / "unexpected.txt").unlink()
    (final_evidence / "verification.stderr.txt").unlink()
    with pytest.raises(ReceiptReadError, match="missing or corrupted"):
        storage.load_receipt(receipt_run)


def test_inventory_exposes_corrupt_incomplete_and_unknown_state(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    commit_outputs(storage, RUN_ID)
    staging_run = "20260729-120001-cafebabe"
    storage.create_staging(staging_run)
    storage.prepare()
    active_temp = storage.receipt_directory / (
        ".active.20260729-120002-feedface.deadbeef.tmp"
    )
    active_temp.write_bytes(b"partial")
    (storage.receipt_directory / "unknown.txt").write_text("mine", encoding="utf-8")

    inventory = storage.inspect_storage()

    assert inventory.orphan_evidence_run_ids == (RUN_ID,)
    assert inventory.staging_run_ids == (staging_run,)
    assert inventory.temporary_paths == (active_temp.name,)
    assert inventory.unknown_paths == ("unknown.txt",)
    assert inventory.incomplete_count == 3


def test_operation_lock_records_metadata_and_recovers_only_when_os_lock_is_free(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    storage.prepare()
    storage.lock_path.write_text(
        json.dumps(
            {
                "schema_version": "operation-lock-v1",
                "operation": "verify",
                "pid": 999999,
                "started_at": "2026-07-29T00:00:00Z",
                "status": "held",
            }
        ),
        encoding="utf-8",
    )

    with storage.operation_lock("clean") as lock:
        assert lock.recovered_stale_lock is True
        assert lock.operation == "clean"
        assert lock.pid == os.getpid()

    released = json.loads(storage.lock_path.read_text(encoding="utf-8"))
    assert released["status"] == "released"
    assert released["operation"] == "clean"


def test_clean_all_refuses_unknown_entries_and_run_traversal(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    storage.prepare()
    unknown = storage.receipt_directory / "unknown.txt"
    unknown.write_text("preserve", encoding="utf-8")

    with pytest.raises(StorageCleanupError, match="unknown Receipt entry"):
        storage.plan_clean(scope="all")
    with pytest.raises(StorageCleanupError, match="Run ID is invalid"):
        storage.plan_clean(scope="run", run_id="../../tracked.txt")

    assert unknown.read_text(encoding="utf-8") == "preserve"


def test_clean_active_only_and_exact_run_leave_other_data_untouched(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    tracked = repository / "tracked.txt"
    tracked.write_text("repository data", encoding="utf-8")
    storage = RepositoryStorage(repository)
    _published_active(storage)
    final_run = "20260729-120100-cafebabe"
    receipt = _materialise_receipt(storage, final_run)
    storage.write_receipt(receipt)

    active_plan = storage.plan_clean(scope="active-only")
    active_result = storage.execute_clean(active_plan)

    assert active_result.files_deleted == 3
    assert storage.active_exists() is False
    assert not (storage.evidence_directory / RUN_ID).exists()
    assert storage.load_receipt(final_run) == receipt
    assert tracked.read_text(encoding="utf-8") == "repository data"

    run_plan = storage.plan_clean(scope="run", run_id=final_run)
    run_result = storage.execute_clean(run_plan)

    assert run_result.files_deleted == 7
    assert not (storage.runs_directory / f"{final_run}.json").exists()
    assert not (storage.evidence_directory / final_run).exists()
    assert tracked.read_text(encoding="utf-8") == "repository data"
    assert storage.lock_path.exists() is False


def test_interrupted_clean_retains_marker_and_retry_removes_partial_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    commit_outputs(storage, RUN_ID)
    plan = storage.plan_clean(scope="all")
    blocked = storage.evidence_directory / RUN_ID / "baseline.stdout.txt"
    original_unlink = Path.unlink

    def fail_selected(
        path: Path,
        missing_ok: bool = False,
    ) -> None:
        if path == blocked:
            raise PermissionError("simulated locked file")
        original_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", fail_selected)
    with pytest.raises(StorageCleanupError, match="recovery marker was retained"):
        storage.execute_clean(plan)

    assert storage.clean_marker_path.exists()
    assert storage.inspect_storage().interrupted_clean is True

    monkeypatch.setattr(Path, "unlink", original_unlink)
    retry = storage.plan_clean(scope="all")
    storage.execute_clean(retry)

    assert not storage.clean_marker_path.exists()
    assert not (storage.evidence_directory / RUN_ID).exists()


def test_clean_never_follows_receipt_symlink_or_junction_escape(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    protected = outside / "protected.txt"
    protected.write_text("outside", encoding="utf-8")
    storage = RepositoryStorage(repository)
    storage.prepare()
    link = storage.evidence_directory / RUN_ID
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Directory symlinks are unavailable: {error}")

    with pytest.raises(StorageSafetyError, match="symlink or reparse point"):
        storage.inspect_storage()

    assert protected.read_text(encoding="utf-8") == "outside"


@pytest.mark.skipif(os.name != "nt", reason="Windows locked-file semantics")
def test_windows_locked_file_leaves_recoverable_clean_marker(
    tmp_path: Path,
) -> None:
    import msvcrt

    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    storage.prepare()
    temporary = storage.receipt_directory / (
        ".active.20260729-120002-feedface.deadbeef.tmp"
    )
    temporary.write_bytes(b"x")
    plan = storage.plan_clean(scope="all")
    descriptor = os.open(temporary, os.O_RDWR | getattr(os, "O_BINARY", 0))
    try:
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        with pytest.raises(StorageCleanupError, match="recovery marker was retained"):
            storage.execute_clean(plan)
    finally:
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        os.close(descriptor)

    assert temporary.exists()
    assert storage.clean_marker_path.exists()
    storage.execute_clean(storage.plan_clean(scope="all"))
    assert not temporary.exists()
    assert not storage.clean_marker_path.exists()
