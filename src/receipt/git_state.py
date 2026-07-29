"""Read-only Git inspection and deterministic working-tree snapshots."""

import hashlib
import os
import re
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

from receipt.errors import (
    ConcurrentRepositoryChangeError,
    GitCommandError,
    GitCommandTimeoutError,
    GitExecutableNotFoundError,
    MalformedGitOutputError,
    NotGitRepositoryError,
    RepositoryPathError,
    UnbornHeadError,
    UnsafeGitConfigurationError,
    UnsafeRepositoryPathError,
    UnsupportedSubmoduleStateError,
    UnsupportedUntrackedFileError,
    UntrackedFileReadError,
    UntrackedFileTooLargeError,
    UntrackedTotalTooLargeError,
)
from receipt.hashing import canonical_json_bytes, sha256_bytes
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

DEFAULT_GIT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_UNTRACKED_FILE_BYTES = 16 * 1024 * 1024
DEFAULT_MAX_UNTRACKED_TOTAL_BYTES = 64 * 1024 * 1024
_BINARY_SNIFF_BYTES = 8_000
_READ_CHUNK_BYTES = 128 * 1024
_GIT_OBJECT_ID = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")
_FILTER_CONFIG_KEY = re.compile(
    r"^filter\.(?P<driver>.+)\.(?:clean|smudge|process|required)$",
    re.IGNORECASE,
)
_SAFE_FILTER_DRIVER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_GIT_CONTEXT_ENVIRONMENT = frozenset(
    {
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_PARAMETERS",
        "GIT_DIFF_OPTS",
        "GIT_DIR",
        "GIT_EXTERNAL_DIFF",
        "GIT_GLOB_PATHSPECS",
        "GIT_ICASE_PATHSPECS",
        "GIT_INDEX_FILE",
        "GIT_NAMESPACE",
        "GIT_NOGLOB_PATHSPECS",
        "GIT_OBJECT_DIRECTORY",
        "GIT_PREFIX",
        "GIT_REPLACE_REF_BASE",
        "GIT_SHALLOW_FILE",
        "GIT_WORK_TREE",
    }
)

_GIT_CONFIG_ARGS = (
    "-c",
    "color.ui=false",
    "-c",
    "core.attributesFile=",
    "-c",
    "core.excludesFile=",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.quotePath=true",
    "-c",
    "core.untrackedCache=false",
    "-c",
    "diff.external=",
    "-c",
    f"diff.orderFile={os.devnull}",
    "-c",
    "diff.mnemonicPrefix=false",
    "-c",
    "diff.noprefix=false",
    "-c",
    "status.renames=copies",
)

_PATCH_FLAGS = (
    "--binary",
    "--full-index",
    "--no-color",
    "--no-color-moved",
    "--no-ext-diff",
    "--no-textconv",
    "--no-relative",
    "--no-indent-heuristic",
    "--diff-algorithm=myers",
    "--find-renames=50%",
    "--find-copies=50%",
    "--find-copies-harder",
    "-l0",
    "--ignore-submodules=none",
    "--inter-hunk-context=0",
    "--submodule=short",
    "--src-prefix=a/",
    "--dst-prefix=b/",
    "--line-prefix=",
    "--unified=3",
    "--ws-error-highlight=none",
)

_NUMSTAT_FLAGS = (
    "--numstat",
    "-z",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--no-relative",
    "--diff-algorithm=myers",
    "--find-renames=50%",
    "--find-copies=50%",
    "--find-copies-harder",
    "-l0",
    "--ignore-submodules=none",
)

_STATUS_MAP = {
    "M": ChangeStatus.MODIFIED,
    "T": ChangeStatus.TYPE_CHANGED,
    "A": ChangeStatus.ADDED,
    "D": ChangeStatus.DELETED,
    "R": ChangeStatus.RENAMED,
    "C": ChangeStatus.COPIED,
    "U": ChangeStatus.UNMERGED,
}

_AGGREGATE_PRECEDENCE = (
    ChangeStatus.UNMERGED,
    ChangeStatus.RENAMED,
    ChangeStatus.COPIED,
    ChangeStatus.DELETED,
    ChangeStatus.ADDED,
    ChangeStatus.TYPE_CHANGED,
    ChangeStatus.MODIFIED,
)


def _is_receipt_storage_path(path: str) -> bool:
    return path == ".receipt" or path.startswith(".receipt/")


@dataclass(frozen=True)
class _GitResult:
    command: tuple[str, ...]
    returncode: int
    stdout: bytes
    stderr: bytes


@dataclass(frozen=True)
class _NumstatRecord:
    path: str
    previous_path: str | None
    additions: int | None
    deletions: int | None
    binary: bool


@dataclass(frozen=True)
class _NameStatusRecord:
    path: str
    status: ChangeStatus
    previous_path: str | None
    score: int | None


@dataclass(frozen=True)
class _RawDiffRecord:
    path: str
    previous_path: str | None
    old_mode: str
    new_mode: str


@dataclass(frozen=True)
class ChangeCapture:
    """Stable transition from one stored commit to a current working tree."""

    snapshot: WorkingTreeSnapshot
    canonical_patch: bytes
    changed_files: tuple[ChangedFile, ...]
    statistics: ChangeStatistics


def _git_environment(*, literal_pathspecs: bool = True) -> dict[str, str]:
    environment = os.environ.copy()
    for key in tuple(environment):
        if (
            key in _GIT_CONTEXT_ENVIRONMENT
            or key.startswith("GIT_CONFIG_KEY_")
            or key.startswith("GIT_CONFIG_VALUE_")
        ):
            environment.pop(key)
    environment.update(
        {
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_PAGER": "",
            "GIT_TERMINAL_PROMPT": "0",
            "LANG": "C",
            "LC_ALL": "C",
            "NO_COLOR": "1",
        }
    )
    if literal_pathspecs:
        environment["GIT_LITERAL_PATHSPECS"] = "1"
    return environment


def _validate_submodule_evidence(statuses: tuple[GitStatus, ...]) -> None:
    for status_record in statuses:
        submodule = status_record.submodule
        if submodule is None or submodule == "N...":
            continue
        if (
            len(submodule) != 4
            or submodule[0] != "S"
            or submodule[1] not in {".", "C"}
            or submodule[2] not in {".", "M"}
            or submodule[3] not in {".", "U"}
        ):
            raise MalformedGitOutputError(
                "Git returned a malformed porcelain-v2 submodule state."
            )
        if submodule[2:] != "..":
            raise UnsupportedSubmoduleStateError(
                status_record.path,
                submodule,
            )


