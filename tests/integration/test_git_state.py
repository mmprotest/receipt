"""Real-Git integration tests for deterministic working-tree inspection."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from receipt.errors import (
    GitExecutableNotFoundError,
    NotGitRepositoryError,
    UnbornHeadError,
    UnsafeRepositoryPathError,
    UnsupportedSubmoduleStateError,
    UntrackedFileTooLargeError,
    UntrackedTotalTooLargeError,
)
from receipt.git_state import (
    discover_repository,
    inspect_working_tree,
    is_repository_path_ignored,
    resolve_git_executable,
)
from receipt.hashing import fingerprint_working_tree, sha256_bytes
from receipt.models import ChangeStatus, UntrackedFileKind
from tests.git_support import GitRepository, create_git_repository


def test_repository_discovery_from_nested_unicode_path(
    git_repo: GitRepository,
) -> None:
    nested = git_repo.path / "nested space" / "ünicode"
    nested.mkdir(parents=True)

    identity = discover_repository(nested)

    assert identity.repository_root == git_repo.path.resolve()
    assert (
        identity.head_sha == git_repo.git("rev-parse", "HEAD").stdout.decode().strip()
    )
    assert identity.branch == "main"
    assert identity.detached_head is False


def test_repository_discovery_ignores_inherited_git_context(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GIT_DIR", str(git_repo.path.parent / "not-the-repository"))
    monkeypatch.setenv("GIT_WORK_TREE", str(git_repo.path.parent))
    monkeypatch.setenv("GIT_INDEX_FILE", str(git_repo.path.parent / "foreign-index"))

    identity = discover_repository(git_repo.path)

    assert identity.repository_root == git_repo.path.resolve()


def test_outside_repository_raises_typed_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    with pytest.raises(NotGitRepositoryError):
        discover_repository(outside)


def test_unborn_repository_raises_typed_error(tmp_path: Path) -> None:
    repository = tmp_path / "unborn"
    repository.mkdir()
    executable = resolve_git_executable()
    subprocess.run(
        [str(executable), "init", "-b", "main"],
        cwd=repository,
        capture_output=True,
        check=True,
    )

    with pytest.raises(UnbornHeadError):
        discover_repository(repository)


def test_explicit_missing_git_executable_is_typed(tmp_path: Path) -> None:
    with pytest.raises(GitExecutableNotFoundError):
        resolve_git_executable(tmp_path / "missing-git")


def test_clean_repository_has_stable_empty_snapshot(
    git_repo: GitRepository,
) -> None:
    first = inspect_working_tree(git_repo.path)
    second = inspect_working_tree(git_repo.path / "tracked.txt")

    assert first.statuses == ()
    assert first.staged_diff.patch == b""
    assert first.unstaged_diff.patch == b""
    assert first.statistics.files_changed == 0
    assert (
        fingerprint_working_tree(first).sha256
        == fingerprint_working_tree(second).sha256
    )


def test_unignored_receipt_storage_is_excluded_from_fingerprint(
    git_repo: GitRepository,
) -> None:
    before = fingerprint_working_tree(inspect_working_tree(git_repo.path))
    receipt_directory = git_repo.path / ".receipt"
    receipt_directory.mkdir()
    (receipt_directory / "active.json").write_text("local evidence", encoding="utf-8")

    snapshot = inspect_working_tree(git_repo.path)
    after = fingerprint_working_tree(snapshot)

    assert snapshot.statuses == ()
    assert snapshot.statistics.files_changed == 0
    assert after.sha256 == before.sha256


def test_receipt_ignore_warning_uses_repository_rules(
    git_repo: GitRepository,
) -> None:
    assert (
        is_repository_path_ignored(
            git_repo.path,
            ".receipt/active.json",
        )
        is False
    )
    git_repo.write_text(".gitignore", ".receipt/\n")

    assert (
        is_repository_path_ignored(
            git_repo.path,
            ".receipt/active.json",
        )
        is True
    )


def test_combined_staged_unstaged_and_untracked_state(
    git_repo: GitRepository,
) -> None:
    git_repo.write_bytes("tracked.txt", b"alpha changed\nbeta\n")
    git_repo.git("add", "tracked.txt")
    git_repo.write_bytes("tracked.txt", b"alpha changed\nbeta\nunstaged\n")
    git_repo.write_bytes("notes space ü.txt", b"one\r\ntwo\r\n")

    snapshot = inspect_working_tree(git_repo.path)
    by_path = {status.path: status for status in snapshot.statuses}

    assert by_path["tracked.txt"].index_status is ChangeStatus.MODIFIED
    assert by_path["tracked.txt"].worktree_status is ChangeStatus.MODIFIED
    assert by_path["notes space ü.txt"].untracked is True
    assert snapshot.staged_diff.patch
    assert snapshot.unstaged_diff.patch
    assert snapshot.statistics.files_changed == 2
    assert snapshot.statistics.staged_files == 1
    assert snapshot.statistics.unstaged_files == 1
    assert snapshot.statistics.untracked_files == 1
    assert snapshot.statistics.lines_added == 4
    assert snapshot.statistics.lines_deleted == 1


def test_staging_the_same_bytes_changes_fingerprint(
    git_repo: GitRepository,
) -> None:
    git_repo.write_bytes("tracked.txt", b"alpha\nchanged\n")
    unstaged = fingerprint_working_tree(inspect_working_tree(git_repo.path))

    git_repo.git("add", "tracked.txt")
    staged = fingerprint_working_tree(inspect_working_tree(git_repo.path))

    assert unstaged.sha256 != staged.sha256


def test_one_byte_tracked_change_changes_fingerprint(
    git_repo: GitRepository,
) -> None:
    git_repo.write_bytes("tracked.txt", b"alpha\nbeta\nx")
    before = fingerprint_working_tree(inspect_working_tree(git_repo.path))

    git_repo.write_bytes("tracked.txt", b"alpha\nbeta\ny")
    after = fingerprint_working_tree(inspect_working_tree(git_repo.path))

    assert before.sha256 != after.sha256


def test_untracked_text_binary_space_and_unicode(
    git_repo: GitRepository,
) -> None:
    git_repo.write_bytes("folder space/text ü.txt", b"first\nsecond")
    git_repo.write_bytes("folder space/data ü.bin", b"\x00\xff\x10")

    snapshot = inspect_working_tree(git_repo.path)
    records = {record.path: record for record in snapshot.untracked_files}
    changes = {change.path: change for change in snapshot.changed_files}

    assert records["folder space/text ü.txt"].line_count == 2
    assert records["folder space/data ü.bin"].line_count is None
    assert records["folder space/data ü.bin"].content_sha256 == sha256_bytes(
        b"\x00\xff\x10"
    )
    assert changes["folder space/data ü.bin"].additions is None
    assert snapshot.statistics.binary_files == 1


def test_crlf_and_lf_are_hashed_as_exact_untracked_bytes(
    git_repo: GitRepository,
) -> None:
    git_repo.write_bytes("line-endings.txt", b"one\ntwo\n")
    lf_snapshot = inspect_working_tree(git_repo.path)
    lf_fingerprint = fingerprint_working_tree(lf_snapshot)

    git_repo.write_bytes("line-endings.txt", b"one\r\ntwo\r\n")
    crlf_snapshot = inspect_working_tree(git_repo.path)
    crlf_fingerprint = fingerprint_working_tree(crlf_snapshot)

    assert lf_snapshot.untracked_files[0].line_count == 2
    assert crlf_snapshot.untracked_files[0].line_count == 2
    assert lf_fingerprint.sha256 != crlf_fingerprint.sha256


def test_unstaged_and_staged_deletion_are_recorded(
    git_repo: GitRepository,
) -> None:
    (git_repo.path / "tracked.txt").unlink()

    unstaged = inspect_working_tree(git_repo.path)
    assert unstaged.statuses[0].worktree_status is ChangeStatus.DELETED
    assert unstaged.changed_files[0].status is ChangeStatus.DELETED
    assert unstaged.statistics.deleted_files == 1

    git_repo.git("add", "--update")
    staged = inspect_working_tree(git_repo.path)
    assert staged.statuses[0].index_status is ChangeStatus.DELETED
    assert staged.statistics.deleted_files == 1
    assert (
        fingerprint_working_tree(unstaged).sha256
        != fingerprint_working_tree(staged).sha256
    )


def test_staged_rename_records_previous_path(
    git_repo: GitRepository,
) -> None:
    git_repo.git("mv", "tracked.txt", "renamed space ü.txt")

    snapshot = inspect_working_tree(git_repo.path)
    status = snapshot.statuses[0]

    assert status.index_status is ChangeStatus.RENAMED
    assert status.path == "renamed space ü.txt"
    assert status.previous_path == "tracked.txt"
    assert snapshot.changed_files[0].previous_path == "tracked.txt"
    assert snapshot.statistics.renamed_files == 1


def test_staged_copy_is_detected_explicitly(
    git_repo: GitRepository,
) -> None:
    source = (git_repo.path / "tracked.txt").read_bytes()
    git_repo.write_bytes("copied space ü.txt", source)
    git_repo.git("add", "copied space ü.txt")

    snapshot = inspect_working_tree(git_repo.path)
    status = snapshot.statuses[0]

    assert status.index_status is ChangeStatus.COPIED
    assert status.previous_path == "tracked.txt"
    assert snapshot.changed_files[0].status is ChangeStatus.COPIED
    assert snapshot.statistics.copied_files == 1


def test_staged_mode_change_is_bound(
    git_repo: GitRepository,
) -> None:
    before = fingerprint_working_tree(inspect_working_tree(git_repo.path))
    git_repo.git("update-index", "--chmod=+x", "tracked.txt")

    snapshot = inspect_working_tree(git_repo.path)
    status = snapshot.statuses[0]

    assert status.head_mode == "100644"
    assert status.index_mode == "100755"
    assert snapshot.statistics.mode_changed_files == 1
    assert before.sha256 != fingerprint_working_tree(snapshot).sha256


def test_detached_head_identity(git_repo: GitRepository) -> None:
    head_sha = git_repo.git("rev-parse", "HEAD").stdout.decode().strip()
    git_repo.git("checkout", "--detach", head_sha)

    identity = discover_repository(git_repo.path)
    snapshot = inspect_working_tree(git_repo.path)

    assert identity.head_sha == head_sha
    assert identity.branch is None
    assert identity.detached_head is True
    assert snapshot.identity.detached_head is True


def test_dirty_submodule_content_fails_closed(
    git_repo: GitRepository,
) -> None:
    submodule_source = create_git_repository(git_repo.path.parent / "submodule source")
    git_repo.git(
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        str(submodule_source.path),
        "vendor/submodule",
    )
    git_repo.commit_all("add submodule")
    (git_repo.path / "vendor" / "submodule" / "tracked.txt").write_bytes(
        b"dirty nested content\n"
    )

    with pytest.raises(UnsupportedSubmoduleStateError) as raised:
        inspect_working_tree(git_repo.path)

    assert raised.value.path == "vendor/submodule"


def test_large_untracked_file_fails_explicitly(
    git_repo: GitRepository,
) -> None:
    git_repo.write_bytes("large.bin", b"12345")

    with pytest.raises(UntrackedFileTooLargeError) as raised:
        inspect_working_tree(git_repo.path, max_untracked_file_bytes=4)

    assert raised.value.path == "large.bin"
    assert raised.value.size_bytes == 5


def test_total_untracked_limit_fails_explicitly(
    git_repo: GitRepository,
) -> None:
    git_repo.write_bytes("first.bin", b"123")
    git_repo.write_bytes("second.bin", b"456")

    with pytest.raises(UntrackedTotalTooLargeError):
        inspect_working_tree(
            git_repo.path,
            max_untracked_file_bytes=10,
            max_untracked_total_bytes=5,
        )


def test_repository_configured_clean_filter_is_not_executed(
    git_repo: GitRepository,
) -> None:
    git_repo.write_text(".gitattributes", "*.txt filter=receipt-probe\n")
    git_repo.commit_all("declare filter attribute")

    marker = git_repo.path / "filter-executed.txt"
    script = git_repo.write_text(
        "filter_probe.py",
        "\n".join(
            (
                "from pathlib import Path",
                "import sys",
                "Path(sys.argv[1]).write_text('executed', encoding='utf-8')",
                "sys.stdout.buffer.write(sys.stdin.buffer.read())",
                "",
            )
        ),
    )
    python = Path(sys.executable).as_posix()
    filter_command = f'"{python}" "{script.as_posix()}" "{marker.as_posix()}"'
    git_repo.git("config", "filter.receipt-probe.clean", filter_command)
    git_repo.git("config", "filter.receipt-probe.required", "true")
    git_repo.write_bytes("tracked.txt", b"changed without running the filter\n")

    snapshot = inspect_working_tree(git_repo.path)

    assert marker.exists() is False
    assert any(
        status.path == "tracked.txt" and status.worktree_status is ChangeStatus.MODIFIED
        for status in snapshot.statuses
    )


def test_symlink_outside_repository_is_not_followed(
    git_repo: GitRepository,
) -> None:
    outside = git_repo.path.parent / "outside-secret.txt"
    outside.write_bytes(b"first secret")
    link = git_repo.path / "outside-link"
    try:
        os.symlink("../outside-secret.txt", link)
    except OSError as error:
        pytest.skip(f"Symlinks are unavailable: {error}")

    first = inspect_working_tree(git_repo.path)
    record = first.untracked_files[0]
    outside.write_bytes(b"changed secret content")
    second = inspect_working_tree(git_repo.path)

    assert record.kind is UntrackedFileKind.SYMLINK
    assert record.content_sha256 == sha256_bytes(os.fsencode("../outside-secret.txt"))
    assert (
        fingerprint_working_tree(first).sha256
        == fingerprint_working_tree(second).sha256
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junction test")
def test_windows_junction_outside_repository_fails_closed(
    git_repo: GitRepository,
) -> None:
    outside = git_repo.path.parent / "outside-directory"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    junction = git_repo.path / "outside-junction"
    result = subprocess.run(
        [
            "cmd.exe",
            "/d",
            "/c",
            "mklink",
            "/J",
            str(junction),
            str(outside),
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode != 0:
        pytest.skip(f"Junction creation is unavailable: {result.stderr}")

    with pytest.raises(UnsafeRepositoryPathError):
        inspect_working_tree(git_repo.path)


def test_practical_long_nested_path_is_preserved(
    git_repo: GitRepository,
) -> None:
    segment = "long-segment-" + ("x" * 80)
    relative_path = f"nested/{segment}/file ü.txt"
    git_repo.write_bytes(relative_path, b"long path\n")

    snapshot = inspect_working_tree(git_repo.path)

    assert snapshot.untracked_files[0].path == relative_path
