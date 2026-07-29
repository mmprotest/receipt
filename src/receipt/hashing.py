"""Canonical JSON and working-tree fingerprint helpers."""

import hashlib
import json
import re
from collections.abc import Mapping, Sequence

from receipt.errors import FingerprintInputError
from receipt.models import (
    FINGERPRINT_SCHEMA_VERSION,
    ActiveSession,
    GitStatus,
    ReceiptV1,
    TrackedDiff,
    TrackedDiffKind,
    UntrackedFileRecord,
    WorkingTreeFingerprint,
    WorkingTreeSnapshot,
)

_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")


def sha256_bytes(content: bytes) -> str:
    """Return the lowercase SHA-256 hex digest for exact bytes."""
    return hashlib.sha256(content).hexdigest()


def canonical_json_bytes(value: object) -> bytes:
    """Serialise JSON deterministically as compact UTF-8."""
    return json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _validate_repository_path(path: str) -> None:
    if (
        not path
        or path.startswith(("/", "\\"))
        or "\\" in path
        or _WINDOWS_DRIVE.match(path)
    ):
        raise FingerprintInputError(
            f"Fingerprint path is not normalised and relative: {path!r}"
        )
    if any(part in {"", ".", ".."} for part in path.split("/")):
        raise FingerprintInputError(
            f"Fingerprint path contains an unsafe component: {path!r}"
        )
    try:
        path.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise FingerprintInputError(
            f"Fingerprint path is not valid UTF-8: {path!r}"
        ) from error


def _validate_diff(diff: TrackedDiff, expected_kind: TrackedDiffKind) -> None:
    if diff.kind is not expected_kind:
        raise FingerprintInputError(
            f"Expected {expected_kind.value} diff, received {diff.kind.value}."
        )
    if len(diff.patch) != diff.byte_count:
        raise FingerprintInputError(
            f"{expected_kind.value.capitalize()} diff byte count does not match."
        )
    if sha256_bytes(diff.patch) != diff.sha256:
        raise FingerprintInputError(
            f"{expected_kind.value.capitalize()} diff digest does not match."
        )


def _status_payload(status: GitStatus) -> dict[str, object]:
    _validate_repository_path(status.path)
    if status.previous_path is not None:
        _validate_repository_path(status.previous_path)
    return {
        "conflict_modes": (
            list(status.conflict_modes) if status.conflict_modes is not None else None
        ),
        "conflict_oids": (
            list(status.conflict_oids) if status.conflict_oids is not None else None
        ),
        "head_mode": status.head_mode,
        "head_oid": status.head_oid,
        "index_mode": status.index_mode,
        "index_oid": status.index_oid,
        "index_status": (
            status.index_status.value if status.index_status is not None else None
        ),
        "path": status.path,
        "previous_path": status.previous_path,
        "rename_score": status.rename_score,
        "submodule": status.submodule,
        "untracked": status.untracked,
        "worktree_mode": status.worktree_mode,
        "worktree_status": (
            status.worktree_status.value if status.worktree_status is not None else None
        ),
    }


def _untracked_payload(record: UntrackedFileRecord) -> dict[str, object]:
    _validate_repository_path(record.path)
    return {
        "content_sha256": record.content_sha256,
        "kind": record.kind.value,
        "mode": record.mode,
        "path": record.path,
        "size_bytes": record.size_bytes,
    }


def _assert_unique_paths(
    records: Sequence[UntrackedFileRecord],
) -> None:
    paths = [record.path for record in records]
    if len(paths) != len(set(paths)):
        raise FingerprintInputError("Fingerprint input contains duplicate paths.")


def _assert_unique_statuses(records: Sequence[GitStatus]) -> None:
    keys = [(record.path, record.untracked) for record in records]
    if len(keys) != len(set(keys)):
        raise FingerprintInputError(
            "Fingerprint input contains duplicate Git status records."
        )


def canonical_fingerprint_payload(
    snapshot: WorkingTreeSnapshot,
) -> dict[str, object]:
    """Build the complete location- and time-independent fingerprint payload."""
    _validate_diff(snapshot.staged_diff, TrackedDiffKind.STAGED)
    _validate_diff(snapshot.unstaged_diff, TrackedDiffKind.UNSTAGED)

    sorted_statuses = tuple(
        sorted(
            snapshot.statuses,
            key=lambda item: (
                item.path.encode("utf-8"),
                (item.previous_path or "").encode("utf-8"),
            ),
        )
    )
    sorted_untracked = tuple(
        sorted(snapshot.untracked_files, key=lambda item: item.path.encode("utf-8"))
    )
    _assert_unique_statuses(sorted_statuses)
    _assert_unique_paths(sorted_untracked)

    status_untracked = {status.path for status in sorted_statuses if status.untracked}
    record_untracked = {record.path for record in sorted_untracked}
    if status_untracked != record_untracked:
        raise FingerprintInputError(
            "Untracked status paths do not match untracked content records."
        )

    return {
        "base_sha": snapshot.identity.head_sha,
        "schema_version": FINGERPRINT_SCHEMA_VERSION,
        "staged_diff": {
            "byte_count": snapshot.staged_diff.byte_count,
            "sha256": snapshot.staged_diff.sha256,
        },
        "statuses": [_status_payload(status) for status in sorted_statuses],
        "unstaged_diff": {
            "byte_count": snapshot.unstaged_diff.byte_count,
            "sha256": snapshot.unstaged_diff.sha256,
        },
        "untracked_files": [_untracked_payload(record) for record in sorted_untracked],
    }


def fingerprint_working_tree(
    snapshot: WorkingTreeSnapshot,
) -> WorkingTreeFingerprint:
    """Create the v1 SHA-256 fingerprint for a captured working-tree snapshot."""
    canonical = canonical_json_bytes(canonical_fingerprint_payload(snapshot))
    return WorkingTreeFingerprint(
        schema_version="working-tree-v1",
        algorithm="sha256",
        sha256=sha256_bytes(canonical),
        canonical_json=canonical.decode("utf-8"),
    )


def canonical_mapping_bytes(value: Mapping[str, object]) -> bytes:
    """Typed convenience wrapper for canonical mapping fixtures."""
    return canonical_json_bytes(dict(value))


def calculate_active_sha256(
    active: ActiveSession,
    *,
    legacy_without_allow_no_change: bool = False,
) -> str:
    """Hash active JSON, optionally reproducing the pre-field legacy payload."""
    payload = active.model_dump(mode="json", exclude={"active_sha256"})
    if legacy_without_allow_no_change:
        request = payload.get("request")
        if isinstance(request, dict):
            request.pop("allow_no_change", None)
    return sha256_bytes(canonical_json_bytes(payload))


def calculate_receipt_sha256(
    receipt: ReceiptV1,
    *,
    legacy_without_change_requirement: bool = False,
) -> str:
    """Hash receipt JSON, optionally reproducing the pre-field legacy payload."""
    payload = receipt.model_dump(mode="json", exclude={"receipt_sha256"})
    if legacy_without_change_requirement:
        payload.pop("allow_no_change", None)
        payload.pop("repository_change_detected", None)
    return sha256_bytes(canonical_json_bytes(payload))


__all__ = [
    "calculate_active_sha256",
    "calculate_receipt_sha256",
    "canonical_fingerprint_payload",
    "canonical_json_bytes",
    "canonical_mapping_bytes",
    "fingerprint_working_tree",
    "sha256_bytes",
]
