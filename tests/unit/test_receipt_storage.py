"""Immutable receipt publication and interrupted-write tests."""

import json
import os
from pathlib import Path

import pytest

from receipt.errors import AtomicWriteError, ReceiptReadError
from receipt.hashing import calculate_receipt_sha256
from receipt.models import OutputEvidence, ReceiptV1
from receipt.storage import RepositoryStorage
from tests.unit.test_receipt_hashing import sample_receipt


def _output(path: str, content: bytes) -> OutputEvidence:
    import hashlib

    return OutputEvidence(
        path=path,
        sha256=hashlib.sha256(content).hexdigest(),
        bytes=len(content),
        terminal_output_truncated=False,
    )


def _materialise_receipt(
    storage: RepositoryStorage,
    run_id: str,
) -> ReceiptV1:
    staging = storage.create_verification_staging(run_id)
    baseline_stdout_content = b"baseline stdout\n"
    baseline_stderr_content = b"baseline stderr\n"
    verification_stdout_content = b"verification stdout\n"
    verification_stderr_content = b""
    staging.baseline_stdout.write_bytes(baseline_stdout_content)
    staging.baseline_stderr.write_bytes(baseline_stderr_content)
    staging.verification_stdout.write_bytes(verification_stdout_content)
    staging.verification_stderr.write_bytes(verification_stderr_content)
    diff = storage.write_staged_file(
        staging,
        name="diff.patch",
        content=b"",
    )
    manifest = storage.write_staged_file(
        staging,
        name="changed-files.json",
        content=b'{"files":[],"statistics":{}}\n',
    )
    storage.commit_evidence(staging)

    source = sample_receipt()
    baseline_execution = source.baseline.execution.model_copy(
        update={
            "stdout": _output(
                staging.baseline_stdout_reference,
                baseline_stdout_content,
            ),
            "stderr": _output(
                staging.baseline_stderr_reference,
                baseline_stderr_content,
            ),
        }
    )
    verification_execution = source.verification.execution.model_copy(
        update={
            "stdout": _output(
                staging.verification_stdout_reference,
                verification_stdout_content,
            ),
            "stderr": _output(
                staging.verification_stderr_reference,
                verification_stderr_content,
            ),
        }
    )
    payload = source.model_dump(mode="json")
    payload["run_id"] = run_id
    payload["baseline"]["execution"] = baseline_execution.model_dump(mode="json")
    payload["verification"]["execution"] = verification_execution.model_dump(
        mode="json"
    )
    payload["change"]["canonical_diff_sha256"] = diff.sha256
    payload["change"]["diff"] = diff.model_dump(mode="json")
    payload["change"]["changed_files"] = manifest.model_dump(mode="json")
    payload["receipt_sha256"] = "0" * 64
    receipt = ReceiptV1.model_validate(payload)
    return receipt.model_copy(
        update={"receipt_sha256": calculate_receipt_sha256(receipt)}
    )


def test_receipt_round_trip_and_existing_run_is_immutable(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    run_id = "20260729-120100-cafebabe"
    receipt = _materialise_receipt(storage, run_id)

    storage.write_receipt(receipt)

    assert storage.load_receipt(run_id) == receipt
    assert storage.load_latest_receipt() == receipt
    with pytest.raises(AtomicWriteError):
        storage.write_receipt(receipt)


def test_legacy_receipt_without_change_fields_loads_without_mutation(
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    run_id = "20260729-120100-cafebabe"
    current = _materialise_receipt(storage, run_id)
    legacy = current.model_copy(
        update={
            "allow_no_change": None,
            "repository_change_detected": None,
            "receipt_sha256": "0" * 64,
        }
    )
    legacy_hash = calculate_receipt_sha256(
        legacy,
        legacy_without_change_requirement=True,
    )
    payload = legacy.model_dump(mode="json")
    del payload["allow_no_change"]
    del payload["repository_change_detected"]
    payload["receipt_sha256"] = legacy_hash
    receipt_path = storage.runs_directory / f"{run_id}.json"
    receipt_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    original = receipt_path.read_bytes()

    loaded = storage.load_receipt(run_id)

    assert loaded.allow_no_change is None
    assert loaded.repository_change_detected is None
    assert loaded.receipt_sha256 == legacy_hash
    assert receipt_path.read_bytes() == original


def test_interrupted_final_receipt_publication_leaves_no_valid_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    run_id = "20260729-120100-cafebabe"
    receipt = _materialise_receipt(storage, run_id)
    operation = "rename" if os.name == "nt" else "link"

    def fail_publication(*_args: object, **_kwargs: object) -> None:
        raise OSError("simulated interruption")

    monkeypatch.setattr(os, operation, fail_publication)

    with pytest.raises(AtomicWriteError):
        storage.write_receipt(receipt)

    assert not (storage.runs_directory / f"{run_id}.json").exists()
    assert not tuple(storage.runs_directory.glob(".*.tmp"))


def test_corrupt_receipt_evidence_fails_closed(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    run_id = "20260729-120100-cafebabe"
    receipt = _materialise_receipt(storage, run_id)
    storage.write_receipt(receipt)
    evidence = repository.joinpath(*receipt.change.diff.path.split("/"))
    evidence.write_bytes(b"corrupt")

    with pytest.raises(ReceiptReadError):
        storage.load_receipt(run_id)


def test_receipt_json_tampering_fails_canonical_hash_check(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    storage = RepositoryStorage(repository)
    run_id = "20260729-120100-cafebabe"
    receipt = _materialise_receipt(storage, run_id)
    receipt_path = storage.write_receipt(receipt)
    payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    payload["claim"] = "tampered claim"
    receipt_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ReceiptReadError, match="integrity hash"):
        storage.load_receipt(run_id)
