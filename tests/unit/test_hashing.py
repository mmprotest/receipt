"""Golden and invariant tests for working-tree fingerprint v1."""

import json
from pathlib import Path

import pytest

from receipt.errors import FingerprintInputError
from receipt.hashing import fingerprint_working_tree, sha256_bytes
from receipt.models import (
    ChangedFile,
    ChangeStatistics,
    ChangeStatus,
    GitStatus,
    RepositoryIdentity,
    TrackedDiff,
    TrackedDiffKind,
    UntrackedFileKind,
    UntrackedFileRecord,
    WorkingTreeSnapshot,
)

PROJECT_ROOT = Path(__file__).parents[2]
GOLDEN_PATH = PROJECT_ROOT / "tests" / "fixtures" / "fingerprint-v1.json"
BASE_SHA = "a" * 40
EMPTY_SHA256 = sha256_bytes(b"")


def make_diff(kind: TrackedDiffKind, patch: bytes) -> TrackedDiff:
    return TrackedDiff(
        kind=kind,
        patch=patch,
        sha256=sha256_bytes(patch),
        byte_count=len(patch),
    )


def make_snapshot(
    root: Path,
    *,
    statuses: tuple[GitStatus, ...] = (),
    untracked_files: tuple[UntrackedFileRecord, ...] = (),
    staged_patch: bytes = b"staged\n",
    unstaged_patch: bytes = b"",
) -> WorkingTreeSnapshot:
    return WorkingTreeSnapshot(
        identity=RepositoryIdentity(
            repository_root=root,
            head_sha=BASE_SHA,
            branch="main",
            detached_head=False,
        ),
        statuses=statuses,
        staged_diff=make_diff(TrackedDiffKind.STAGED, staged_patch),
        unstaged_diff=make_diff(TrackedDiffKind.UNSTAGED, unstaged_patch),
        untracked_files=untracked_files,
        changed_files=(),
        statistics=ChangeStatistics(
            files_changed=0,
            lines_added=0,
            lines_deleted=0,
            binary_files=0,
            staged_files=0,
            unstaged_files=0,
            untracked_files=0,
            deleted_files=0,
            renamed_files=0,
            copied_files=0,
            mode_changed_files=0,
        ),
    )


def make_untracked_status(path: str) -> GitStatus:
    return GitStatus(
        path=path,
        previous_path=None,
        index_status=None,
        worktree_status=None,
        untracked=True,
        submodule=None,
        head_mode=None,
        index_mode=None,
        worktree_mode=None,
        head_oid=None,
        index_oid=None,
        rename_score=None,
        conflict_modes=None,
        conflict_oids=None,
    )


def make_untracked_record(path: str, content: bytes) -> UntrackedFileRecord:
    return UntrackedFileRecord(
        path=path,
        kind=UntrackedFileKind.REGULAR,
        content_sha256=sha256_bytes(content),
        size_bytes=len(content),
        mode="100644",
        line_count=1,
        content=content,
    )


def test_fingerprint_matches_golden_canonical_fixture(tmp_path: Path) -> None:
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))

    fingerprint = fingerprint_working_tree(make_snapshot(tmp_path))

    assert fingerprint.canonical_json == golden["canonical_json"]
    assert fingerprint.sha256 == golden["sha256"]


def test_fingerprint_excludes_absolute_root_branch_and_time(tmp_path: Path) -> None:
    first = make_snapshot(tmp_path / "first")
    second = make_snapshot(tmp_path / "entirely different", staged_patch=b"staged\n")
    second = second.model_copy(
        update={
            "identity": second.identity.model_copy(
                update={"branch": "other-branch", "detached_head": True}
            )
        }
    )

    first_fingerprint = fingerprint_working_tree(first)
    second_fingerprint = fingerprint_working_tree(second)

    assert first_fingerprint.sha256 == second_fingerprint.sha256
    assert str(tmp_path) not in first_fingerprint.canonical_json
    assert "main" not in first_fingerprint.canonical_json
    assert "time" not in first_fingerprint.canonical_json


def test_fingerprint_sorts_status_and_untracked_records(tmp_path: Path) -> None:
    first_status = make_untracked_status("a.txt")
    second_status = make_untracked_status("z.txt")
    first_record = make_untracked_record("a.txt", b"a")
    second_record = make_untracked_record("z.txt", b"z")

    forward = make_snapshot(
        tmp_path,
        statuses=(first_status, second_status),
        untracked_files=(first_record, second_record),
    )
    reverse = make_snapshot(
        tmp_path,
        statuses=(second_status, first_status),
        untracked_files=(second_record, first_record),
    )

    assert (
        fingerprint_working_tree(forward).sha256
        == fingerprint_working_tree(reverse).sha256
    )


def test_one_byte_untracked_change_changes_fingerprint(tmp_path: Path) -> None:
    path = "one-byte.txt"
    status = make_untracked_status(path)
    before = make_snapshot(
        tmp_path,
        statuses=(status,),
        untracked_files=(make_untracked_record(path, b"a"),),
    )
    after = make_snapshot(
        tmp_path,
        statuses=(status,),
        untracked_files=(make_untracked_record(path, b"b"),),
    )

    assert (
        fingerprint_working_tree(before).sha256
        != fingerprint_working_tree(after).sha256
    )


def test_status_modes_and_rename_are_bound(tmp_path: Path) -> None:
    base_status = GitStatus(
        path="new.txt",
        previous_path="old.txt",
        index_status=ChangeStatus.RENAMED,
        worktree_status=None,
        untracked=False,
        submodule="N...",
        head_mode="100644",
        index_mode="100644",
        worktree_mode="100644",
        head_oid="b" * 40,
        index_oid="b" * 40,
        rename_score=100,
        conflict_modes=None,
        conflict_oids=None,
    )
    renamed = make_snapshot(tmp_path, statuses=(base_status,))
    mode_changed = make_snapshot(
        tmp_path,
        statuses=(base_status.model_copy(update={"index_mode": "100755"}),),
    )

    assert (
        fingerprint_working_tree(renamed).sha256
        != fingerprint_working_tree(mode_changed).sha256
    )


def test_fingerprint_rejects_inconsistent_patch_digest(tmp_path: Path) -> None:
    snapshot = make_snapshot(tmp_path)
    broken_diff = snapshot.staged_diff.model_copy(update={"sha256": EMPTY_SHA256})

    with pytest.raises(FingerprintInputError):
        fingerprint_working_tree(
            snapshot.model_copy(update={"staged_diff": broken_diff})
        )


def test_fingerprint_rejects_absolute_repository_path_in_status(tmp_path: Path) -> None:
    status = make_untracked_status("/escape.txt")
    record = make_untracked_record("/escape.txt", b"x")

    with pytest.raises(FingerprintInputError):
        fingerprint_working_tree(
            make_snapshot(
                tmp_path,
                statuses=(status,),
                untracked_files=(record,),
            )
        )


def test_changed_file_model_remains_receipt_compatible() -> None:
    changed = ChangedFile(
        path="file.txt",
        status=ChangeStatus.MODIFIED,
        previous_path=None,
        old_mode="100644",
        new_mode="100644",
        additions=1,
        deletions=1,
        content_sha256=None,
    )

    assert changed.path == "file.txt"
