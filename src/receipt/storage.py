"""Safe repository-local storage, recovery diagnostics, locking, and cleanup."""

import hashlib
import json
import os
import re
import secrets
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from pydantic import ValidationError

from receipt.errors import (
    ActiveSessionReadError,
    AtomicWriteError,
    ReceiptReadError,
    StorageCleanupError,
    StorageLockError,
    StorageSafetyError,
)
from receipt.hashing import calculate_active_sha256, calculate_receipt_sha256
from receipt.models import (
    RUN_ID_PATTERN,
    ActiveSession,
    FileEvidence,
    OutputEvidence,
    ReceiptV1,
)

_ACTIVE_MAX_BYTES = 2 * 1024 * 1024
_RECEIPT_MAX_BYTES = 8 * 1024 * 1024
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_RUN_ID = re.compile(RUN_ID_PATTERN)
_RUN_ID_BODY = RUN_ID_PATTERN.removeprefix("^").removesuffix("$")
_ACTIVE_TEMP = re.compile(rf"\.active\.({_RUN_ID_BODY})\.[0-9a-f]{{8}}\.tmp")
_RECEIPT_TEMP = re.compile(rf"\.({_RUN_ID_BODY})\.[0-9a-f]{{8}}\.tmp")
_CLEAN_TEMP = re.compile(r"\.clean\.[0-9a-f]{8}\.tmp")
_LOCK_MAX_BYTES = 16 * 1024
_CLEAN_MARKER_MAX_BYTES = 2 * 1024 * 1024
_BASELINE_EVIDENCE_NAMES = frozenset({"baseline.stdout.txt", "baseline.stderr.txt"})
_FINAL_EVIDENCE_NAMES = frozenset(
    {
        "baseline.stdout.txt",
        "baseline.stderr.txt",
        "verification.stdout.txt",
        "verification.stderr.txt",
        "diff.patch",
        "changed-files.json",
    }
)
_STAGING_MARKER = "incomplete.json"


@dataclass(frozen=True)
class EvidenceStaging:
    """Run-scoped paths used before atomic evidence publication."""

    run_id: str
    directory: Path
    final_directory: Path
    baseline_stdout: Path
    baseline_stderr: Path
    baseline_stdout_reference: str
    baseline_stderr_reference: str


@dataclass(frozen=True)
class VerificationStaging:
    """Complete final-run evidence paths before atomic publication."""

    run_id: str
    directory: Path
    final_directory: Path
    baseline_stdout: Path
    baseline_stderr: Path
    verification_stdout: Path
    verification_stderr: Path
    diff_patch: Path
    changed_files: Path
    baseline_stdout_reference: str
    baseline_stderr_reference: str
    verification_stdout_reference: str
    verification_stderr_reference: str
    diff_patch_reference: str
    changed_files_reference: str


@dataclass(frozen=True)
class OperationLockInfo:
    """Metadata for the currently held repository mutation lock."""

    operation: str
    pid: int
    started_at: datetime
    recovered_stale_lock: bool


@dataclass(frozen=True)
class StorageInventory:
    """Read-only inventory of valid, corrupt, incomplete, and unknown state."""

    exists: bool
    active_status: Literal["absent", "valid", "corrupt"]
    active_run_id: str | None
    run_ids: tuple[str, ...]
    valid_run_ids: tuple[str, ...]
    corrupt_run_ids: tuple[str, ...]
    evidence_run_ids: tuple[str, ...]
    orphan_evidence_run_ids: tuple[str, ...]
    staging_run_ids: tuple[str, ...]
    temporary_paths: tuple[str, ...]
    interrupted_clean: bool
    unknown_paths: tuple[str, ...]
    evidence_bytes: int

    @property
    def incomplete_count(self) -> int:
        return (
            len(self.orphan_evidence_run_ids)
            + len(self.staging_run_ids)
            + len(self.temporary_paths)
            + int(self.interrupted_clean)
        )


@dataclass(frozen=True)
class CleanTarget:
    """One identity-bound file or directory in a prevalidated clean plan."""

    relative_path: str
    is_directory: bool
    device: int
    inode: int
    size: int
    modified_ns: int


@dataclass(frozen=True)
class CleanPlan:
    """Exact deletion plan rendered before confirmation and rechecked afterward."""

    scope: Literal["all", "active-only", "run"]
    run_id: str | None
    targets: tuple[CleanTarget, ...]
    active_count: int
    run_count: int
    incomplete_count: int
    evidence_bytes: int


@dataclass(frozen=True)
class CleanResult:
    """Completed cleanup counts."""

    files_deleted: int
    directories_deleted: int
    bytes_deleted: int


def generate_run_id() -> str:
    """Return a sortable local ID with collision-resistant random suffix."""
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{timestamp}-{secrets.token_hex(4)}"


def _json_object(content: bytes) -> dict[str, object]:
    value: object = json.loads(content)
    if not isinstance(value, dict):
        return {}
    return cast(dict[str, object], value)


def _legacy_active_omits_allow_no_change(content: bytes) -> bool:
    request = _json_object(content).get("request")
    return isinstance(request, dict) and "allow_no_change" not in request


def _legacy_receipt_omits_change_requirement(content: bytes) -> bool:
    payload = _json_object(content)
    return (
        "allow_no_change" not in payload and "repository_change_detected" not in payload
    )


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = getattr(file_stat, "st_file_attributes", 0)
    return bool(_REPARSE_POINT and attributes & _REPARSE_POINT)


def _safe_lstat(path: Path, description: str) -> os.stat_result:
    try:
        file_stat = os.lstat(path)
    except OSError as error:
        raise StorageSafetyError(f"{description} is unavailable.") from error
    if stat.S_ISLNK(file_stat.st_mode) or _is_reparse_point(file_stat):
        raise StorageSafetyError(f"{description} cannot be a symlink or reparse point.")
    return file_stat


def _ensure_directory(path: Path, description: str) -> None:
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        pass
    except OSError as error:
        raise StorageSafetyError(f"{description} cannot be created.") from error
    file_stat = _safe_lstat(path, description)
    if not stat.S_ISDIR(file_stat.st_mode):
        raise StorageSafetyError(f"{description} is not a directory.")


def _validate_regular_file(path: Path, description: str) -> os.stat_result:
    file_stat = _safe_lstat(path, description)
    if not stat.S_ISREG(file_stat.st_mode):
        raise StorageSafetyError(f"{description} is not a regular file.")
    return file_stat


