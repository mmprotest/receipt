"""End-to-end cleanup selection, confirmation, and repository-safety tests."""

import pytest
from typer.testing import CliRunner

from receipt.cli import app
from receipt.storage import RepositoryStorage
from tests.git_support import GitRepository
from tests.unit.test_receipt_storage import _materialise_receipt
from tests.unit.test_storage import RUN_ID, active_session, commit_outputs

runner = CliRunner()


def _publish_active(storage: RepositoryStorage) -> None:
    stdout, stderr = commit_outputs(storage, RUN_ID)
    storage.write_active(active_session(RUN_ID, stdout, stderr))


def test_clean_with_no_storage_is_successful_and_creates_nothing(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)

    result = runner.invoke(app, ["clean"])

    assert result.exit_code == 0
    assert "no .receipt/ storage exists" in result.stdout
    assert not (git_repo.path / ".receipt").exists()


def test_cancelled_clean_preserves_active_session_and_evidence(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = RepositoryStorage(git_repo.path)
    _publish_active(storage)
    active_before = storage.active_path.read_bytes()
    evidence_before = tuple(
        path.read_bytes()
        for path in sorted((storage.evidence_directory / RUN_ID).iterdir())
    )
    monkeypatch.chdir(git_repo.path)

    result = runner.invoke(app, ["clean", "--active-only"], input="n\n")

    assert result.exit_code == 2
    assert "Cancelled" in result.stderr
    assert storage.active_path.read_bytes() == active_before
    assert (
        tuple(
            path.read_bytes()
            for path in sorted((storage.evidence_directory / RUN_ID).iterdir())
        )
        == evidence_before
    )
    assert not storage.clean_marker_path.exists()


def test_clean_active_and_run_scopes_are_exact(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = RepositoryStorage(git_repo.path)
    _publish_active(storage)
    final_run = "20260729-120100-cafebabe"
    receipt = _materialise_receipt(storage, final_run)
    storage.write_receipt(receipt)
    repository_file = git_repo.path / "tracked.txt"
    repository_before = repository_file.read_bytes()
    monkeypatch.chdir(git_repo.path)

    active_result = runner.invoke(app, ["clean", "--active-only", "--yes"])

    assert active_result.exit_code == 0
    assert "RECEIPT DATA: CLEANED" in active_result.stdout
    assert not storage.active_path.exists()
    assert not (storage.evidence_directory / RUN_ID).exists()
    assert storage.load_receipt(final_run) == receipt
    assert repository_file.read_bytes() == repository_before

    run_result = runner.invoke(app, ["clean", "--run", final_run, "--yes"])

    assert run_result.exit_code == 0
    assert not (storage.runs_directory / f"{final_run}.json").exists()
    assert not (storage.evidence_directory / final_run).exists()
    assert repository_file.read_bytes() == repository_before
    assert storage.lock_path.exists()


def test_default_all_refuses_unknown_data_then_all_cleans_only_known_data(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = RepositoryStorage(git_repo.path)
    _publish_active(storage)
    unknown = storage.receipt_directory / "user-note.txt"
    unknown.write_text("preserve me", encoding="utf-8")
    repository_file = git_repo.path / "tracked.txt"
    repository_before = repository_file.read_bytes()
    monkeypatch.chdir(git_repo.path)

    refused = runner.invoke(app, ["clean", "--yes"])

    assert refused.exit_code == 2
    assert "unknown Receipt entry" in refused.stderr
    assert "Unknown entries: 1" in refused.stdout
    assert unknown.read_text(encoding="utf-8") == "preserve me"
    assert storage.active_path.exists()
    assert repository_file.read_bytes() == repository_before

    unknown.unlink()
    cleaned = runner.invoke(app, ["clean", "--all", "--yes"])

    assert cleaned.exit_code == 0
    assert not storage.active_path.exists()
    assert not tuple(storage.runs_directory.iterdir())
    assert not tuple(storage.evidence_directory.iterdir())
    assert not tuple(storage.staging_directory.iterdir())
    assert storage.lock_path.exists()
    assert repository_file.read_bytes() == repository_before


def test_clean_selectors_are_mutually_exclusive(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)

    result = runner.invoke(app, ["clean", "--active-only", "--all", "--yes"])

    assert result.exit_code == 2
    assert "mutually exclusive" in result.stderr
    assert not (git_repo.path / ".receipt").exists()