def _run_git(
    executable: Path,
    repository_root: Path,
    arguments: tuple[str, ...],
    *,
    timeout_seconds: float,
    disabled_filter_drivers: tuple[str, ...] = (),
    literal_pathspecs: bool = True,
) -> _GitResult:
    filter_config_args = tuple(
        argument
        for driver in disabled_filter_drivers
        for argument in (
            "-c",
            f"filter.{driver}.required=false",
            "-c",
            f"filter.{driver}.clean=",
            "-c",
            f"filter.{driver}.smudge=",
            "-c",
            f"filter.{driver}.process=",
        )
    )
    command = (
        str(executable),
        *_GIT_CONFIG_ARGS,
        *filter_config_args,
        *arguments,
    )
    try:
        completed = subprocess.run(
            command,
            cwd=repository_root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            shell=False,
            timeout=timeout_seconds,
            env=_git_environment(literal_pathspecs=literal_pathspecs),
        )
    except subprocess.TimeoutExpired as error:
        raise GitCommandTimeoutError(command, timeout_seconds) from error
    except OSError as error:
        raise GitCommandError(command, -1, str(error).encode("utf-8")) from error
    return _GitResult(
        command=command,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr[:8192],
    )


def _require_success(result: _GitResult) -> bytes:
    if result.returncode != 0:
        raise GitCommandError(result.command, result.returncode, result.stderr)
    return result.stdout


def _discover_filter_drivers(
    repository_root: Path,
    executable: Path,
    timeout_seconds: float,
) -> tuple[str, ...]:
    """Find configured content filters without reading or executing their values."""
    result = _run_git(
        executable,
        repository_root,
        (
            "config",
            "--null",
            "--name-only",
            "--get-regexp",
            r"^filter\..*\.(clean|smudge|process|required)$",
        ),
        timeout_seconds=timeout_seconds,
    )
    if result.returncode == 1:
        return ()
    output = _require_success(result)
    keys = output.split(b"\0")
    if keys and keys[-1] == b"":
        keys.pop()

    drivers: set[str] = set()
    for raw_key in keys:
        try:
            key = raw_key.decode("utf-8", errors="strict")
        except UnicodeDecodeError as error:
            raise UnsafeGitConfigurationError(
                raw_key.decode("utf-8", errors="replace")
            ) from error
        matched = _FILTER_CONFIG_KEY.fullmatch(key)
        if matched is None:
            raise MalformedGitOutputError(
                "Git returned an unexpected filter configuration key."
            )
        driver = matched.group("driver")
        if _SAFE_FILTER_DRIVER.fullmatch(driver) is None:
            raise UnsafeGitConfigurationError(key)
        drivers.add(driver)
    return tuple(sorted(drivers, key=lambda value: value.encode("utf-8")))


def resolve_git_executable(executable: str | Path | None = None) -> Path:
    """Resolve Git without invoking a shell or repository configuration."""
    requested = str(executable) if executable is not None else "git"
    resolved = shutil.which(requested)
    if resolved is None:
        raise GitExecutableNotFoundError(requested)
    return Path(resolved).resolve(strict=True)


def _resolve_inspection_start(start: str | Path | None) -> Path:
    requested = Path.cwd() if start is None else Path(start)
    try:
        resolved = requested.resolve(strict=True)
    except OSError as error:
        raise RepositoryPathError(requested) from error
    if resolved.is_file():
        return resolved.parent
    if not resolved.is_dir():
        raise RepositoryPathError(requested)
    return resolved


def _decode_single_line(value: bytes, description: str) -> str:
    if value.endswith(b"\n"):
        value = value[:-1]
    if value.endswith(b"\r"):
        value = value[:-1]
    try:
        return os.fsdecode(value)
    except UnicodeError as error:
        raise MalformedGitOutputError(
            f"Git returned an undecodable {description}."
        ) from error


def _validate_object_id(value: str, description: str) -> str:
    lowered = value.lower()
    if not _GIT_OBJECT_ID.fullmatch(lowered):
        raise MalformedGitOutputError(f"Git returned an invalid {description}.")
    return lowered


def _read_repository_identity(
    repository_root: Path,
    executable: Path,
    timeout_seconds: float,
) -> RepositoryIdentity:
    head_result = _run_git(
        executable,
        repository_root,
        ("rev-parse", "--verify", "--quiet", "HEAD^{commit}"),
        timeout_seconds=timeout_seconds,
    )
    if head_result.returncode != 0:
        raise UnbornHeadError(repository_root)
    head_sha = _validate_object_id(
        _decode_single_line(head_result.stdout, "HEAD object ID"),
        "HEAD object ID",
    )

    branch_result = _run_git(
        executable,
        repository_root,
        ("symbolic-ref", "--quiet", "--short", "HEAD"),
        timeout_seconds=timeout_seconds,
    )
    if branch_result.returncode == 0:
        branch = _decode_single_line(branch_result.stdout, "branch name")
        detached_head = False
    elif branch_result.returncode == 1:
        branch = None
        detached_head = True
    else:
        raise GitCommandError(
            branch_result.command,
            branch_result.returncode,
            branch_result.stderr,
        )

    return RepositoryIdentity(
        repository_root=repository_root,
        head_sha=head_sha,
        branch=branch,
        detached_head=detached_head,
    )


def discover_repository(
    start: str | Path | None = None,
    *,
    git_executable: str | Path | None = None,
    timeout_seconds: float = DEFAULT_GIT_TIMEOUT_SECONDS,
) -> RepositoryIdentity:
    """Discover a containing working tree and read its commit/branch identity."""
    executable = resolve_git_executable(git_executable)
    inspection_start = _resolve_inspection_start(start)
    result = _run_git(
        executable,
        inspection_start,
        ("rev-parse", "--show-toplevel"),
        timeout_seconds=timeout_seconds,
    )
    if result.returncode != 0:
        lowered_stderr = result.stderr.lower()
        if (
            b"not a git repository" in lowered_stderr
            or b"not a git work tree" in lowered_stderr
        ):
            raise NotGitRepositoryError(inspection_start)
        raise GitCommandError(result.command, result.returncode, result.stderr)

    root_text = _decode_single_line(result.stdout, "repository root")
    try:
        repository_root = Path(root_text).resolve(strict=True)
    except OSError as error:
        raise RepositoryPathError(Path(root_text)) from error
    if not repository_root.is_dir():
        raise NotGitRepositoryError(inspection_start)
    return _read_repository_identity(repository_root, executable, timeout_seconds)


def is_repository_path_ignored(
    start: str | Path,
    path: str,
    *,
    git_executable: str | Path | None = None,
    timeout_seconds: float = DEFAULT_GIT_TIMEOUT_SECONDS,
) -> bool:
    """Return whether repository ignore rules cover one safe relative path."""
    relative_path = normalize_repository_path(path)
    executable = resolve_git_executable(git_executable)
    identity = discover_repository(
        start,
        git_executable=executable,
        timeout_seconds=timeout_seconds,
    )
    result = _run_git(
        executable,
        identity.repository_root,
        ("check-ignore", "--quiet", "--no-index", "--", relative_path),
        timeout_seconds=timeout_seconds,
        literal_pathspecs=False,
    )
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    raise GitCommandError(result.command, result.returncode, result.stderr)


