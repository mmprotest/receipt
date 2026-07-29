"""Stable machine-output envelopes and actionable public diagnostics."""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Annotated, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, model_validator

from receipt import __version__
from receipt.errors import (
    ActiveSessionExistsError,
    ActiveSessionReadError,
    AtomicWriteError,
    BaselineStateChangedError,
    CommandConfigurationError,
    CommandRunnerError,
    GitExecutableNotFoundError,
    MissingCommandError,
    NotGitRepositoryError,
    ReceiptError,
    ReceiptReadError,
    StorageCleanupError,
    StorageLockError,
    StorageSafetyError,
    UnbornHeadError,
    UnsafeRepositoryPathError,
    UnsupportedSubmoduleStateError,
    UnsupportedUntrackedFileError,
)
from receipt.models import FinalVerdict, ReceiptV1, Sha256

CLI_OUTPUT_SCHEMA_VERSION: Literal["receipt-cli-output-v1"] = "receipt-cli-output-v1"
CliCommand: TypeAlias = Literal["start", "verify", "show", "clean"]


class OutputModel(BaseModel):
    """Strict immutable base for public CLI output."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class DiagnosticSeverity(StrEnum):
    """Machine-stable diagnostic severity."""

    ERROR = "error"
    WARNING = "warning"


class DiagnosticCode(StrEnum):
    """Machine-stable diagnostic identifiers for actionable conditions."""

    NOT_A_REPOSITORY = "not-a-repository"
    DIRTY_POLICY_CONFLICT = "dirty-policy-conflict"
    MISSING_COMMAND = "missing-command"
    COMMAND_TIMEOUT = "command-timeout"
    CANCELLATION = "cancellation"
    BASELINE_MISMATCH = "baseline-mismatch"
    NO_REPOSITORY_CHANGE = "no-repository-change"
    AFTER_MISMATCH = "after-mismatch"
    POLICY_FAILURE = "policy-failure"
    STALE = "stale"
    CORRUPT_STATE = "corrupt-state"
    LOCK_CONFLICT = "lock-conflict"
    UNSUPPORTED_STATE = "unsupported-state"
    INTERNAL_ERROR = "internal-error"
    INVALID_USAGE = "invalid-usage"
    ACTIVE_SESSION_EXISTS = "active-session-exists"
    MISSING_ACTIVE_SESSION = "missing-active-session"


class OutputStatus(StrEnum):
    """Machine-stable command status vocabulary."""

    CAPTURED = "CAPTURED"
    NOT_CAPTURED = "NOT_CAPTURED"
    PASS = "PASS"
    FAIL = "FAIL"
    CURRENT = "CURRENT"
    STALE = "STALE"
    NOT_CHECKED = "NOT_CHECKED"
    CLEANED = "CLEANED"
    NOTHING_TO_DELETE = "NOTHING_TO_DELETE"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"


DiagnosticDetail: TypeAlias = str | int | float | bool | None


class Diagnostic(OutputModel):
    """One typed, actionable and safe public diagnostic."""

    code: DiagnosticCode
    severity: DiagnosticSeverity
    message: str = Field(min_length=1, max_length=4_096)
    action: str = Field(min_length=1, max_length=4_096)
    details: dict[str, DiagnosticDetail] = Field(default_factory=dict)


class StartOutputData(OutputModel):
    """Successful baseline-capture payload."""

    kind: Literal["start"] = "start"
    run_id: str
    claim: str
    baseline_result: str
    baseline_fingerprint_sha256: Sha256
    allow_no_change: bool
    active_path: Literal[".receipt/active.json"] = ".receipt/active.json"
    evidence_directory: str
    next_action: str = Field(min_length=1, max_length=4_096)


class VerifyOutputData(OutputModel):
    """Published immutable-receipt payload."""

    kind: Literal["verify"] = "verify"
    run_id: str
    verdict: FinalVerdict
    verification_result: str
    receipt_path: str
    receipt_sha256: Sha256
    allow_no_change: bool
    repository_change_detected: bool
    files_changed: NonNegativeInt
    lines_added: NonNegativeInt
    lines_deleted: NonNegativeInt
    policy_failures: NonNegativeInt
    policy_warnings: NonNegativeInt
    next_action: str


class Freshness(StrEnum):
    """Current-state relationship for an immutable receipt."""

    CURRENT = "CURRENT"
    STALE = "STALE"
    NOT_CHECKED = "NOT_CHECKED"


class ShowOutputData(OutputModel):
    """Validated receipt plus freshness payload."""

    kind: Literal["show"] = "show"
    run_id: str
    freshness: Freshness
    state_check_performed: bool
    stored_verdict: FinalVerdict
    receipt_sha256: Sha256
    receipt: ReceiptV1


class CleanOutputData(OutputModel):
    """Exact cleanup result payload."""

    kind: Literal["clean"] = "clean"
    scope: Literal["all", "active-only", "run"]
    selected_run_id: str | None
    files_deleted: NonNegativeInt
    directories_deleted: NonNegativeInt
    bytes_deleted: NonNegativeInt
    nothing_to_delete: bool


CliOutputData: TypeAlias = Annotated[
    StartOutputData | VerifyOutputData | ShowOutputData | CleanOutputData,
    Field(discriminator="kind"),
]


class CliOutputEnvelope(OutputModel):
    """Versioned envelope emitted by every command in ``--json`` mode."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "$id": "https://receipt.dev/schemas/cli-output-v1.schema.json",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
        },
    )

    schema_version: Literal["receipt-cli-output-v1"] = CLI_OUTPUT_SCHEMA_VERSION
    tool_version: str = Field(min_length=1)
    command: CliCommand
    status: OutputStatus
    ok: bool
    exit_code: int = Field(ge=0, le=3)
    data: CliOutputData | None
    diagnostics: tuple[Diagnostic, ...] = ()
    notices: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_success(self) -> CliOutputEnvelope:
        if self.ok is not (self.exit_code == 0):
            raise ValueError("ok must agree with the process exit code")
        if self.exit_code != 0 and not self.diagnostics:
            raise ValueError("non-zero output requires a diagnostic")
        if self.data is not None and self.data.kind != self.command:
            raise ValueError("command and data kind must agree")
        allowed_statuses = {
            "start": {
                OutputStatus.CAPTURED,
                OutputStatus.NOT_CAPTURED,
                OutputStatus.CANCELLED,
                OutputStatus.ERROR,
            },
            "verify": {
                OutputStatus.PASS,
                OutputStatus.FAIL,
                OutputStatus.CANCELLED,
                OutputStatus.ERROR,
            },
            "show": {
                OutputStatus.CURRENT,
                OutputStatus.STALE,
                OutputStatus.NOT_CHECKED,
                OutputStatus.CANCELLED,
                OutputStatus.ERROR,
            },
            "clean": {
                OutputStatus.CLEANED,
                OutputStatus.NOTHING_TO_DELETE,
                OutputStatus.CANCELLED,
                OutputStatus.ERROR,
            },
        }
        if self.status not in allowed_statuses[self.command]:
            raise ValueError("status is invalid for this command")
        return self