def _fsync_directory(path: Path) -> None:
    if os.name == "nt":
        return
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _write_exclusive_file(path: Path, content: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_BINARY", 0)
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb", closefd=True) as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
    except OSError as error:
        with suppress(OSError):
            path.unlink(missing_ok=True)
        raise AtomicWriteError("Evidence file cannot be written safely.") from error


def _lock_metadata(
    *,
    operation: str,
    pid: int,
    started_at: datetime,
    status: Literal["held", "released"],
    released_at: datetime | None = None,
) -> bytes:
    payload: dict[str, object] = {
        "schema_version": "operation-lock-v1",
        "operation": operation,
        "pid": pid,
        "started_at": started_at.isoformat().replace("+00:00", "Z"),
        "status": status,
    }
    if released_at is not None:
        payload["released_at"] = released_at.isoformat().replace("+00:00", "Z")
    return (
        json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("ascii")


def _read_descriptor(descriptor: int, limit: int) -> bytes:
    os.lseek(descriptor, 0, os.SEEK_SET)
    chunks: list[bytes] = []
    remaining = limit + 1
    while remaining:
        chunk = os.read(descriptor, min(remaining, 4096))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _held_lock_summary(content: bytes) -> str | None:
    if not content or content == b"\0":
        return None
    try:
        payload = json.loads(content.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "lock metadata is unreadable"
    if not isinstance(payload, dict) or payload.get("status") != "held":
        return None
    operation = payload.get("operation")
    pid = payload.get("pid")
    started_at = payload.get("started_at")
    if (
        not isinstance(operation, str)
        or not isinstance(pid, int)
        or isinstance(pid, bool)
        or not isinstance(started_at, str)
    ):
        return "lock metadata is incomplete"
    return f"{operation}, PID {pid}, since {started_at}"


def _replace_descriptor_content(descriptor: int, content: bytes) -> None:
    os.lseek(descriptor, 0, os.SEEK_SET)
    os.ftruncate(descriptor, 0)
    view = memoryview(content)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise OSError("lock metadata write made no progress")
        view = view[written:]
    os.fsync(descriptor)


def _safe_relative_path(value: str) -> tuple[str, ...]:
    normalised = value.replace("\\", "/")
    parts = tuple(normalised.split("/"))
    if (
        not parts
        or any(not part or part in {".", ".."} for part in parts)
        or normalised.startswith("/")
        or "\x00" in normalised
    ):
        raise StorageSafetyError("Receipt-owned relative path is invalid.")
    return parts


class RepositoryStorage:
    """Validated `.receipt/` storage rooted in one resolved repository."""

    def __init__(self, repository_root: Path) -> None:
        try:
            root = repository_root.resolve(strict=True)
        except OSError as error:
            raise StorageSafetyError("Repository root is unavailable.") from error
        if not root.is_dir():
            raise StorageSafetyError("Repository root is not a directory.")
        self.repository_root = root
        self.receipt_directory = root / ".receipt"
        self.active_path = self.receipt_directory / "active.json"
        self.runs_directory = self.receipt_directory / "runs"
        self.evidence_directory = self.receipt_directory / "evidence"
        self.staging_directory = self.receipt_directory / ".staging"
        self.lock_path = self.receipt_directory / "start.lock"
        self.clean_marker_path = self.receipt_directory / "clean.incomplete.json"

    def prepare(self) -> None:
        """Create and validate only Receipt-owned directory components."""
        _ensure_directory(self.receipt_directory, "Receipt storage")
        _ensure_directory(self.runs_directory, "Receipt runs directory")
        _ensure_directory(self.evidence_directory, "Receipt evidence directory")
        _ensure_directory(self.staging_directory, "Receipt staging directory")
        if self.active_path.exists() or self.active_path.is_symlink():
            _validate_regular_file(self.active_path, "Active session")

    @contextmanager
    def operation_lock(self, operation: str) -> Iterator[OperationLockInfo]:
        """Hold the non-blocking cross-platform lock for one mutating operation."""
        if (
            not operation
            or len(operation) > 64
            or not operation.replace("-", "").isalnum()
        ):
            raise StorageLockError("Receipt operation name is invalid.")
        self.prepare()
        flags = os.O_RDWR | os.O_CREAT
        flags |= getattr(os, "O_BINARY", 0)
        try:
            descriptor = os.open(self.lock_path, flags, 0o600)
        except OSError as error:
            raise StorageLockError(
                "Receipt operation lock cannot be opened."
            ) from error
        locked = False
        started_at = datetime.now(UTC)
        pid = os.getpid()
        try:
            file_stat = os.fstat(descriptor)
            path_stat = _safe_lstat(self.lock_path, "Receipt operation lock")
            if not stat.S_ISREG(file_stat.st_mode) or (
                file_stat.st_dev,
                file_stat.st_ino,
            ) != (path_stat.st_dev, path_stat.st_ino):
                raise StorageSafetyError("Receipt operation lock is not a safe file.")
            if file_stat.st_size > _LOCK_MAX_BYTES:
                raise StorageLockError("Receipt operation lock metadata is oversized.")
            prior_content = b""
            if os.name == "nt":
                import msvcrt

                if file_stat.st_size == 0:
                    os.write(descriptor, b"\0")
                    os.fsync(descriptor)
                os.lseek(descriptor, 0, os.SEEK_SET)
                try:
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                except OSError as error:
                    raise StorageLockError(
                        "Another Receipt operation is already running."
                    ) from error
                prior_content = _read_descriptor(descriptor, _LOCK_MAX_BYTES)
            else:
                import fcntl

                prior_content = _read_descriptor(descriptor, _LOCK_MAX_BYTES)
                flock = cast(
                    Callable[[int, int], object],
                    vars(fcntl)["flock"],
                )
                try:
                    flock(
                        descriptor,
                        int(vars(fcntl)["LOCK_EX"]) | int(vars(fcntl)["LOCK_NB"]),
                    )
                except OSError as error:
                    summary = _held_lock_summary(prior_content)
                    detail = f" ({summary})" if summary else ""
                    raise StorageLockError(
                        f"Another Receipt operation is already running{detail}."
                    ) from error
            if len(prior_content) > _LOCK_MAX_BYTES:
                raise StorageLockError("Receipt operation lock metadata is oversized.")
            locked = True
            recovered_stale = _held_lock_summary(prior_content) is not None
            try:
                _replace_descriptor_content(
                    descriptor,
                    _lock_metadata(
                        operation=operation,
                        pid=pid,
                        started_at=started_at,
                        status="held",
                    ),
                )
            except OSError as error:
                raise StorageLockError(
                    "Receipt operation lock metadata cannot be recorded."
                ) from error
            yield OperationLockInfo(
                operation=operation,
                pid=pid,
                started_at=started_at,
                recovered_stale_lock=recovered_stale,
            )
        finally:
            if locked:
                with suppress(OSError):
                    _replace_descriptor_content(
                        descriptor,
                        _lock_metadata(
                            operation=operation,
                            pid=pid,
                            started_at=started_at,
                            status="released",
                            released_at=datetime.now(UTC),
                        ),
                    )
                if os.name == "nt":
                    import msvcrt

                    os.lseek(descriptor, 0, os.SEEK_SET)
                    with suppress(OSError):
                        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    flock = cast(
                        Callable[[int, int], object],
                        vars(fcntl)["flock"],
                    )
                    with suppress(OSError):
                        flock(descriptor, int(vars(fcntl)["LOCK_UN"]))
            os.close(descriptor)

    @contextmanager
    def start_lock(self) -> Iterator[OperationLockInfo]:
        """Compatibility alias for the start operation lock."""
        with self.operation_lock("start") as lock:
            yield lock

    def active_exists(self) -> bool:
        if not self.active_path.exists() and not self.active_path.is_symlink():
            return False
        _validate_regular_file(self.active_path, "Active session")
        return True

    def load_active(self) -> ActiveSession:
        """Load bounded, validated active state without trusting evidence paths."""
        file_stat = _validate_regular_file(self.active_path, "Active session")
        if file_stat.st_size > _ACTIVE_MAX_BYTES:
            raise ActiveSessionReadError("Active session exceeds the size limit.")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(self.active_path, flags)
            with os.fdopen(descriptor, "rb", closefd=True) as active_file:
                opened_stat = os.fstat(active_file.fileno())
                if (
                    opened_stat.st_dev,
                    opened_stat.st_ino,
                ) != (file_stat.st_dev, file_stat.st_ino):
                    raise ActiveSessionReadError(
                        "Active session changed before it could be read."
                    )
                content = active_file.read(_ACTIVE_MAX_BYTES + 1)
        except OSError as error:
            raise ActiveSessionReadError("Active session cannot be read.") from error
        if len(content) > _ACTIVE_MAX_BYTES:
            raise ActiveSessionReadError("Active session exceeds the size limit.")
        try:
            active = ActiveSession.model_validate_json(content)
        except (ValidationError, ValueError) as error:
            raise ActiveSessionReadError("Active session is invalid.") from error
        hash_matches = calculate_active_sha256(active) == active.active_sha256
        if (
            not hash_matches
            and _legacy_active_omits_allow_no_change(content)
            and calculate_active_sha256(
                active,
                legacy_without_allow_no_change=True,
            )
            == active.active_sha256
        ):
            hash_matches = True
        if not hash_matches:
            raise ActiveSessionReadError(
                "Active session integrity hash does not match."
            )
        try:
            self._validate_evidence_directory(
                active.run_id,
                _BASELINE_EVIDENCE_NAMES,
            )
            self.verify_output(active.baseline_execution.stdout)
            self.verify_output(active.baseline_execution.stderr)
        except StorageSafetyError as error:
            raise ActiveSessionReadError(
                "Active-session evidence is missing or corrupted."
            ) from error
        return active

    def create_staging(self, run_id: str) -> EvidenceStaging:
        """Create a new run directory that is not yet visible as final evidence."""
        if _RUN_ID.fullmatch(run_id) is None:
            raise StorageSafetyError("Run ID is invalid.")
        self.prepare()
        directory = self.staging_directory / run_id
        final_directory = self.evidence_directory / run_id
        if (
            directory.exists()
            or directory.is_symlink()
            or final_directory.exists()
            or final_directory.is_symlink()
        ):
            raise AtomicWriteError("Run evidence path already exists.")
        try:
            directory.mkdir(mode=0o700)
        except OSError as error:
            raise AtomicWriteError(
                "Run staging directory cannot be created."
            ) from error
        _ensure_directory(directory, "Run staging directory")
        marker = (
            json.dumps(
                {
                    "schema_version": "incomplete-evidence-v1",
                    "run_id": run_id,
                    "started_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "status": "incomplete",
                },
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("ascii")
        try:
            _write_exclusive_file(directory / _STAGING_MARKER, marker)
        except BaseException:
            with suppress(OSError):
                directory.rmdir()
            raise
        prefix = f".receipt/evidence/{run_id}"
        return EvidenceStaging(
            run_id=run_id,
            directory=directory,
            final_directory=final_directory,
            baseline_stdout=directory / "baseline.stdout.txt",
            baseline_stderr=directory / "baseline.stderr.txt",
            baseline_stdout_reference=f"{prefix}/baseline.stdout.txt",
            baseline_stderr_reference=f"{prefix}/baseline.stderr.txt",
        )

    def create_verification_staging(self, run_id: str) -> VerificationStaging:
        """Create an unpublished directory for all immutable receipt evidence."""
        base = self.create_staging(run_id)
        prefix = f".receipt/evidence/{run_id}"
        return VerificationStaging(
            run_id=base.run_id,
            directory=base.directory,
            final_directory=base.final_directory,
            baseline_stdout=base.baseline_stdout,
            baseline_stderr=base.baseline_stderr,
            verification_stdout=base.directory / "verification.stdout.txt",
            verification_stderr=base.directory / "verification.stderr.txt",
            diff_patch=base.directory / "diff.patch",
            changed_files=base.directory / "changed-files.json",
            baseline_stdout_reference=base.baseline_stdout_reference,
            baseline_stderr_reference=base.baseline_stderr_reference,
            verification_stdout_reference=(f"{prefix}/verification.stdout.txt"),
            verification_stderr_reference=(f"{prefix}/verification.stderr.txt"),
            diff_patch_reference=f"{prefix}/diff.patch",
            changed_files_reference=f"{prefix}/changed-files.json",
        )

    def write_staged_file(
        self,
        staging: VerificationStaging,
        *,
        name: str,
        content: bytes,
    ) -> FileEvidence:
        """Write one bounded-name final artifact into unpublished staging."""
        self._validate_staging(staging)
        paths = {
            "diff.patch": (staging.diff_patch, staging.diff_patch_reference),
            "changed-files.json": (
                staging.changed_files,
                staging.changed_files_reference,
            ),
        }
        try:
            path, reference = paths[name]
        except KeyError as error:
            raise StorageSafetyError("Staged evidence name is invalid.") from error
        _write_exclusive_file(path, content)
        return FileEvidence(
            path=reference,
            sha256=hashlib.sha256(content).hexdigest(),
            bytes=len(content),
        )

    def copy_baseline_output(
        self,
        source: OutputEvidence,
        staging: VerificationStaging,
        *,
        stream: str,
    ) -> OutputEvidence:
        """Copy validated active evidence into a self-contained final run."""
        self._validate_staging(staging)
        self.verify_output(source)
        if stream == "stdout":
            destination = staging.baseline_stdout
            reference = staging.baseline_stdout_reference
        elif stream == "stderr":
            destination = staging.baseline_stderr
            reference = staging.baseline_stderr_reference
        else:
            raise StorageSafetyError("Baseline stream name is invalid.")

        parts = source.path.replace("\\", "/").split("/")
        source_path = self.repository_root.joinpath(*parts)
        source_stat = _validate_regular_file(source_path, "Baseline evidence")
        source_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        source_flags |= getattr(os, "O_NOFOLLOW", 0)
        destination_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        destination_flags |= getattr(os, "O_BINARY", 0)
        digest = hashlib.sha256()
        byte_count = 0
        try:
            source_descriptor = os.open(source_path, source_flags)
            destination_descriptor = os.open(destination, destination_flags, 0o600)
            with (
                os.fdopen(source_descriptor, "rb", closefd=True) as input_file,
                os.fdopen(destination_descriptor, "wb", closefd=True) as output_file,
            ):
                opened_stat = os.fstat(input_file.fileno())
                if (
                    opened_stat.st_dev,
                    opened_stat.st_ino,
                ) != (source_stat.st_dev, source_stat.st_ino):
                    raise StorageSafetyError(
                        "Baseline evidence changed before it could be copied."
                    )
                while True:
                    chunk = input_file.read(64 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    byte_count += len(chunk)
                    output_file.write(chunk)
                output_file.flush()
                os.fsync(output_file.fileno())
        except OSError as error:
            with suppress(OSError):
                destination.unlink(missing_ok=True)
            raise AtomicWriteError("Baseline evidence cannot be copied.") from error
        if (
            byte_count != source.bytes
            or digest.hexdigest() != source.sha256
            or source_stat.st_size != byte_count
        ):
            with suppress(OSError):
                destination.unlink(missing_ok=True)
            raise StorageSafetyError("Baseline evidence changed while being copied.")
        return source.model_copy(update={"path": reference})

    def commit_evidence(
        self,
        staging: EvidenceStaging | VerificationStaging,
    ) -> None:
        """Atomically rename one complete staged evidence directory into place."""
        self._validate_staging(staging)
        expected = set(_BASELINE_EVIDENCE_NAMES)
        if isinstance(staging, VerificationStaging):
            expected = set(_FINAL_EVIDENCE_NAMES)
        expected.add(_STAGING_MARKER)
        try:
            entries = tuple(staging.directory.iterdir())
        except OSError as error:
            raise AtomicWriteError("Staged evidence cannot be listed.") from error
        actual: set[str] = set()
        for child in entries:
            child_stat = _safe_lstat(child, "Staged evidence")
            if not stat.S_ISREG(child_stat.st_mode):
                raise StorageSafetyError("Run staging contains a non-regular entry.")
            actual.add(child.name)
        if actual != expected:
            raise AtomicWriteError("Run staging is incomplete or has unexpected files.")
        if staging.final_directory.exists() or staging.final_directory.is_symlink():
            raise AtomicWriteError("Final evidence directory already exists.")
        try:
            (staging.directory / _STAGING_MARKER).unlink()
            _fsync_directory(staging.directory)
            os.rename(staging.directory, staging.final_directory)
        except OSError as error:
            raise AtomicWriteError(
                "Evidence cannot be committed atomically."
            ) from error
        _fsync_directory(self.evidence_directory)

    def discard_staging(
        self,
        staging: EvidenceStaging | VerificationStaging,
    ) -> None:
        """Remove only a validated, unpublished run staging directory."""
        if not staging.directory.exists() and not staging.directory.is_symlink():
            return
        self._validate_staging(staging)
        try:
            for child in staging.directory.iterdir():
                child_stat = _safe_lstat(child, "Staged evidence")
                allowed = {
                    "baseline.stdout.txt",
                    "baseline.stderr.txt",
                    _STAGING_MARKER,
                }
                if isinstance(staging, VerificationStaging):
                    allowed.update(
                        {
                            "verification.stdout.txt",
                            "verification.stderr.txt",
                            "diff.patch",
                            "changed-files.json",
                        }
                    )
                if child.name not in allowed or not stat.S_ISREG(child_stat.st_mode):
                    raise StorageSafetyError(
                        "Run staging contains an unexpected entry."
                    )
                child.unlink()
            staging.directory.rmdir()
        except OSError as error:
            raise AtomicWriteError(
                "Incomplete staging evidence cannot be removed."
            ) from error

    def _validate_staging(
        self,
        staging: EvidenceStaging | VerificationStaging,
    ) -> None:
        expected = self.staging_directory / staging.run_id
        expected_final = self.evidence_directory / staging.run_id
        if (
            _RUN_ID.fullmatch(staging.run_id) is None
            or staging.directory != expected
            or staging.final_directory != expected_final
        ):
            raise StorageSafetyError("Run staging path is invalid.")
        _ensure_directory(self.staging_directory, "Receipt staging directory")
        file_stat = _safe_lstat(staging.directory, "Run staging directory")
        if not stat.S_ISDIR(file_stat.st_mode):
            raise StorageSafetyError("Run staging path is not a directory.")

    def _validate_evidence_directory(
        self,
        run_id: str,
        expected_names: frozenset[str],
    ) -> None:
        if _RUN_ID.fullmatch(run_id) is None:
            raise StorageSafetyError("Evidence run ID is invalid.")
        directory = self.evidence_directory / run_id
        directory_stat = _safe_lstat(directory, "Run evidence directory")
        if not stat.S_ISDIR(directory_stat.st_mode):
            raise StorageSafetyError("Run evidence path is not a directory.")
        try:
            entries = tuple(directory.iterdir())
        except OSError as error:
            raise StorageSafetyError("Run evidence cannot be listed.") from error
        actual: set[str] = set()
        for child in entries:
            child_stat = _safe_lstat(child, "Run evidence entry")
            if not stat.S_ISREG(child_stat.st_mode):
                raise StorageSafetyError("Run evidence contains a non-regular entry.")
            actual.add(child.name)
        if actual != set(expected_names):
            raise StorageSafetyError(
                "Run evidence is incomplete or contains an unexpected file."
            )

    def _verify_evidence_file(
        self,
        reference: str,
        expected_sha256: str,
        expected_bytes: int,
        allowed_names: set[str],
    ) -> None:
        relative = reference.replace("\\", "/")
        expected_parts = relative.split("/")
        if (
            len(expected_parts) != 4
            or expected_parts[0] != ".receipt"
            or expected_parts[1] != "evidence"
            or _RUN_ID.fullmatch(expected_parts[2]) is None
            or expected_parts[3] not in allowed_names
        ):
            raise StorageSafetyError("Evidence reference is invalid.")
        for directory, description in (
            (self.receipt_directory, "Receipt storage"),
            (self.evidence_directory, "Receipt evidence directory"),
            (
                self.evidence_directory / expected_parts[2],
                "Run evidence directory",
            ),
        ):
            directory_stat = _safe_lstat(directory, description)
            if not stat.S_ISDIR(directory_stat.st_mode):
                raise StorageSafetyError(f"{description} is not a directory.")
        path = self.repository_root.joinpath(*expected_parts)
        file_stat = _validate_regular_file(path, "Evidence file")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        digest = hashlib.sha256()
        byte_count = 0
        try:
            descriptor = os.open(path, flags)
            with os.fdopen(descriptor, "rb", closefd=True) as output:
                opened_stat = os.fstat(output.fileno())
                if (
                    opened_stat.st_dev,
                    opened_stat.st_ino,
                ) != (file_stat.st_dev, file_stat.st_ino):
                    raise StorageSafetyError("Evidence changed before verification.")
                while True:
                    chunk = output.read(64 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    byte_count += len(chunk)
        except OSError as error:
            raise StorageSafetyError("Evidence cannot be verified.") from error
        if (
            file_stat.st_size != byte_count
            or expected_bytes != byte_count
            or expected_sha256 != digest.hexdigest()
        ):
            raise StorageSafetyError("Evidence hash or size does not match.")

    def verify_output(self, evidence: OutputEvidence) -> None:
        """Recompute one committed command-output digest."""
        self._verify_evidence_file(
            evidence.path,
            evidence.sha256,
            evidence.bytes,
            {
                "baseline.stdout.txt",
                "baseline.stderr.txt",
                "verification.stdout.txt",
                "verification.stderr.txt",
            },
        )

    def verify_file_evidence(self, evidence: FileEvidence) -> None:
        """Recompute one committed diff or changed-file manifest digest."""
        self._verify_evidence_file(
            evidence.path,
            evidence.sha256,
            evidence.bytes,
            {"diff.patch", "changed-files.json"},
        )

    def write_active(self, session: ActiveSession) -> None:
        """Atomically replace `active.json` after all evidence is verified."""
        self.prepare()
        try:
            session = ActiveSession.model_validate(session.model_dump(mode="python"))
        except ValidationError as error:
            raise AtomicWriteError("Active session model is invalid.") from error
        if calculate_active_sha256(session) != session.active_sha256:
            raise AtomicWriteError("Active session integrity hash does not match.")
        self._validate_evidence_directory(
            session.run_id,
            _BASELINE_EVIDENCE_NAMES,
        )
        self.verify_output(session.baseline_execution.stdout)
        self.verify_output(session.baseline_execution.stderr)
        if self.active_path.exists() or self.active_path.is_symlink():
            _validate_regular_file(self.active_path, "Active session")
        payload = (
            json.dumps(
                session.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        if len(payload) > _ACTIVE_MAX_BYTES:
            raise AtomicWriteError("Active session exceeds the size limit.")
        temporary = self.receipt_directory / (
            f".active.{session.run_id}.{secrets.token_hex(4)}.tmp"
        )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_BINARY", 0)
        try:
            descriptor = os.open(temporary, flags, 0o600)
            with os.fdopen(descriptor, "wb", closefd=True) as active_file:
                active_file.write(payload)
                active_file.flush()
                os.fsync(active_file.fileno())
            os.replace(temporary, self.active_path)
            _fsync_directory(self.receipt_directory)
        except OSError as error:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
            raise AtomicWriteError(
                "Active session cannot be written atomically."
            ) from error

    def verify_receipt_evidence(self, receipt: ReceiptV1) -> None:
        """Verify every immutable evidence reference required by a receipt."""
        self._validate_evidence_directory(receipt.run_id, _FINAL_EVIDENCE_NAMES)
        for output in (
            receipt.baseline.execution.stdout,
            receipt.baseline.execution.stderr,
            receipt.verification.execution.stdout,
            receipt.verification.execution.stderr,
        ):
            self.verify_output(output)
        self.verify_file_evidence(receipt.change.diff)
        self.verify_file_evidence(receipt.change.changed_files)

    def _validate_receipt_storage_for_read(self) -> None:
        try:
            for path, description in (
                (self.receipt_directory, "Receipt storage"),
                (self.runs_directory, "Receipt runs directory"),
                (self.evidence_directory, "Receipt evidence directory"),
            ):
                file_stat = _safe_lstat(path, description)
                if not stat.S_ISDIR(file_stat.st_mode):
                    raise StorageSafetyError(f"{description} is not a directory.")
        except StorageSafetyError as error:
            raise ReceiptReadError(
                "Receipt storage is unavailable or unsafe."
            ) from error

    def write_receipt(self, receipt: ReceiptV1) -> Path:
        """Publish a final receipt once, without replacing an existing run."""
        self.prepare()
        try:
            receipt = ReceiptV1.model_validate(receipt.model_dump(mode="python"))
        except ValidationError as error:
            raise AtomicWriteError("Receipt model is invalid.") from error
        if (
            receipt.allow_no_change is None
            or receipt.repository_change_detected is None
        ):
            raise AtomicWriteError(
                "New receipts must record the repository-change decision."
            )
        if calculate_receipt_sha256(receipt) != receipt.receipt_sha256:
            raise AtomicWriteError("Receipt integrity hash does not match.")
        self.verify_receipt_evidence(receipt)
        final_path = self.runs_directory / f"{receipt.run_id}.json"
        if final_path.exists() or final_path.is_symlink():
            raise AtomicWriteError("Final receipt already exists.")
        payload = (
            json.dumps(
                receipt.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        if len(payload) > _RECEIPT_MAX_BYTES:
            raise AtomicWriteError("Receipt exceeds the size limit.")
        temporary = self.runs_directory / (
            f".{receipt.run_id}.{secrets.token_hex(4)}.tmp"
        )
        _write_exclusive_file(temporary, payload)
        try:
            if os.name == "nt":
                os.rename(temporary, final_path)
            else:
                os.link(temporary, final_path)
                temporary.unlink()
            _fsync_directory(self.runs_directory)
        except OSError as error:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
            raise AtomicWriteError("Receipt cannot be published immutably.") from error
        return final_path

    def _read_receipt_path(self, path: Path) -> ReceiptV1:
        file_stat = _validate_regular_file(path, "Receipt")
        if file_stat.st_size > _RECEIPT_MAX_BYTES:
            raise ReceiptReadError("Receipt exceeds the size limit.")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
            with os.fdopen(descriptor, "rb", closefd=True) as receipt_file:
                opened_stat = os.fstat(receipt_file.fileno())
                if (
                    opened_stat.st_dev,
                    opened_stat.st_ino,
                ) != (file_stat.st_dev, file_stat.st_ino):
                    raise ReceiptReadError("Receipt changed before it could be read.")
                content = receipt_file.read(_RECEIPT_MAX_BYTES + 1)
        except OSError as error:
            raise ReceiptReadError("Receipt cannot be read.") from error
        if len(content) > _RECEIPT_MAX_BYTES:
            raise ReceiptReadError("Receipt exceeds the size limit.")
        try:
            receipt = ReceiptV1.model_validate_json(content)
        except (ValidationError, ValueError) as error:
            raise ReceiptReadError("Receipt JSON is invalid.") from error
        if path.name != f"{receipt.run_id}.json":
            raise ReceiptReadError("Receipt filename and run ID do not agree.")
        hash_matches = calculate_receipt_sha256(receipt) == receipt.receipt_sha256
        if (
            not hash_matches
            and _legacy_receipt_omits_change_requirement(content)
            and calculate_receipt_sha256(
                receipt,
                legacy_without_change_requirement=True,
            )
            == receipt.receipt_sha256
        ):
            hash_matches = True
        if not hash_matches:
            raise ReceiptReadError("Receipt integrity hash does not match.")
        try:
            self.verify_receipt_evidence(receipt)
        except StorageSafetyError as error:
            raise ReceiptReadError(
                "Receipt evidence is missing or corrupted."
            ) from error
        return receipt

    def load_receipt(self, run_id: str) -> ReceiptV1:
        """Load one exact immutable receipt and verify all of its evidence."""
        if _RUN_ID.fullmatch(run_id) is None:
            raise ReceiptReadError("Run ID is invalid.")
        self._validate_receipt_storage_for_read()
        path = self.runs_directory / f"{run_id}.json"
        if not path.exists() and not path.is_symlink():
            raise ReceiptReadError(f"Receipt run was not found: {run_id}")
        return self._read_receipt_path(path)

    def load_latest_receipt(self) -> ReceiptV1:
        """Load the lexically newest sortable run, failing closed if invalid."""
        self._validate_receipt_storage_for_read()
        run_ids: list[str] = []
        try:
            entries = tuple(self.runs_directory.iterdir())
        except OSError as error:
            raise ReceiptReadError("Receipt runs cannot be listed.") from error
        for path in entries:
            if path.name.startswith("."):
                if _RECEIPT_TEMP.fullmatch(path.name):
                    _validate_regular_file(path, "Incomplete receipt")
                    continue
                raise ReceiptReadError("Receipt runs contain an unexpected entry.")
            if path.suffix != ".json":
                raise ReceiptReadError("Receipt runs contain an unexpected entry.")
            run_id = path.stem
            if _RUN_ID.fullmatch(run_id) is None:
                raise ReceiptReadError("Receipt runs contain an invalid filename.")
            _validate_regular_file(path, "Receipt")
            run_ids.append(run_id)
        if not run_ids:
            raise ReceiptReadError("No final receipts exist.")
        receipts = tuple(self.load_receipt(run_id) for run_id in run_ids)
        return max(receipts, key=lambda item: (item.completed_at, item.run_id))

    def _relative_storage_path(self, path: Path) -> str:
        try:
            relative = path.relative_to(self.receipt_directory)
        except ValueError as error:
            raise StorageSafetyError(
                "Receipt-owned path is outside storage."
            ) from error
        value = relative.as_posix()
        _safe_relative_path(value)
        return value

    def _optional_directory(self, path: Path, description: str) -> bool:
        if not path.exists() and not path.is_symlink():
            return False
        file_stat = _safe_lstat(path, description)
        if not stat.S_ISDIR(file_stat.st_mode):
            raise StorageSafetyError(f"{description} is not a directory.")
        return True

    def _scan_flat_directory(
        self,
        directory: Path,
        *,
        allowed_names: frozenset[str],
        unknown: list[str],
    ) -> int:
        total = 0
        try:
            entries = tuple(directory.iterdir())
        except OSError as error:
            raise StorageSafetyError(
                "Receipt-owned directory cannot be listed."
            ) from error
        for child in entries:
            child_stat = _safe_lstat(child, "Receipt-owned entry")
            if child.name not in allowed_names or not stat.S_ISREG(child_stat.st_mode):
                unknown.append(self._relative_storage_path(child))
                continue
            total += child_stat.st_size
        return total

    def inspect_storage(self) -> StorageInventory:
        """Inventory local data without creating, changing, or repairing anything."""
        if (
            not self.receipt_directory.exists()
            and not self.receipt_directory.is_symlink()
        ):
            return StorageInventory(
                exists=False,
                active_status="absent",
                active_run_id=None,
                run_ids=(),
                valid_run_ids=(),
                corrupt_run_ids=(),
                evidence_run_ids=(),
                orphan_evidence_run_ids=(),
                staging_run_ids=(),
                temporary_paths=(),
                interrupted_clean=False,
                unknown_paths=(),
                evidence_bytes=0,
            )
        receipt_stat = _safe_lstat(self.receipt_directory, "Receipt storage")
        if not stat.S_ISDIR(receipt_stat.st_mode):
            raise StorageSafetyError("Receipt storage is not a directory.")

        active_status: Literal["absent", "valid", "corrupt"] = "absent"
        active_run_id: str | None = None
        run_ids: list[str] = []
        valid_run_ids: list[str] = []
        corrupt_run_ids: list[str] = []
        evidence_run_ids: list[str] = []
        staging_run_ids: list[str] = []
        temporary_paths: list[str] = []
        unknown: list[str] = []
        evidence_bytes = 0
        interrupted_clean = False

        try:
            top_entries = tuple(self.receipt_directory.iterdir())
        except OSError as error:
            raise StorageSafetyError("Receipt storage cannot be listed.") from error
        for path in top_entries:
            path_stat = _safe_lstat(path, "Receipt storage entry")
            name = path.name
            if name == "active.json":
                if not stat.S_ISREG(path_stat.st_mode):
                    unknown.append(name)
                    continue
                try:
                    active = self.load_active()
                except (ActiveSessionReadError, StorageSafetyError):
                    active_status = "corrupt"
                else:
                    active_status = "valid"
                    active_run_id = active.run_id
                continue
            if name in {"runs", "evidence", ".staging"}:
                if not stat.S_ISDIR(path_stat.st_mode):
                    unknown.append(name)
                continue
            if name == "start.lock":
                if not stat.S_ISREG(path_stat.st_mode):
                    unknown.append(name)
                continue
            if name == "clean.incomplete.json":
                if stat.S_ISREG(path_stat.st_mode):
                    interrupted_clean = True
                else:
                    unknown.append(name)
                continue
            if _ACTIVE_TEMP.fullmatch(name) or _CLEAN_TEMP.fullmatch(name):
                if stat.S_ISREG(path_stat.st_mode):
                    temporary_paths.append(name)
                else:
                    unknown.append(name)
                continue
            unknown.append(name)

        if self._optional_directory(self.runs_directory, "Receipt runs directory"):
            try:
                run_entries = tuple(self.runs_directory.iterdir())
            except OSError as error:
                raise StorageSafetyError("Receipt runs cannot be listed.") from error
            for path in run_entries:
                path_stat = _safe_lstat(path, "Receipt run entry")
                match = re.fullmatch(rf"({_RUN_ID_BODY})\.json", path.name)
                if match is not None and stat.S_ISREG(path_stat.st_mode):
                    run_id = match.group(1)
                    run_ids.append(run_id)
                    try:
                        self._read_receipt_path(path)
                    except (ReceiptReadError, StorageSafetyError):
                        corrupt_run_ids.append(run_id)
                    else:
                        valid_run_ids.append(run_id)
                    continue
                if _RECEIPT_TEMP.fullmatch(path.name) and stat.S_ISREG(
                    path_stat.st_mode
                ):
                    temporary_paths.append(self._relative_storage_path(path))
                    continue
                unknown.append(self._relative_storage_path(path))

        if self._optional_directory(
            self.evidence_directory,
            "Receipt evidence directory",
        ):
            try:
                evidence_entries = tuple(self.evidence_directory.iterdir())
            except OSError as error:
                raise StorageSafetyError(
                    "Receipt evidence cannot be listed."
                ) from error
            for directory in evidence_entries:
                directory_stat = _safe_lstat(directory, "Evidence run entry")
                if _RUN_ID.fullmatch(directory.name) is None or not stat.S_ISDIR(
                    directory_stat.st_mode
                ):
                    unknown.append(self._relative_storage_path(directory))
                    continue
                evidence_run_ids.append(directory.name)
                evidence_bytes += self._scan_flat_directory(
                    directory,
                    allowed_names=_FINAL_EVIDENCE_NAMES,
                    unknown=unknown,
                )

        if self._optional_directory(
            self.staging_directory,
            "Receipt staging directory",
        ):
            try:
                staging_entries = tuple(self.staging_directory.iterdir())
            except OSError as error:
                raise StorageSafetyError("Receipt staging cannot be listed.") from error
            staging_names = frozenset((*_FINAL_EVIDENCE_NAMES, _STAGING_MARKER))
            for directory in staging_entries:
                directory_stat = _safe_lstat(directory, "Staging run entry")
                if _RUN_ID.fullmatch(directory.name) is None or not stat.S_ISDIR(
                    directory_stat.st_mode
                ):
                    unknown.append(self._relative_storage_path(directory))
                    continue
                staging_run_ids.append(directory.name)
                evidence_bytes += self._scan_flat_directory(
                    directory,
                    allowed_names=staging_names,
                    unknown=unknown,
                )

        referenced_ids = set(run_ids)
        if active_run_id is not None:
            referenced_ids.add(active_run_id)
        orphan_evidence = sorted(set(evidence_run_ids) - referenced_ids)
        return StorageInventory(
            exists=True,
            active_status=active_status,
            active_run_id=active_run_id,
            run_ids=tuple(sorted(run_ids)),
            valid_run_ids=tuple(sorted(valid_run_ids)),
            corrupt_run_ids=tuple(sorted(corrupt_run_ids)),
            evidence_run_ids=tuple(sorted(evidence_run_ids)),
            orphan_evidence_run_ids=tuple(orphan_evidence),
            staging_run_ids=tuple(sorted(staging_run_ids)),
            temporary_paths=tuple(sorted(temporary_paths)),
            interrupted_clean=interrupted_clean,
            unknown_paths=tuple(sorted(set(unknown))),
            evidence_bytes=evidence_bytes,
        )

    def _clean_target(self, path: Path, *, directory: bool) -> CleanTarget:
        file_stat = _safe_lstat(path, "Clean target")
        expected = (
            stat.S_ISDIR(file_stat.st_mode)
            if directory
            else stat.S_ISREG(file_stat.st_mode)
        )
        if not expected:
            raise StorageCleanupError("Clean target has an unexpected type.")
        return CleanTarget(
            relative_path=self._relative_storage_path(path),
            is_directory=directory,
            device=file_stat.st_dev,
            inode=file_stat.st_ino,
            size=file_stat.st_size,
            modified_ns=file_stat.st_mtime_ns,
        )

    def _collect_flat_clean_targets(
        self,
        directory: Path,
        *,
        allowed_names: frozenset[str],
    ) -> tuple[CleanTarget, ...]:
        if not directory.exists() and not directory.is_symlink():
            return ()
        directory_stat = _safe_lstat(directory, "Clean directory")
        if not stat.S_ISDIR(directory_stat.st_mode):
            raise StorageCleanupError("Clean target is not a directory.")
        try:
            children = tuple(directory.iterdir())
        except OSError as error:
            raise StorageCleanupError("Clean target cannot be listed.") from error
        targets: list[CleanTarget] = []
        for child in sorted(children, key=lambda item: item.name):
            child_stat = _safe_lstat(child, "Clean target entry")
            if child.name not in allowed_names or not stat.S_ISREG(child_stat.st_mode):
                relative = self._relative_storage_path(child)
                raise StorageCleanupError(
                    f"Cleanup refused: unknown or unsafe entry {relative!r}."
                )
            targets.append(self._clean_target(child, directory=False))
        targets.append(self._clean_target(directory, directory=True))
        return tuple(targets)

    def plan_clean(
        self,
        *,
        scope: Literal["all", "active-only", "run"],
        run_id: str | None = None,
    ) -> CleanPlan:
        """Build an exact identity-bound plan without modifying storage."""
        inventory = self.inspect_storage()
        if not inventory.exists:
            return CleanPlan(
                scope=scope,
                run_id=run_id,
                targets=(),
                active_count=0,
                run_count=0,
                incomplete_count=0,
                evidence_bytes=0,
            )
        if scope == "run":
            if run_id is None or _RUN_ID.fullmatch(run_id) is None:
                raise StorageCleanupError("Run ID is invalid.")
        elif run_id is not None:
            raise StorageCleanupError("A run ID is valid only for run cleanup.")

        targets: list[CleanTarget] = []
        active_count = 0
        run_count = 0
        if scope == "active-only":
            if self.active_path.exists() or self.active_path.is_symlink():
                targets.append(self._clean_target(self.active_path, directory=False))
                active_count = 1
                if inventory.active_run_id is not None:
                    targets.extend(
                        self._collect_flat_clean_targets(
                            self.evidence_directory / inventory.active_run_id,
                            allowed_names=_BASELINE_EVIDENCE_NAMES,
                        )
                    )
        elif scope == "run":
            assert run_id is not None
            receipt_path = self.runs_directory / f"{run_id}.json"
            evidence_path = self.evidence_directory / run_id
            receipt_exists = receipt_path.exists() or receipt_path.is_symlink()
            evidence_exists = evidence_path.exists() or evidence_path.is_symlink()
            if not receipt_exists and not evidence_exists:
                raise StorageCleanupError(f"Receipt run was not found: {run_id}")
            if receipt_exists:
                targets.append(self._clean_target(receipt_path, directory=False))
                run_count = 1
            targets.extend(
                self._collect_flat_clean_targets(
                    evidence_path,
                    allowed_names=_FINAL_EVIDENCE_NAMES,
                )
            )
        else:
            if inventory.unknown_paths:
                first = inventory.unknown_paths[0]
                raise StorageCleanupError(
                    f"Cleanup refused: unknown Receipt entry {first!r}."
                )
            if self.active_path.exists() or self.active_path.is_symlink():
                targets.append(self._clean_target(self.active_path, directory=False))
                active_count = 1
            if self._optional_directory(self.runs_directory, "Receipt runs directory"):
                for path in sorted(
                    self.runs_directory.iterdir(),
                    key=lambda item: item.name,
                ):
                    targets.append(self._clean_target(path, directory=False))
                    if path.name.endswith(".json") and not path.name.startswith("."):
                        run_count += 1
            for path in sorted(
                self.receipt_directory.iterdir(),
                key=lambda item: item.name,
            ):
                if _ACTIVE_TEMP.fullmatch(path.name) or _CLEAN_TEMP.fullmatch(
                    path.name
                ):
                    targets.append(self._clean_target(path, directory=False))
            if self._optional_directory(
                self.evidence_directory,
                "Receipt evidence directory",
            ):
                for directory in sorted(
                    self.evidence_directory.iterdir(),
                    key=lambda item: item.name,
                ):
                    targets.extend(
                        self._collect_flat_clean_targets(
                            directory,
                            allowed_names=_FINAL_EVIDENCE_NAMES,
                        )
                    )
            if self._optional_directory(
                self.staging_directory,
                "Receipt staging directory",
            ):
                staging_names = frozenset((*_FINAL_EVIDENCE_NAMES, _STAGING_MARKER))
                for directory in sorted(
                    self.staging_directory.iterdir(),
                    key=lambda item: item.name,
                ):
                    targets.extend(
                        self._collect_flat_clean_targets(
                            directory,
                            allowed_names=staging_names,
                        )
                    )
        return CleanPlan(
            scope=scope,
            run_id=run_id,
            targets=tuple(targets),
            active_count=active_count,
            run_count=run_count,
            incomplete_count=inventory.incomplete_count,
            evidence_bytes=sum(
                target.size for target in targets if not target.is_directory
            ),
        )

    def _validate_clean_ancestors(self, path: Path) -> None:
        receipt_stat = _safe_lstat(self.receipt_directory, "Receipt storage")
        if not stat.S_ISDIR(receipt_stat.st_mode):
            raise StorageCleanupError("Receipt storage is not a directory.")
        relative = path.relative_to(self.receipt_directory)
        current = self.receipt_directory
        for part in relative.parts[:-1]:
            current = current / part
            current_stat = _safe_lstat(current, "Clean target parent")
            if not stat.S_ISDIR(current_stat.st_mode):
                raise StorageCleanupError("Clean target parent is not a directory.")

    def _write_clean_marker(self, plan: CleanPlan) -> None:
        payload = (
            json.dumps(
                {
                    "schema_version": "clean-v1",
                    "status": "incomplete",
                    "scope": plan.scope,
                    "run_id": plan.run_id,
                    "pid": os.getpid(),
                    "started_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    "targets": [target.relative_path for target in plan.targets],
                },
                ensure_ascii=True,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("ascii")
        if len(payload) > _CLEAN_MARKER_MAX_BYTES:
            raise StorageCleanupError("Clean plan exceeds the recovery marker limit.")
        temporary = self.receipt_directory / f".clean.{secrets.token_hex(4)}.tmp"
        try:
            _write_exclusive_file(temporary, payload)
        except AtomicWriteError as error:
            raise StorageCleanupError(
                "Clean recovery marker cannot be staged."
            ) from error
        try:
            if self.clean_marker_path.exists() or self.clean_marker_path.is_symlink():
                _validate_regular_file(
                    self.clean_marker_path,
                    "Incomplete clean marker",
                )
            os.replace(temporary, self.clean_marker_path)
            _fsync_directory(self.receipt_directory)
        except OSError as error:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
            raise StorageCleanupError(
                "Clean recovery marker cannot be written atomically."
            ) from error

    def execute_clean(self, plan: CleanPlan) -> CleanResult:
        """Execute a previously rendered plan, leaving a marker on interruption."""
        self._write_clean_marker(plan)
        files_deleted = 0
        directories_deleted = 0
        bytes_deleted = 0
        for target in plan.targets:
            parts = _safe_relative_path(target.relative_path)
            path = self.receipt_directory.joinpath(*parts)
            self._validate_clean_ancestors(path)
            try:
                current = _safe_lstat(path, "Clean target")
            except StorageSafetyError as error:
                raise StorageCleanupError(
                    f"Clean target changed: {target.relative_path!r}."
                ) from error
            identity = (
                (current.st_dev, current.st_ino)
                if target.is_directory
                else (
                    current.st_dev,
                    current.st_ino,
                    current.st_size,
                    current.st_mtime_ns,
                )
            )
            expected = (
                (target.device, target.inode)
                if target.is_directory
                else (
                    target.device,
                    target.inode,
                    target.size,
                    target.modified_ns,
                )
            )
            if identity != expected:
                raise StorageCleanupError(
                    f"Clean target changed: {target.relative_path!r}."
                )
            if target.is_directory != stat.S_ISDIR(current.st_mode):
                raise StorageCleanupError(
                    f"Clean target type changed: {target.relative_path!r}."
                )
            try:
                if target.is_directory:
                    path.rmdir()
                    directories_deleted += 1
                else:
                    path.unlink()
                    files_deleted += 1
                    bytes_deleted += target.size
            except OSError as error:
                raise StorageCleanupError(
                    "Cleanup was interrupted while removing "
                    f"{target.relative_path!r}; the recovery marker was retained."
                ) from error
        try:
            _validate_regular_file(
                self.clean_marker_path,
                "Incomplete clean marker",
            )
            self.clean_marker_path.unlink()
            _fsync_directory(self.receipt_directory)
        except (OSError, StorageSafetyError) as error:
            raise StorageCleanupError(
                "Cleanup completed, but its recovery marker could not be removed."
            ) from error
        return CleanResult(
            files_deleted=files_deleted,
            directories_deleted=directories_deleted,
            bytes_deleted=bytes_deleted,
        )


__all__ = [
    "CleanPlan",
    "CleanResult",
    "CleanTarget",
    "EvidenceStaging",
    "OperationLockInfo",
    "RepositoryStorage",
    "StorageInventory",
    "VerificationStaging",
    "generate_run_id",
]