def normalize_repository_path(path: str) -> str:
    """Normalise a Git path to safe repository-relative ``/`` form."""
    normalised = path.replace("\\", "/") if os.name == "nt" else path
    if (
        not normalised
        or "\x00" in normalised
        or normalised.startswith(("/", "\\"))
        or "\\" in normalised
        or _WINDOWS_DRIVE.match(normalised)
    ):
        raise UnsafeRepositoryPathError(path, "path is not relative and normalised")
    if any(part in {"", ".", ".."} for part in normalised.split("/")):
        raise UnsafeRepositoryPathError(path, "path contains an unsafe component")
    try:
        normalised.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise UnsafeRepositoryPathError(path, "path is not valid UTF-8") from error
    return normalised


def _decode_git_path(value: bytes) -> str:
    try:
        decoded = os.fsdecode(value)
    except UnicodeError as error:
        raise MalformedGitOutputError("Git returned an undecodable path.") from error
    return normalize_repository_path(decoded)


def _parse_status_code(value: int) -> ChangeStatus | None:
    code = chr(value)
    if code == ".":
        return None
    try:
        return _STATUS_MAP[code]
    except KeyError as error:
        raise MalformedGitOutputError(
            f"Unsupported Git status code: {code!r}"
        ) from error


def _parse_xy(value: bytes) -> tuple[ChangeStatus | None, ChangeStatus | None]:
    if len(value) != 2:
        raise MalformedGitOutputError("Git returned a malformed XY status.")
    return _parse_status_code(value[0]), _parse_status_code(value[1])


def _ascii(value: bytes, description: str) -> str:
    try:
        return value.decode("ascii")
    except UnicodeDecodeError as error:
        raise MalformedGitOutputError(
            f"Git returned non-ASCII {description}."
        ) from error


def _ordinary_status(record: bytes) -> GitStatus:
    fields = record.split(b" ", 8)
    if len(fields) != 9:
        raise MalformedGitOutputError("Malformed ordinary porcelain-v2 record.")
    index_status, worktree_status = _parse_xy(fields[1])
    return GitStatus(
        path=_decode_git_path(fields[8]),
        previous_path=None,
        index_status=index_status,
        worktree_status=worktree_status,
        untracked=False,
        submodule=_ascii(fields[2], "submodule status"),
        head_mode=_ascii(fields[3], "HEAD mode"),
        index_mode=_ascii(fields[4], "index mode"),
        worktree_mode=_ascii(fields[5], "worktree mode"),
        head_oid=_validate_object_id(_ascii(fields[6], "HEAD object ID"), "object ID"),
        index_oid=_validate_object_id(
            _ascii(fields[7], "index object ID"), "object ID"
        ),
        rename_score=None,
        conflict_modes=None,
        conflict_oids=None,
    )


def _renamed_status(record: bytes, previous_path: bytes) -> GitStatus:
    fields = record.split(b" ", 9)
    if len(fields) != 10:
        raise MalformedGitOutputError("Malformed rename/copy porcelain-v2 record.")
    index_status, worktree_status = _parse_xy(fields[1])
    score_text = _ascii(fields[8], "rename score")
    if len(score_text) < 2 or score_text[0] not in {"R", "C"}:
        raise MalformedGitOutputError("Malformed Git rename/copy score.")
    try:
        rename_score = int(score_text[1:])
    except ValueError as error:
        raise MalformedGitOutputError("Malformed Git rename/copy score.") from error
    return GitStatus(
        path=_decode_git_path(fields[9]),
        previous_path=_decode_git_path(previous_path),
        index_status=index_status,
        worktree_status=worktree_status,
        untracked=False,
        submodule=_ascii(fields[2], "submodule status"),
        head_mode=_ascii(fields[3], "HEAD mode"),
        index_mode=_ascii(fields[4], "index mode"),
        worktree_mode=_ascii(fields[5], "worktree mode"),
        head_oid=_validate_object_id(_ascii(fields[6], "HEAD object ID"), "object ID"),
        index_oid=_validate_object_id(
            _ascii(fields[7], "index object ID"), "object ID"
        ),
        rename_score=rename_score,
        conflict_modes=None,
        conflict_oids=None,
    )


def _unmerged_status(record: bytes) -> GitStatus:
    fields = record.split(b" ", 10)
    if len(fields) != 11:
        raise MalformedGitOutputError("Malformed unmerged porcelain-v2 record.")
    index_status, worktree_status = _parse_xy(fields[1])
    conflict_modes = (
        _ascii(fields[3], "stage-one mode"),
        _ascii(fields[4], "stage-two mode"),
        _ascii(fields[5], "stage-three mode"),
    )
    conflict_oids = (
        _validate_object_id(_ascii(fields[7], "stage-one object ID"), "object ID"),
        _validate_object_id(_ascii(fields[8], "stage-two object ID"), "object ID"),
        _validate_object_id(_ascii(fields[9], "stage-three object ID"), "object ID"),
    )
    return GitStatus(
        path=_decode_git_path(fields[10]),
        previous_path=None,
        index_status=index_status,
        worktree_status=worktree_status,
        untracked=False,
        submodule=_ascii(fields[2], "submodule status"),
        head_mode=None,
        index_mode=None,
        worktree_mode=_ascii(fields[6], "worktree mode"),
        head_oid=None,
        index_oid=None,
        rename_score=None,
        conflict_modes=conflict_modes,
        conflict_oids=conflict_oids,
    )