def output_envelope(
    command: CliCommand,
    status: OutputStatus | str,
    exit_code: int,
    *,
    data: CliOutputData | None = None,
    diagnostics: tuple[Diagnostic, ...] = (),
    notices: tuple[str, ...] = (),
) -> CliOutputEnvelope:
    """Build one validated output envelope using the running tool version."""
    return CliOutputEnvelope(
        tool_version=__version__,
        command=command,
        status=OutputStatus(status),
        ok=exit_code == 0,
        exit_code=exit_code,
        data=data,
        diagnostics=diagnostics,
        notices=notices,
    )


def output_json(envelope: CliOutputEnvelope) -> str:
    """Return deterministic, human-readable JSON with one trailing newline."""
    return (
        json.dumps(
            envelope.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def diagnostic(
    code: DiagnosticCode,
    message: str,
    action: str,
    *,
    severity: DiagnosticSeverity = DiagnosticSeverity.ERROR,
    details: dict[str, DiagnosticDetail] | None = None,
) -> Diagnostic:
    """Construct a typed public diagnostic."""
    return Diagnostic(
        code=code,
        severity=severity,
        message=message,
        action=action,
        details=details or {},
    )


def diagnostic_from_exception(error: Exception) -> Diagnostic:
    """Map expected internal exceptions to stable public diagnostic IDs."""
    if isinstance(error, NotGitRepositoryError):
        return diagnostic(
            DiagnosticCode.NOT_A_REPOSITORY,
            str(error),
            "Run Receipt from inside a Git working tree.",
        )
    if isinstance(error, MissingCommandError):
        return diagnostic(
            DiagnosticCode.MISSING_COMMAND,
            str(error),
            "Declare one check after --, with --check, --shell-check, "
            "or .receipt.toml.",
        )
    if isinstance(error, GitExecutableNotFoundError):
        return diagnostic(
            DiagnosticCode.MISSING_COMMAND,
            str(error),
            "Install Git and ensure its executable is available, then retry.",
        )
    if isinstance(error, StorageLockError):
        return diagnostic(
            DiagnosticCode.LOCK_CONFLICT,
            str(error),
            "Wait for the other Receipt operation to finish, then retry.",
        )
    if isinstance(error, ActiveSessionExistsError):
        return diagnostic(
            DiagnosticCode.ACTIVE_SESSION_EXISTS,
            str(error),
            "Use --replace to replace it explicitly, or clean the active session.",
        )
    if isinstance(error, ActiveSessionReadError):
        code = (
            DiagnosticCode.MISSING_ACTIVE_SESSION
            if str(error).startswith("No active Receipt session")
            else DiagnosticCode.CORRUPT_STATE
        )
        action = (
            "Run `receipt start` first."
            if code is DiagnosticCode.MISSING_ACTIVE_SESSION
            else (
                "Inspect Receipt storage with `receipt clean`; do not trust this state."
            )
        )
        return diagnostic(code, str(error), action)
    if isinstance(
        error,
        (ReceiptReadError, AtomicWriteError, StorageSafetyError),
    ):
        return diagnostic(
            DiagnosticCode.CORRUPT_STATE,
            str(error),
            "Inspect Receipt storage with `receipt clean`; immutable receipts "
            "are not repaired.",
        )
    if isinstance(error, BaselineStateChangedError):
        return diagnostic(
            DiagnosticCode.DIRTY_POLICY_CONFLICT,
            str(error),
            "Restore a stable working tree state and run the command again.",
        )
    if isinstance(error, StorageCleanupError):
        return diagnostic(
            DiagnosticCode.INVALID_USAGE,
            str(error),
            "Review the requested cleanup scope and retry with an exact safe selector.",
        )
    if isinstance(error, CommandConfigurationError):
        return diagnostic(
            DiagnosticCode.INVALID_USAGE,
            str(error),
            "Correct the flags or .receipt.toml configuration and retry.",
        )
    if isinstance(
        error,
        (
            UnbornHeadError,
            UnsafeRepositoryPathError,
            UnsupportedSubmoduleStateError,
            UnsupportedUntrackedFileError,
            CommandRunnerError,
        ),
    ):
        return diagnostic(
            DiagnosticCode.UNSUPPORTED_STATE,
            str(error),
            "Resolve the unsupported repository or execution state and retry.",
        )
    if isinstance(error, ReceiptError):
        return diagnostic(
            DiagnosticCode.UNSUPPORTED_STATE,
            str(error),
            "Resolve the reported local state and retry.",
        )
    return diagnostic(
        DiagnosticCode.INTERNAL_ERROR,
        "Receipt encountered an unexpected internal error.",
        "Retry with --verbose; if it persists, report the diagnostic and tool version.",
    )


def cli_output_v1_json_schema() -> dict[str, object]:
    """Return the authoritative Pydantic-generated CLI output schema."""
    return CliOutputEnvelope.model_json_schema()


__all__ = [
    "CLI_OUTPUT_SCHEMA_VERSION",
    "CleanOutputData",
    "CliCommand",
    "CliOutputData",
    "CliOutputEnvelope",
    "Diagnostic",
    "DiagnosticCode",
    "DiagnosticDetail",
    "DiagnosticSeverity",
    "Freshness",
    "OutputStatus",
    "ShowOutputData",
    "StartOutputData",
    "VerifyOutputData",
    "cli_output_v1_json_schema",
    "diagnostic",
    "diagnostic_from_exception",
    "output_envelope",
    "output_json",
]