def _untracked_status(record: bytes) -> GitStatus:
    if not record.startswith(b"? "):
        raise MalformedGitOutputError("Malformed untracked porcelain-v2 record.")
    return GitStatus(
        path=_decode_git_path(record[2:]),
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


def parse_porcelain_v2(data: bytes) -> tuple[GitStatus, ...]:
    """Parse NUL-delimited porcelain v2 output and fail closed on unknown records."""
    tokens = data.split(b"\0")
    if tokens and tokens[-1] == b"":
        tokens.pop()
    statuses: list[GitStatus] = []
    index = 0
    while index < len(tokens):
        record = tokens[index]
        if record.startswith(b"1 "):
            statuses.append(_ordinary_status(record))
            index += 1
        elif record.startswith(b"2 "):
            if index + 1 >= len(tokens):
                raise MalformedGitOutputError(
                    "Rename/copy status is missing its previous path."
                )
            statuses.append(_renamed_status(record, tokens[index + 1]))
            index += 2
        elif record.startswith(b"u "):
            statuses.append(_unmerged_status(record))
            index += 1
        elif record.startswith(b"? "):
            statuses.append(_untracked_status(record))
            index += 1
        else:
            raise MalformedGitOutputError(
                "Git returned an unsupported porcelain-v2 record."
            )
    return tuple(
        sorted(
            statuses,
            key=lambda item: (
                item.path.encode("utf-8"),
                item.untracked,
                (item.previous_path or "").encode("utf-8"),
            ),
        )
    )


def parse_name_status(data: bytes) -> tuple[_NameStatusRecord, ...]:
    """Parse NUL-delimited name-status data used for explicit copy detection."""
    tokens = data.split(b"\0")
    if tokens and tokens[-1] == b"":
        tokens.pop()
    records: list[_NameStatusRecord] = []
    index = 0
    while index < len(tokens):
        status_text = _ascii(tokens[index], "name-status code")
        if not status_text:
            raise MalformedGitOutputError("Git returned an empty name-status code.")
        status_code = status_text[0]
        try:
            status = _STATUS_MAP[status_code]
        except KeyError as error:
            raise MalformedGitOutputError(
                f"Unsupported Git name-status code: {status_code!r}"
            ) from error
        if status in {ChangeStatus.RENAMED, ChangeStatus.COPIED}:
            if index + 2 >= len(tokens):
                raise MalformedGitOutputError(
                    "Rename/copy name-status is missing path records."
                )
            previous_path = _decode_git_path(tokens[index + 1])
            path = _decode_git_path(tokens[index + 2])
            try:
                score = int(status_text[1:])
            except ValueError as error:
                raise MalformedGitOutputError(
                    "Git returned a malformed name-status score."
                ) from error
            index += 3
        else:
            if index + 1 >= len(tokens):
                raise MalformedGitOutputError("Name-status record is missing its path.")
            previous_path = None
            path = _decode_git_path(tokens[index + 1])
            score = None
            index += 2
        records.append(
            _NameStatusRecord(
                path=path,
                status=status,
                previous_path=previous_path,
                score=score,
            )
        )
    paths = [record.path for record in records]
    if len(paths) != len(set(paths)):
        raise MalformedGitOutputError("Git returned duplicate name-status paths.")
    return tuple(sorted(records, key=lambda item: item.path.encode("utf-8")))


def _parse_raw_diff(data: bytes) -> tuple[_RawDiffRecord, ...]:
    """Parse NUL-delimited ``git diff --raw`` mode and rename evidence."""
    tokens = data.split(b"\0")
    if tokens and tokens[-1] == b"":
        tokens.pop()
    records: list[_RawDiffRecord] = []
    index = 0
    while index < len(tokens):
        header = tokens[index]
        fields = header.split(b" ")
        if len(fields) != 5 or not fields[0].startswith(b":"):
            raise MalformedGitOutputError("Git returned a malformed raw diff record.")
        old_mode = _ascii(fields[0][1:], "raw old mode")
        new_mode = _ascii(fields[1], "raw new mode")
        status_text = _ascii(fields[4], "raw status")
        if (
            not re.fullmatch(r"[0-7]{6}", old_mode)
            or not re.fullmatch(r"[0-7]{6}", new_mode)
            or not status_text
            or status_text[0] not in _STATUS_MAP
        ):
            raise MalformedGitOutputError("Git returned invalid raw diff metadata.")
        status = _STATUS_MAP[status_text[0]]
        if status in {ChangeStatus.RENAMED, ChangeStatus.COPIED}:
            if index + 2 >= len(tokens):
                raise MalformedGitOutputError(
                    "Raw rename/copy record is missing path fields."
                )
            previous_path = _decode_git_path(tokens[index + 1])
            path = _decode_git_path(tokens[index + 2])
            index += 3
        else:
            if index + 1 >= len(tokens):
                raise MalformedGitOutputError("Raw diff record is missing its path.")
            previous_path = None
            path = _decode_git_path(tokens[index + 1])
            index += 2
        records.append(
            _RawDiffRecord(
                path=path,
                previous_path=previous_path,
                old_mode=old_mode,
                new_mode=new_mode,
            )
        )
    paths = [record.path for record in records]
    if len(paths) != len(set(paths)):
        raise MalformedGitOutputError("Git returned duplicate raw diff paths.")
    return tuple(sorted(records, key=lambda item: item.path.encode("utf-8")))


def _capture_staged_name_status(
    repository_root: Path,
    executable: Path,
    timeout_seconds: float,
    disabled_filter_drivers: tuple[str, ...],
) -> tuple[_NameStatusRecord, ...]:
    output = _require_success(
        _run_git(
            executable,
            repository_root,
            (
                "diff",
                "--cached",
                "--name-status",
                "-z",
                "--no-color",
                "--no-ext-diff",
                "--no-textconv",
                "--find-renames=50%",
                "--find-copies=50%",
                "--find-copies-harder",
                "HEAD",
                "--",
            ),
            timeout_seconds=timeout_seconds,
            disabled_filter_drivers=disabled_filter_drivers,
        )
    )
    return parse_name_status(output)


def _apply_staged_name_status(
    statuses: tuple[GitStatus, ...],
    staged_names: tuple[_NameStatusRecord, ...],
) -> tuple[GitStatus, ...]:
    staged_by_path = {record.path: record for record in staged_names}
    output: list[GitStatus] = []
    seen_paths: set[str] = set()
    for status_record in statuses:
        staged = staged_by_path.get(status_record.path)
        if staged is None or status_record.untracked:
            output.append(status_record)
            continue
        seen_paths.add(status_record.path)
        output.append(
            status_record.model_copy(
                update={
                    "index_status": staged.status,
                    "previous_path": staged.previous_path
                    or status_record.previous_path,
                    "rename_score": staged.score
                    if staged.score is not None
                    else status_record.rename_score,
                }
            )
        )
    missing = {
        record.path
        for record in staged_names
        if record.status in {ChangeStatus.RENAMED, ChangeStatus.COPIED}
    } - seen_paths
    if missing:
        raise MalformedGitOutputError(
            "Staged rename/copy metadata is absent from porcelain status."
        )
    return tuple(
        sorted(
            output,
            key=lambda item: (
                item.path.encode("utf-8"),
                item.untracked,
                (item.previous_path or "").encode("utf-8"),
            ),
        )
    )


def _capture_status(
    repository_root: Path,
    executable: Path,
    timeout_seconds: float,
    disabled_filter_drivers: tuple[str, ...],
) -> tuple[GitStatus, ...]:
    output = _require_success(
        _run_git(
            executable,
            repository_root,
            (
                "status",
                "--porcelain=v2",
                "-z",
                "--untracked-files=all",
                "--ignore-submodules=none",
                "--find-renames=50%",
            ),
            timeout_seconds=timeout_seconds,
            disabled_filter_drivers=disabled_filter_drivers,
        )
    )
    statuses = tuple(
        status_record
        for status_record in parse_porcelain_v2(output)
        if not (
            status_record.untracked and _is_receipt_storage_path(status_record.path)
        )
    )
    staged_names = _capture_staged_name_status(
        repository_root,
        executable,
        timeout_seconds,
        disabled_filter_drivers,
    )
    statuses = _apply_staged_name_status(statuses, staged_names)
    _validate_submodule_evidence(statuses)
    return statuses


def _capture_diff(
    repository_root: Path,
    executable: Path,
    kind: TrackedDiffKind,
    timeout_seconds: float,
    disabled_filter_drivers: tuple[str, ...],
) -> TrackedDiff:
    arguments: tuple[str, ...]
    if kind is TrackedDiffKind.STAGED:
        arguments = ("diff", "--cached", *_PATCH_FLAGS, "HEAD", "--")
    else:
        arguments = ("diff", *_PATCH_FLAGS, "--")
    patch = _require_success(
        _run_git(
            executable,
            repository_root,
            arguments,
            timeout_seconds=timeout_seconds,
            disabled_filter_drivers=disabled_filter_drivers,
        )
    )
    return TrackedDiff(
        kind=kind,
        patch=patch,
        sha256=sha256_bytes(patch),
        byte_count=len(patch),
    )


def _parse_numstat_count(value: bytes) -> int | None:
    if value == b"-":
        return None
    try:
        parsed = int(value)
    except ValueError as error:
        raise MalformedGitOutputError(
            "Git returned a malformed numstat count."
        ) from error
    if parsed < 0:
        raise MalformedGitOutputError("Git returned a negative numstat count.")
    return parsed


def parse_numstat(data: bytes) -> tuple[_NumstatRecord, ...]:
    """Parse NUL-delimited ``git diff --numstat`` output."""
    tokens = data.split(b"\0")
    if tokens and tokens[-1] == b"":
        tokens.pop()
    records: list[_NumstatRecord] = []
    index = 0
    while index < len(tokens):
        fields = tokens[index].split(b"\t", 2)
        if len(fields) != 3:
            raise MalformedGitOutputError("Git returned a malformed numstat record.")
        additions = _parse_numstat_count(fields[0])
        deletions = _parse_numstat_count(fields[1])
        if (additions is None) != (deletions is None):
            raise MalformedGitOutputError("Git returned inconsistent binary numstat.")
        if fields[2] == b"":
            if index + 2 >= len(tokens):
                raise MalformedGitOutputError(
                    "Rename/copy numstat is missing path records."
                )
            previous_path = _decode_git_path(tokens[index + 1])
            path = _decode_git_path(tokens[index + 2])
            index += 3
        else:
            previous_path = None
            path = _decode_git_path(fields[2])
            index += 1
        records.append(
            _NumstatRecord(
                path=path,
                previous_path=previous_path,
                additions=additions,
                deletions=deletions,
                binary=additions is None,
            )
        )
    paths = [record.path for record in records]
    if len(paths) != len(set(paths)):
        raise MalformedGitOutputError("Git returned duplicate numstat paths.")
    return tuple(sorted(records, key=lambda item: item.path.encode("utf-8")))


def _capture_combined_numstat(
    repository_root: Path,
    executable: Path,
    timeout_seconds: float,
    disabled_filter_drivers: tuple[str, ...],
) -> tuple[_NumstatRecord, ...]:
    output = _require_success(
        _run_git(
            executable,
            repository_root,
            ("diff", *_NUMSTAT_FLAGS, "HEAD", "--"),
            timeout_seconds=timeout_seconds,
            disabled_filter_drivers=disabled_filter_drivers,
        )
    )
    return parse_numstat(output)


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = getattr(file_stat, "st_file_attributes", 0)
    return bool(_REPARSE_POINT and attributes & _REPARSE_POINT)


def _safe_untracked_lstat(
    repository_root: Path,
    relative_path: str,
) -> tuple[Path, os.stat_result]:
    current = repository_root
    parts = relative_path.split("/")
    for position, part in enumerate(parts):
        current = current / part
        try:
            current_stat = os.lstat(current)
        except OSError as error:
            raise UntrackedFileReadError(relative_path, str(error)) from error
        final = position == len(parts) - 1
        if not final:
            if stat.S_ISLNK(current_stat.st_mode) or _is_reparse_point(current_stat):
                raise UnsafeRepositoryPathError(
                    relative_path,
                    "an ancestor is a symlink, junction, or reparse point",
                )
            if not stat.S_ISDIR(current_stat.st_mode):
                raise UnsafeRepositoryPathError(
                    relative_path,
                    "an ancestor is not a directory",
                )
    return current, current_stat


def _hash_untracked_symlink(
    path: Path,
    relative_path: str,
    limit_bytes: int,
) -> UntrackedFileRecord:
    try:
        target = os.readlink(path)
        target_bytes = os.fsencode(target)
    except OSError as error:
        raise UntrackedFileReadError(relative_path, str(error)) from error
    if len(target_bytes) > limit_bytes:
        raise UntrackedFileTooLargeError(
            relative_path,
            len(target_bytes),
            limit_bytes,
        )
    return UntrackedFileRecord(
        path=relative_path,
        kind=UntrackedFileKind.SYMLINK,
        content_sha256=hashlib.sha256(target_bytes).hexdigest(),
        size_bytes=len(target_bytes),
        mode="120000",
        line_count=None,
        content=target_bytes,
    )


def _same_file_identity(
    before: os.stat_result,
    opened: os.stat_result,
) -> bool:
    return (before.st_dev, before.st_ino) == (opened.st_dev, opened.st_ino)


def _hash_untracked_regular(
    path: Path,
    relative_path: str,
    initial_stat: os.stat_result,
    limit_bytes: int,
) -> UntrackedFileRecord:
    if initial_stat.st_size > limit_bytes:
        raise UntrackedFileTooLargeError(
            relative_path,
            initial_stat.st_size,
            limit_bytes,
        )
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise UntrackedFileReadError(relative_path, str(error)) from error

    try:
        opened_stat = os.fstat(descriptor)
        if not stat.S_ISREG(opened_stat.st_mode):
            raise UnsupportedUntrackedFileError(relative_path, "not a regular file")
        if not _same_file_identity(initial_stat, opened_stat):
            raise UntrackedFileReadError(
                relative_path,
                "entry changed identity before it could be read",
            )

        digest = hashlib.sha256()
        byte_count = 0
        newline_count = 0
        last_byte: int | None = None
        sniff = bytearray()
        content = bytearray()
        while True:
            chunk = os.read(descriptor, _READ_CHUNK_BYTES)
            if not chunk:
                break
            byte_count += len(chunk)
            if byte_count > limit_bytes:
                raise UntrackedFileTooLargeError(
                    relative_path,
                    byte_count,
                    limit_bytes,
                )
            digest.update(chunk)
            content.extend(chunk)
            newline_count += chunk.count(b"\n")
            last_byte = chunk[-1]
            if len(sniff) < _BINARY_SNIFF_BYTES:
                needed = _BINARY_SNIFF_BYTES - len(sniff)
                sniff.extend(chunk[:needed])

        final_stat = os.fstat(descriptor)
        if (
            byte_count != final_stat.st_size
            or initial_stat.st_size != final_stat.st_size
            or initial_stat.st_mtime_ns != final_stat.st_mtime_ns
        ):
            raise UntrackedFileReadError(
                relative_path,
                "entry changed while it was being read",
            )
    except OSError as error:
        raise UntrackedFileReadError(relative_path, str(error)) from error
    finally:
        os.close(descriptor)

    binary = b"\0" in sniff
    line_count = (
        None
        if binary
        else newline_count + int(byte_count > 0 and last_byte != ord("\n"))
    )
    executable = os.name != "nt" and bool(
        initial_stat.st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    )
    return UntrackedFileRecord(
        path=relative_path,
        kind=UntrackedFileKind.REGULAR,
        content_sha256=digest.hexdigest(),
        size_bytes=byte_count,
        mode="100755" if executable else "100644",
        line_count=line_count,
        content=bytes(content),
    )


def _hash_untracked_file(
    repository_root: Path,
    relative_path: str,
    limit_bytes: int,
) -> UntrackedFileRecord:
    path, file_stat = _safe_untracked_lstat(repository_root, relative_path)
    if stat.S_ISLNK(file_stat.st_mode):
        return _hash_untracked_symlink(path, relative_path, limit_bytes)
    if _is_reparse_point(file_stat):
        raise UnsafeRepositoryPathError(
            relative_path,
            "entry is a junction or unsupported reparse point",
        )
    if not stat.S_ISREG(file_stat.st_mode):
        raise UnsupportedUntrackedFileError(
            relative_path,
            stat.filemode(file_stat.st_mode),
        )
    return _hash_untracked_regular(
        path,
        relative_path,
        file_stat,
        limit_bytes,
    )


def _capture_untracked(
    repository_root: Path,
    statuses: tuple[GitStatus, ...],
    *,
    max_file_bytes: int,
    max_total_bytes: int,
) -> tuple[UntrackedFileRecord, ...]:
    paths = [status.path for status in statuses if status.untracked]
    if len(paths) != len(set(paths)):
        raise MalformedGitOutputError("Git returned duplicate untracked paths.")
    records: list[UntrackedFileRecord] = []
    total_bytes = 0
    for relative_path in sorted(paths, key=lambda item: item.encode("utf-8")):
        record = _hash_untracked_file(
            repository_root,
            relative_path,
            max_file_bytes,
        )
        total_bytes += record.size_bytes
        if total_bytes > max_total_bytes:
            raise UntrackedTotalTooLargeError(total_bytes, max_total_bytes)
        records.append(record)
    return tuple(records)


def _aggregate_change_status(
    statuses: tuple[GitStatus, ...],
    has_untracked: bool,
) -> ChangeStatus:
    candidates = {
        status_value
        for status in statuses
        for status_value in (status.index_status, status.worktree_status)
        if status_value is not None
    }
    if has_untracked and ChangeStatus.DELETED in candidates:
        return ChangeStatus.MODIFIED
    for preferred in _AGGREGATE_PRECEDENCE:
        if preferred in candidates:
            return preferred
    if has_untracked:
        return ChangeStatus.ADDED
    raise MalformedGitOutputError("Changed path has no recognised status.")


def _mode_changed(statuses: tuple[GitStatus, ...]) -> bool:
    status_values = {
        value
        for status in statuses
        for value in (status.index_status, status.worktree_status)
        if value is not None
    }
    if ChangeStatus.TYPE_CHANGED in status_values:
        return True
    modes = {
        mode
        for status in statuses
        for mode in (status.head_mode, status.index_mode, status.worktree_mode)
        if mode not in {None, "000000"}
    }
    return len(modes) > 1


def _build_changes(
    statuses: tuple[GitStatus, ...],
    untracked_files: tuple[UntrackedFileRecord, ...],
    numstat: tuple[_NumstatRecord, ...],
) -> tuple[tuple[ChangedFile, ...], ChangeStatistics]:
    statuses_by_path: dict[str, list[GitStatus]] = {}
    for status_record in statuses:
        statuses_by_path.setdefault(status_record.path, []).append(status_record)
    numstat_by_path = {record.path: record for record in numstat}
    untracked_by_path = {record.path: record for record in untracked_files}

    unknown_numstat = set(numstat_by_path) - set(statuses_by_path)
    if unknown_numstat:
        raise MalformedGitOutputError(
            "Numstat contains paths absent from porcelain status."
        )

    changed_files: list[ChangedFile] = []
    binary_files = 0
    lines_added = 0
    lines_deleted = 0
    deleted_files = 0
    renamed_files = 0
    copied_files = 0
    mode_changed_files = 0

    for path in sorted(statuses_by_path, key=lambda item: item.encode("utf-8")):
        path_statuses = tuple(statuses_by_path[path])
        tracked_statuses = tuple(
            status_record
            for status_record in path_statuses
            if not status_record.untracked
        )
        untracked = untracked_by_path.get(path)
        stat_record = numstat_by_path.get(path)

        additions = stat_record.additions if stat_record is not None else 0
        deletions = stat_record.deletions if stat_record is not None else 0
        binary = stat_record.binary if stat_record is not None else False
        if untracked is not None:
            if untracked.line_count is None:
                binary = True
                additions = None
            elif additions is not None:
                additions += untracked.line_count

        if additions is not None:
            lines_added += additions
        if deletions is not None:
            lines_deleted += deletions
        if binary:
            binary_files += 1

        all_status_values = {
            value
            for status_record in tracked_statuses
            for value in (status_record.index_status, status_record.worktree_status)
            if value is not None
        }
        deleted_files += int(ChangeStatus.DELETED in all_status_values)
        renamed_files += int(ChangeStatus.RENAMED in all_status_values)
        copied_files += int(ChangeStatus.COPIED in all_status_values)
        mode_changed_files += int(_mode_changed(tracked_statuses))

        primary = tracked_statuses[0] if tracked_statuses else path_statuses[0]
        new_mode = (
            untracked.mode
            if untracked is not None
            else primary.worktree_mode or primary.index_mode
        )
        changed_files.append(
            ChangedFile(
                path=path,
                status=_aggregate_change_status(path_statuses, untracked is not None),
                previous_path=primary.previous_path,
                old_mode=primary.head_mode,
                new_mode=new_mode,
                additions=additions,
                deletions=deletions,
                content_sha256=(
                    untracked.content_sha256 if untracked is not None else None
                ),
            )
        )

    statistics = ChangeStatistics(
        files_changed=len(changed_files),
        lines_added=lines_added,
        lines_deleted=lines_deleted,
        binary_files=binary_files,
        staged_files=sum(status.index_status is not None for status in statuses),
        unstaged_files=sum(status.worktree_status is not None for status in statuses),
        untracked_files=len(untracked_files),
        deleted_files=deleted_files,
        renamed_files=renamed_files,
        copied_files=copied_files,
        mode_changed_files=mode_changed_files,
    )
    return tuple(changed_files), statistics


def _capture_once(
    repository_root: Path,
    executable: Path,
    *,
    timeout_seconds: float,
    max_untracked_file_bytes: int,
    max_untracked_total_bytes: int,
    disabled_filter_drivers: tuple[str, ...],
) -> WorkingTreeSnapshot:
    identity = _read_repository_identity(
        repository_root,
        executable,
        timeout_seconds,
    )
    statuses = _capture_status(
        repository_root,
        executable,
        timeout_seconds,
        disabled_filter_drivers,
    )
    staged_diff = _capture_diff(
        repository_root,
        executable,
        TrackedDiffKind.STAGED,
        timeout_seconds,
        disabled_filter_drivers,
    )
    unstaged_diff = _capture_diff(
        repository_root,
        executable,
        TrackedDiffKind.UNSTAGED,
        timeout_seconds,
        disabled_filter_drivers,
    )
    untracked_files = _capture_untracked(
        repository_root,
        statuses,
        max_file_bytes=max_untracked_file_bytes,
        max_total_bytes=max_untracked_total_bytes,
    )
    numstat = _capture_combined_numstat(
        repository_root,
        executable,
        timeout_seconds,
        disabled_filter_drivers,
    )
    changed_files, statistics = _build_changes(
        statuses,
        untracked_files,
        numstat,
    )
    return WorkingTreeSnapshot(
        identity=identity,
        statuses=statuses,
        staged_diff=staged_diff,
        unstaged_diff=unstaged_diff,
        untracked_files=untracked_files,
        changed_files=changed_files,
        statistics=statistics,
    )


def _capture_change_outputs(
    repository_root: Path,
    executable: Path,
    base_commit: str,
    timeout_seconds: float,
    disabled_filter_drivers: tuple[str, ...],
) -> tuple[
    bytes,
    tuple[_NameStatusRecord, ...],
    tuple[_NumstatRecord, ...],
    tuple[_RawDiffRecord, ...],
]:
    patch = _require_success(
        _run_git(
            executable,
            repository_root,
            ("diff", *_PATCH_FLAGS, base_commit, "--"),
            timeout_seconds=timeout_seconds,
            disabled_filter_drivers=disabled_filter_drivers,
        )
    )
    names = parse_name_status(
        _require_success(
            _run_git(
                executable,
                repository_root,
                (
                    "diff",
                    "--name-status",
                    "-z",
                    "--no-color",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--find-renames=50%",
                    "--find-copies=50%",
                    "--find-copies-harder",
                    base_commit,
                    "--",
                ),
                timeout_seconds=timeout_seconds,
                disabled_filter_drivers=disabled_filter_drivers,
            )
        )
    )
    numstat = parse_numstat(
        _require_success(
            _run_git(
                executable,
                repository_root,
                ("diff", *_NUMSTAT_FLAGS, base_commit, "--"),
                timeout_seconds=timeout_seconds,
                disabled_filter_drivers=disabled_filter_drivers,
            )
        )
    )
    raw = _parse_raw_diff(
        _require_success(
            _run_git(
                executable,
                repository_root,
                (
                    "diff",
                    "--raw",
                    "--no-abbrev",
                    "-z",
                    "--no-color",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--no-relative",
                    "--find-renames=50%",
                    "--find-copies=50%",
                    "--find-copies-harder",
                    "-l0",
                    "--ignore-submodules=none",
                    base_commit,
                    "--",
                ),
                timeout_seconds=timeout_seconds,
                disabled_filter_drivers=disabled_filter_drivers,
            )
        )
    )
    return patch, names, numstat, raw


def _canonical_change_patch(
    tracked_patch: bytes,
    untracked_files: tuple[UntrackedFileRecord, ...],
) -> bytes:
    if not untracked_files:
        return tracked_patch
    payload = {
        "schema_version": "untracked-manifest-v1",
        "files": [
            {
                "content_sha256": record.content_sha256,
                "kind": record.kind.value,
                "mode": record.mode,
                "path": record.path,
                "size_bytes": record.size_bytes,
            }
            for record in untracked_files
        ],
    }
    separator = b"" if not tracked_patch or tracked_patch.endswith(b"\n") else b"\n"
    return (
        tracked_patch
        + separator
        + b"# receipt untracked content manifest v1\n"
        + canonical_json_bytes(payload)
        + b"\n"
    )


def _build_change_from_base(
    snapshot: WorkingTreeSnapshot,
    tracked_patch: bytes,
    names: tuple[_NameStatusRecord, ...],
    numstat: tuple[_NumstatRecord, ...],
    raw: tuple[_RawDiffRecord, ...],
) -> tuple[bytes, tuple[ChangedFile, ...], ChangeStatistics]:
    names_by_path = {record.path: record for record in names}
    numstat_by_path = {record.path: record for record in numstat}
    raw_by_path = {record.path: record for record in raw}
    if set(numstat_by_path) - set(names_by_path):
        raise MalformedGitOutputError(
            "Change numstat contains paths absent from name-status evidence."
        )
    if set(raw_by_path) != set(names_by_path):
        raise MalformedGitOutputError(
            "Change mode evidence does not match name-status evidence."
        )

    files: list[ChangedFile] = []
    lines_added = 0
    lines_deleted = 0
    binary_files = 0
    for path in sorted(names_by_path, key=lambda item: item.encode("utf-8")):
        name = names_by_path[path]
        raw_record = raw_by_path[path]
        stat_record = numstat_by_path.get(path)
        additions = stat_record.additions if stat_record is not None else 0
        deletions = stat_record.deletions if stat_record is not None else 0
        if stat_record is not None and stat_record.binary:
            binary_files += 1
        if additions is not None:
            lines_added += additions
        if deletions is not None:
            lines_deleted += deletions
        files.append(
            ChangedFile(
                path=path,
                status=name.status,
                previous_path=name.previous_path or raw_record.previous_path,
                old_mode=raw_record.old_mode,
                new_mode=raw_record.new_mode,
                additions=additions,
                deletions=deletions,
                content_sha256=None,
            )
        )

    tracked_paths = {item.path for item in files}
    for record in snapshot.untracked_files:
        if record.path in tracked_paths:
            raise MalformedGitOutputError(
                "A path appears as both tracked change and untracked content."
            )
        additions = record.line_count
        if additions is None:
            binary_files += 1
        else:
            lines_added += additions
        files.append(
            ChangedFile(
                path=record.path,
                status=ChangeStatus.ADDED,
                previous_path=None,
                old_mode=None,
                new_mode=record.mode,
                additions=additions,
                deletions=0,
                content_sha256=record.content_sha256,
            )
        )
    files.sort(key=lambda item: item.path.encode("utf-8"))

    statistics = ChangeStatistics(
        files_changed=len(files),
        lines_added=lines_added,
        lines_deleted=lines_deleted,
        binary_files=binary_files,
        staged_files=snapshot.statistics.staged_files,
        unstaged_files=snapshot.statistics.unstaged_files,
        untracked_files=len(snapshot.untracked_files),
        deleted_files=sum(item.status is ChangeStatus.DELETED for item in files),
        renamed_files=sum(item.status is ChangeStatus.RENAMED for item in files),
        copied_files=sum(item.status is ChangeStatus.COPIED for item in files),
        mode_changed_files=sum(
            item.old_mode not in {None, "000000"}
            and item.new_mode not in {None, "000000"}
            and item.old_mode != item.new_mode
            for item in files
        ),
    )
    return (
        _canonical_change_patch(tracked_patch, snapshot.untracked_files),
        tuple(files),
        statistics,
    )


def inspect_working_tree(
    start: str | Path | None = None,
    *,
    git_executable: str | Path | None = None,
    timeout_seconds: float = DEFAULT_GIT_TIMEOUT_SECONDS,
    max_untracked_file_bytes: int = DEFAULT_MAX_UNTRACKED_FILE_BYTES,
    max_untracked_total_bytes: int = DEFAULT_MAX_UNTRACKED_TOTAL_BYTES,
) -> WorkingTreeSnapshot:
    """Capture a stable, complete read-only snapshot of a Git working tree."""
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if max_untracked_file_bytes < 0 or max_untracked_total_bytes < 0:
        raise ValueError("untracked byte limits cannot be negative")

    executable = resolve_git_executable(git_executable)
    discovered = discover_repository(
        start,
        git_executable=executable,
        timeout_seconds=timeout_seconds,
    )
    first_filter_drivers = _discover_filter_drivers(
        discovered.repository_root,
        executable,
        timeout_seconds,
    )
    first = _capture_once(
        discovered.repository_root,
        executable,
        timeout_seconds=timeout_seconds,
        max_untracked_file_bytes=max_untracked_file_bytes,
        max_untracked_total_bytes=max_untracked_total_bytes,
        disabled_filter_drivers=first_filter_drivers,
    )
    second_filter_drivers = _discover_filter_drivers(
        discovered.repository_root,
        executable,
        timeout_seconds,
    )
    second = _capture_once(
        discovered.repository_root,
        executable,
        timeout_seconds=timeout_seconds,
        max_untracked_file_bytes=max_untracked_file_bytes,
        max_untracked_total_bytes=max_untracked_total_bytes,
        disabled_filter_drivers=second_filter_drivers,
    )
    final_filter_drivers = _discover_filter_drivers(
        discovered.repository_root,
        executable,
        timeout_seconds,
    )
    if (
        first_filter_drivers != second_filter_drivers
        or second_filter_drivers != final_filter_drivers
        or first != second
    ):
        raise ConcurrentRepositoryChangeError(
            "The repository changed during Git-state inspection."
        )
    return second


def inspect_change_from_base(
    start: str | Path,
    base_commit: str,
    *,
    git_executable: str | Path | None = None,
    timeout_seconds: float = DEFAULT_GIT_TIMEOUT_SECONDS,
    max_untracked_file_bytes: int = DEFAULT_MAX_UNTRACKED_FILE_BYTES,
    max_untracked_total_bytes: int = DEFAULT_MAX_UNTRACKED_TOTAL_BYTES,
) -> ChangeCapture:
    """Capture a stable base-commit-to-working-tree diff and file manifest."""
    _validate_object_id(base_commit, "baseline commit")
    executable = resolve_git_executable(git_executable)
    discovered = discover_repository(
        start,
        git_executable=executable,
        timeout_seconds=timeout_seconds,
    )
    first_snapshot = inspect_working_tree(
        discovered.repository_root,
        git_executable=executable,
        timeout_seconds=timeout_seconds,
        max_untracked_file_bytes=max_untracked_file_bytes,
        max_untracked_total_bytes=max_untracked_total_bytes,
    )
    first_drivers = _discover_filter_drivers(
        discovered.repository_root,
        executable,
        timeout_seconds,
    )
    first_outputs = _capture_change_outputs(
        discovered.repository_root,
        executable,
        base_commit,
        timeout_seconds,
        first_drivers,
    )
    second_drivers = _discover_filter_drivers(
        discovered.repository_root,
        executable,
        timeout_seconds,
    )
    second_outputs = _capture_change_outputs(
        discovered.repository_root,
        executable,
        base_commit,
        timeout_seconds,
        second_drivers,
    )
    second_snapshot = inspect_working_tree(
        discovered.repository_root,
        git_executable=executable,
        timeout_seconds=timeout_seconds,
        max_untracked_file_bytes=max_untracked_file_bytes,
        max_untracked_total_bytes=max_untracked_total_bytes,
    )
    final_drivers = _discover_filter_drivers(
        discovered.repository_root,
        executable,
        timeout_seconds,
    )
    if (
        first_snapshot != second_snapshot
        or first_drivers != second_drivers
        or second_drivers != final_drivers
        or first_outputs != second_outputs
    ):
        raise ConcurrentRepositoryChangeError(
            "The repository changed during change-manifest inspection."
        )
    patch, names, numstat, raw = second_outputs
    canonical_patch, changed_files, statistics = _build_change_from_base(
        second_snapshot,
        patch,
        names,
        numstat,
        raw,
    )
    return ChangeCapture(
        snapshot=second_snapshot,
        canonical_patch=canonical_patch,
        changed_files=changed_files,
        statistics=statistics,
    )


__all__ = [
    "DEFAULT_GIT_TIMEOUT_SECONDS",
    "DEFAULT_MAX_UNTRACKED_FILE_BYTES",
    "DEFAULT_MAX_UNTRACKED_TOTAL_BYTES",
    "ChangeCapture",
    "discover_repository",
    "inspect_change_from_base",
    "inspect_working_tree",
    "is_repository_path_ignored",
    "normalize_repository_path",
    "parse_name_status",
    "parse_numstat",
    "parse_porcelain_v2",
    "resolve_git_executable",
]
