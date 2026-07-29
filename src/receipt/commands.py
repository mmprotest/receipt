"""Product command handlers for the complete Milestone 5 local lifecycle."""

import os
import shlex
import stat
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypedDict, cast

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.text import Text

from receipt import __version__
from receipt.checks import CommandRunResult, default_shell_executable, run_command
from receipt.errors import (
    ActiveSessionExistsError,
    ActiveSessionReadError,
    BaselineStateChangedError,
    CommandConfigurationError,
    MissingCommandError,
    ReceiptError,
    StorageCleanupError,
)
from receipt.git_state import (
    discover_repository,
    inspect_change_from_base,
    inspect_working_tree,
    is_repository_path_ignored,
)
from receipt.hashing import (
    calculate_active_sha256,
    calculate_receipt_sha256,
    canonical_json_bytes,
    fingerprint_working_tree,
)
from receipt.models import (
    ACTIVE_SCHEMA_VERSION,
    SCHEMA_VERSION,
    ActiveSession,
    BaselineEvidence,
    ChangedFile,
    ChangeManifest,
    ChangeStatistics,
    CommandExpectation,
    CommandLaunchError,
    CommandOutcome,
    CommandSpec,
    FinalVerdict,
    GitState,
    PolicyClassification,
    PolicyConfiguration,
    PolicyEvidenceKind,
    PolicyOutcome,
    ReceiptV1,
    ResourceLimits,
    ShellMode,
    StartRequest,
    UntrackedFile,
    Verdict,
    VerificationEvidence,
    WorkingTreeFingerprint,
    WorkingTreeSnapshot,
)
from receipt.output import (
    CleanOutputData,
    CliOutputData,
    Diagnostic,
    DiagnosticCode,
    Freshness,
    ShowOutputData,
    StartOutputData,
    VerifyOutputData,
    diagnostic,
    diagnostic_from_exception,
    output_envelope,
)
from receipt.policies import evaluate_policies
from receipt.presentation import (
    CommandOutput,
    neutralize_untrusted_text,
    observed_result_text,
    render_captured_output,
    render_heading,
    render_start_preview,
    render_status,
    render_verification_preview,
)
from receipt.storage import (
    CleanPlan,
    RepositoryStorage,
    StorageInventory,
    generate_run_id,
)

DEFAULT_COMMAND_TIMEOUT_SECONDS = 120.0
_CONFIG_MAX_BYTES = 256 * 1024
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_SUMMARY_FINDING_LIMIT = 20
_SUMMARY_EVIDENCE_LIMIT = 10
_VERBOSE_FINDING_LIMIT = 100
_VERBOSE_EVIDENCE_LIMIT = 100
_VERBOSE_FILE_LIMIT = 100
_TOP_LEVEL_CONFIG_KEYS = {
    "claim",
    "checks",
    "scope",
    "integrity",
    "classification",
    "limits",
}
_CHECK_CONFIG_KEYS = {"name", "command", "before", "after", "timeout_seconds"}
_SCOPE_CONFIG_KEYS = {"allowed", "forbidden", "max_files"}
_INTEGRITY_CONFIG_KEYS = {
    "allow_no_change",
    "tests_may_change",
    "ci_may_change",
    "dependencies_may_change",
    "block_deleted_files",
    "block_new_skips",
    "block_removed_assertions",
    "block_increased_timeouts",
    "block_increased_retries",
}
_CLASSIFICATION_CONFIG_KEYS = {
    "test_files",
    "ci_files",
    "dependency_manifests",
    "dependency_lockfiles",
}
_LIMITS_CONFIG_KEYS = {
    "terminal_output_bytes",
    "max_untracked_file_bytes",
    "max_untracked_total_bytes",
    "evidence_warning_bytes",
    "retained_run_warning",
}


@dataclass(frozen=True)
class StartOptions:
    """Raw CLI values where ``None`` means configuration/default may apply."""

    claim: str | None = None
    check: str | None = None
    check_args: tuple[str, ...] = ()
    command_argv: tuple[str, ...] = ()
    shell_check: str | None = None
    before: str | None = None
    after: str | None = None
    timeout_seconds: float | None = None
    allow_no_change: bool | None = None
    require_change: bool = False
    allowed_paths: tuple[str, ...] | None = None
    forbidden_paths: tuple[str, ...] | None = None
    max_files: int | None = None
    tests_may_change: bool | None = None
    ci_may_change: bool | None = None
    dependencies_may_change: bool | None = None
    block_deleted_files: bool | None = None
    block_new_skips: bool | None = None
    block_removed_assertions: bool | None = None
    block_increased_timeouts: bool | None = None
    block_increased_retries: bool | None = None
    test_files: tuple[str, ...] | None = None
    ci_files: tuple[str, ...] | None = None
    dependency_manifests: tuple[str, ...] | None = None
    dependency_lockfiles: tuple[str, ...] | None = None
    terminal_output_bytes: int | None = None
    max_untracked_file_bytes: int | None = None
    max_untracked_total_bytes: int | None = None
    evidence_warning_bytes: int | None = None
    retained_run_warning: int | None = None
    yes: bool = False
    replace: bool = False
    quiet: bool = False
    verbose: bool = False
    json_output: bool = False


@dataclass(frozen=True)
class VerifyOptions:
    """Verification confirmation and presentation options."""

    yes: bool = False
    quiet: bool = False
    verbose: bool = False
    json_output: bool = False


@dataclass(frozen=True)
class ShowOptions:
    """Receipt-selection and safe presentation options."""

    run_id: str | None = None
    json_output: bool = False
    markdown: bool = False
    verbose: bool = False
    quiet: bool = False
    no_state_check: bool = False


@dataclass(frozen=True)
class CleanOptions:
    """Explicit local Receipt cleanup selection."""

    active_only: bool = False
    run_id: str | None = None
    all_data: bool = False
    yes: bool = False
    quiet: bool = False
    verbose: bool = False
    json_output: bool = False


class _InspectionLimits(TypedDict):
    max_untracked_file_bytes: int
    max_untracked_total_bytes: int


def _validate_presentation_options(
    *,
    quiet: bool,
    verbose: bool,
    json_output: bool,
    markdown: bool = False,
) -> None:
    if quiet and verbose:
        raise CommandConfigurationError("--quiet and --verbose are mutually exclusive.")
    if json_output and markdown:
        raise CommandConfigurationError("--json and --markdown are mutually exclusive.")
    if quiet and markdown:
        raise CommandConfigurationError(
            "--quiet and --markdown are mutually exclusive."
        )


def _finish(
    ui: CommandOutput,
    *,
    status: str,
    exit_code: int,
    data: CliOutputData | None = None,
    diagnostics: tuple[Diagnostic, ...] = (),
) -> int:
    if ui.json_output:
        ui.emit(
            output_envelope(
                ui.command,
                status,
                exit_code,
                data=data,
                diagnostics=diagnostics,
                notices=tuple(ui.notices),
            )
        )
    return exit_code


def _fail(
    ui: CommandOutput,
    value: Diagnostic,
    *,
    status: str = "ERROR",
    exit_code: int = 2,
    heading: str = "RECEIPT: ERROR",
    data: CliOutputData | None = None,
) -> int:
    if not ui.json_output:
        ui.diagnostic(value, heading=heading)
    return _finish(
        ui,
        status=status,
        exit_code=exit_code,
        data=data,
        diagnostics=(value,),
    )


def _cancelled_diagnostic(message: str, action: str) -> Diagnostic:
    return diagnostic(DiagnosticCode.CANCELLATION, message, action)


def _execution_diagnostic(
    result: CommandRunResult,
    *,
    stage: Literal["baseline", "verification"],
) -> Diagnostic:
    execution = result.execution
    evidence_directory = (
        str(Path(execution.stdout.path).parent).replace("\\", "/") + "/"
    )
    details: dict[str, str | int | float | bool | None] = {
        "expected": execution.expectation.describe(),
        "observed": observed_result_text(result),
        "evidence_directory": evidence_directory,
    }
    if execution.outcome is CommandOutcome.TIMED_OUT:
        return diagnostic(
            DiagnosticCode.COMMAND_TIMEOUT,
            f"The {stage} check exceeded its "
            f"{execution.command.timeout_seconds:g}-second timeout.",
            "Inspect the saved evidence, then increase the declared timeout "
            "or fix the check.",
            details=details,
        )
    if execution.outcome is CommandOutcome.CANCELLED:
        retry_command = "start" if stage == "baseline" else "verify"
        return diagnostic(
            DiagnosticCode.CANCELLATION,
            f"The {stage} check was cancelled and its process tree was terminated.",
            f"Inspect the saved evidence, then run `receipt {retry_command}` again.",
            details=details,
        )
    if execution.outcome is CommandOutcome.LAUNCH_ERROR:
        if execution.launch_error is CommandLaunchError.EXECUTABLE_NOT_FOUND:
            return diagnostic(
                DiagnosticCode.MISSING_COMMAND,
                "The declared check executable was not found.",
                "Install the executable or correct the exact stored command, "
                "then retry.",
                details=details,
            )
        return diagnostic(
            DiagnosticCode.UNSUPPORTED_STATE,
            "The declared check could not be launched by the operating system.",
            "Inspect the saved evidence and correct the executable or permissions.",
            details=details,
        )
    code = (
        DiagnosticCode.BASELINE_MISMATCH
        if stage == "baseline"
        else DiagnosticCode.AFTER_MISMATCH
    )
    return diagnostic(
        code,
        (
            f"The {stage} check did not meet its declared expectation. "
            f"Expected {execution.expectation.describe()}, "
            f"observed {observed_result_text(result)}."
        ),
        (
            "Keep the evidence, correct the baseline declaration, and run "
            "`receipt start` again."
            if stage == "baseline"
            else "Fix the change or expectation, then run `receipt verify` again."
        ),
        details=details,
    )


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = getattr(file_stat, "st_file_attributes", 0)
    return bool(_REPARSE_POINT and attributes & _REPARSE_POINT)


def _read_configuration(repository_root: Path) -> dict[str, object]:
    path = repository_root / ".receipt.toml"
    if not path.exists() and not path.is_symlink():
        return {}
    try:
        file_stat = os.lstat(path)
    except OSError as error:
        raise CommandConfigurationError(".receipt.toml cannot be inspected.") from error
    if (
        stat.S_ISLNK(file_stat.st_mode)
        or _is_reparse_point(file_stat)
        or not stat.S_ISREG(file_stat.st_mode)
    ):
        raise CommandConfigurationError(
            ".receipt.toml must be a regular repository file."
        )
    if file_stat.st_size > _CONFIG_MAX_BYTES:
        raise CommandConfigurationError(".receipt.toml exceeds the size limit.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb", closefd=True) as config_file:
            opened_stat = os.fstat(config_file.fileno())
            if (
                opened_stat.st_dev,
                opened_stat.st_ino,
            ) != (file_stat.st_dev, file_stat.st_ino):
                raise CommandConfigurationError(
                    ".receipt.toml changed before it could be read."
                )
            content = config_file.read(_CONFIG_MAX_BYTES + 1)
    except OSError as error:
        raise CommandConfigurationError(".receipt.toml cannot be read.") from error
    if len(content) > _CONFIG_MAX_BYTES:
        raise CommandConfigurationError(".receipt.toml exceeds the size limit.")
    try:
        parsed = tomllib.loads(content.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise CommandConfigurationError(
            ".receipt.toml is not valid UTF-8 TOML."
        ) from error
    return dict(parsed)


def _reject_unknown_keys(
    mapping: dict[str, object],
    allowed: set[str],
    section: str,
) -> None:
    unknown = set(mapping) - allowed
    if unknown:
        names = ", ".join(sorted(unknown))
        raise CommandConfigurationError(
            f"Unknown {section} configuration key(s): {names}"
        )


def _mapping(value: object, section: str) -> dict[str, object]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise CommandConfigurationError(f"{section} must be a TOML table.")
    return dict(value)


def _string(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise CommandConfigurationError(f"{field} must be a string.")
    return value


def _string_list(value: object, field: str) -> tuple[str, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise CommandConfigurationError(f"{field} must be an array of strings.")
    return tuple(value)


def _boolean(value: object, field: str) -> bool | None:
    if value is None:
        return None
    if not isinstance(value, bool):
        raise CommandConfigurationError(f"{field} must be true or false.")
    return value


def _integer(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise CommandConfigurationError(f"{field} must be an integer.")
    return value


def _configured_integer(
    mapping: dict[str, object],
    key: str,
    field: str,
    default: int,
) -> int:
    if key not in mapping:
        return default
    value = _integer(mapping.get(key), field)
    if value is None:
        raise CommandConfigurationError(f"{field} must be an integer.")
    return value


def _number(value: object, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CommandConfigurationError(f"{field} must be a number.")
    return float(value)


def _check_configuration(config: dict[str, object]) -> dict[str, object]:
    checks = config.get("checks")
    if checks is None:
        return {}
    if not isinstance(checks, list):
        raise CommandConfigurationError("checks must be an array of TOML tables.")
    if len(checks) > 1:
        raise CommandConfigurationError("v0.1 supports exactly one configured check.")
    if not checks:
        return {}
    if not isinstance(checks[0], dict):
        raise CommandConfigurationError("checks[0] must be a TOML table.")
    check = dict(checks[0])
    _reject_unknown_keys(check, _CHECK_CONFIG_KEYS, "check")
    return check


def _display_for_argv(argv: tuple[str, ...]) -> str:
    return subprocess.list2cmdline(list(argv)) if os.name == "nt" else shlex.join(argv)


def _validation_error(error: ValidationError) -> CommandConfigurationError:
    first = error.errors(include_url=False, include_context=False, include_input=False)[
        0
    ]
    location = ".".join(str(part) for part in first["loc"])
    message = str(first["msg"])
    return CommandConfigurationError(
        f"Invalid start configuration at {location or 'request'}: {message}"
    )


def resolve_start_request(
    repository_root: Path,
    options: StartOptions,
) -> StartRequest:
    """Apply CLI > `.receipt.toml` > defaults without inferring a check."""
    config = _read_configuration(repository_root)
    _reject_unknown_keys(config, _TOP_LEVEL_CONFIG_KEYS, "top-level")
    check_config = _check_configuration(config)
    scope = _mapping(config.get("scope"), "scope")
    integrity = _mapping(config.get("integrity"), "integrity")
    classification = _mapping(config.get("classification"), "classification")
    limits = _mapping(config.get("limits"), "limits")
    _reject_unknown_keys(scope, _SCOPE_CONFIG_KEYS, "scope")
    _reject_unknown_keys(integrity, _INTEGRITY_CONFIG_KEYS, "integrity")
    _reject_unknown_keys(
        classification,
        _CLASSIFICATION_CONFIG_KEYS,
        "classification",
    )
    _reject_unknown_keys(limits, _LIMITS_CONFIG_KEYS, "limits")

    claim = (
        options.claim
        if options.claim is not None
        else _string(config.get("claim"), "claim")
    )
    if claim is None:
        raise CommandConfigurationError(
            "A claim is required; use --claim or .receipt.toml."
        )

    configured_command = _string_list(check_config.get("command"), "checks.command")
    configured_name = _string(check_config.get("name"), "checks.name")
    configured_timeout = _number(
        check_config.get("timeout_seconds"),
        "checks.timeout_seconds",
    )
    timeout_seconds = (
        options.timeout_seconds
        if options.timeout_seconds is not None
        else (
            configured_timeout
            if configured_timeout is not None
            else DEFAULT_COMMAND_TIMEOUT_SECONDS
        )
    )
    if options.command_argv and (
        options.check is not None
        or options.check_args
        or options.shell_check is not None
    ):
        raise CommandConfigurationError(
            "Arguments after -- are mutually exclusive with --check, "
            "--check-arg, and --shell-check."
        )
    if options.check is not None and options.shell_check is not None:
        raise CommandConfigurationError(
            "--check and --shell-check are mutually exclusive."
        )
    if options.check_args and options.check is None:
        raise CommandConfigurationError("--check-arg requires --check.")
    if options.allow_no_change is True and options.require_change:
        raise CommandConfigurationError(
            "--allow-no-change and --require-change are mutually exclusive."
        )

    if options.shell_check is not None:
        try:
            command = CommandSpec(
                name=None,
                argv=(),
                shell_mode=ShellMode.EXPLICIT_SHELL,
                shell_command=options.shell_check,
                shell_executable=default_shell_executable(),
                display=options.shell_check,
                working_directory=".",
                timeout_seconds=timeout_seconds,
            )
        except ValidationError as error:
            raise _validation_error(error) from error
    else:
        if options.command_argv:
            argv = options.command_argv
            name = None
        elif options.check is not None:
            argv = (options.check, *options.check_args)
            name = None
        elif configured_command is not None:
            argv = configured_command
            name = configured_name
        else:
            raise MissingCommandError(
                "A check is required; pass COMMAND arguments after --, "
                "or use --check, --shell-check, or .receipt.toml."
            )
        try:
            command = CommandSpec(
                name=name,
                argv=argv,
                shell_mode=ShellMode.DIRECT,
                shell_command=None,
                shell_executable=None,
                display=_display_for_argv(argv),
                working_directory=".",
                timeout_seconds=timeout_seconds,
            )
        except ValidationError as error:
            raise _validation_error(error) from error

    before_text = (
        options.before
        if options.before is not None
        else _string(check_config.get("before"), "checks.before") or "fail"
    )
    after_text = (
        options.after
        if options.after is not None
        else _string(check_config.get("after"), "checks.after") or "pass"
    )
    try:
        before = CommandExpectation.parse(before_text)
        after = CommandExpectation.parse(after_text)
    except ValueError as error:
        raise CommandConfigurationError(str(error)) from error

    allowed = (
        options.allowed_paths
        if options.allowed_paths is not None
        else _string_list(scope.get("allowed"), "scope.allowed") or ()
    )
    forbidden = (
        options.forbidden_paths
        if options.forbidden_paths is not None
        else _string_list(scope.get("forbidden"), "scope.forbidden") or ()
    )
    max_files = (
        options.max_files
        if options.max_files is not None
        else _integer(scope.get("max_files"), "scope.max_files")
    )
    tests_may_change = (
        options.tests_may_change
        if options.tests_may_change is not None
        else _boolean(
            integrity.get("tests_may_change"),
            "integrity.tests_may_change",
        )
    )
    ci_may_change = (
        options.ci_may_change
        if options.ci_may_change is not None
        else _boolean(
            integrity.get("ci_may_change"),
            "integrity.ci_may_change",
        )
    )
    dependencies_may_change = (
        options.dependencies_may_change
        if options.dependencies_may_change is not None
        else _boolean(
            integrity.get("dependencies_may_change"),
            "integrity.dependencies_may_change",
        )
    )
    block_deleted_files = (
        options.block_deleted_files
        if options.block_deleted_files is not None
        else _boolean(
            integrity.get("block_deleted_files"),
            "integrity.block_deleted_files",
        )
    )
    block_new_skips = (
        options.block_new_skips
        if options.block_new_skips is not None
        else _boolean(
            integrity.get("block_new_skips"),
            "integrity.block_new_skips",
        )
    )
    block_removed_assertions = (
        options.block_removed_assertions
        if options.block_removed_assertions is not None
        else _boolean(
            integrity.get("block_removed_assertions"),
            "integrity.block_removed_assertions",
        )
    )
    block_increased_timeouts = (
        options.block_increased_timeouts
        if options.block_increased_timeouts is not None
        else _boolean(
            integrity.get("block_increased_timeouts"),
            "integrity.block_increased_timeouts",
        )
    )
    block_increased_retries = (
        options.block_increased_retries
        if options.block_increased_retries is not None
        else _boolean(
            integrity.get("block_increased_retries"),
            "integrity.block_increased_retries",
        )
    )
    allow_no_change = (
        False
        if options.require_change
        else (
            options.allow_no_change
            if options.allow_no_change is not None
            else _boolean(
                integrity.get("allow_no_change"),
                "integrity.allow_no_change",
            )
        )
    )
    default_classification = PolicyClassification()
    configured_test_files = _string_list(
        classification.get("test_files"),
        "classification.test_files",
    )
    configured_ci_files = _string_list(
        classification.get("ci_files"),
        "classification.ci_files",
    )
    configured_dependency_manifests = _string_list(
        classification.get("dependency_manifests"),
        "classification.dependency_manifests",
    )
    configured_dependency_lockfiles = _string_list(
        classification.get("dependency_lockfiles"),
        "classification.dependency_lockfiles",
    )
    test_files = (
        options.test_files
        if options.test_files is not None
        else (
            configured_test_files
            if configured_test_files is not None
            else default_classification.test_files
        )
    )
    ci_files = (
        options.ci_files
        if options.ci_files is not None
        else (
            configured_ci_files
            if configured_ci_files is not None
            else default_classification.ci_files
        )
    )
    dependency_manifests = (
        options.dependency_manifests
        if options.dependency_manifests is not None
        else (
            configured_dependency_manifests
            if configured_dependency_manifests is not None
            else default_classification.dependency_manifests
        )
    )
    dependency_lockfiles = (
        options.dependency_lockfiles
        if options.dependency_lockfiles is not None
        else (
            configured_dependency_lockfiles
            if configured_dependency_lockfiles is not None
            else default_classification.dependency_lockfiles
        )
    )
    default_limits = ResourceLimits()
    terminal_output_bytes = (
        options.terminal_output_bytes
        if options.terminal_output_bytes is not None
        else _configured_integer(
            limits,
            "terminal_output_bytes",
            "limits.terminal_output_bytes",
            default_limits.terminal_output_bytes,
        )
    )
    max_untracked_file_bytes = (
        options.max_untracked_file_bytes
        if options.max_untracked_file_bytes is not None
        else _configured_integer(
            limits,
            "max_untracked_file_bytes",
            "limits.max_untracked_file_bytes",
            default_limits.max_untracked_file_bytes,
        )
    )
    max_untracked_total_bytes = (
        options.max_untracked_total_bytes
        if options.max_untracked_total_bytes is not None
        else _configured_integer(
            limits,
            "max_untracked_total_bytes",
            "limits.max_untracked_total_bytes",
            default_limits.max_untracked_total_bytes,
        )
    )
    evidence_warning_bytes = (
        options.evidence_warning_bytes
        if options.evidence_warning_bytes is not None
        else _configured_integer(
            limits,
            "evidence_warning_bytes",
            "limits.evidence_warning_bytes",
            default_limits.evidence_warning_bytes,
        )
    )
    retained_run_warning = (
        options.retained_run_warning
        if options.retained_run_warning is not None
        else _configured_integer(
            limits,
            "retained_run_warning",
            "limits.retained_run_warning",
            default_limits.retained_run_warning,
        )
    )
    try:
        return StartRequest(
            claim=claim,
            command=command,
            before=before,
            after=after,
            allow_no_change=(allow_no_change if allow_no_change is not None else False),
            policies=PolicyConfiguration(
                allowed_paths=allowed,
                forbidden_paths=forbidden,
                max_files=max_files,
                tests_may_change=(
                    tests_may_change if tests_may_change is not None else False
                ),
                ci_may_change=ci_may_change if ci_may_change is not None else False,
                dependencies_may_change=(
                    dependencies_may_change
                    if dependencies_may_change is not None
                    else False
                ),
                block_deleted_files=(
                    block_deleted_files if block_deleted_files is not None else True
                ),
                block_new_skips=(
                    block_new_skips if block_new_skips is not None else True
                ),
                block_removed_assertions=(
                    block_removed_assertions
                    if block_removed_assertions is not None
                    else True
                ),
                block_increased_timeouts=(
                    block_increased_timeouts
                    if block_increased_timeouts is not None
                    else False
                ),
                block_increased_retries=(
                    block_increased_retries
                    if block_increased_retries is not None
                    else False
                ),
                classification=PolicyClassification(
                    test_files=test_files,
                    ci_files=ci_files,
                    dependency_manifests=dependency_manifests,
                    dependency_lockfiles=dependency_lockfiles,
                ),
            ),
            limits=ResourceLimits(
                terminal_output_bytes=terminal_output_bytes,
                max_untracked_file_bytes=max_untracked_file_bytes,
                max_untracked_total_bytes=max_untracked_total_bytes,
                evidence_warning_bytes=evidence_warning_bytes,
                retained_run_warning=retained_run_warning,
            ),
        )
    except ValidationError as error:
        raise _validation_error(error) from error


def _git_state(
    snapshot: WorkingTreeSnapshot,
    fingerprint: WorkingTreeFingerprint,
) -> GitState:
    return GitState(
        base_commit=snapshot.identity.head_sha,
        branch=snapshot.identity.branch,
        detached_head=snapshot.identity.detached_head,
        fingerprint_sha256=fingerprint.sha256,
        staged_diff_sha256=snapshot.staged_diff.sha256,
        unstaged_diff_sha256=snapshot.unstaged_diff.sha256,
        untracked_files=tuple(
            UntrackedFile(
                path=record.path,
                content_sha256=record.content_sha256,
                mode=record.mode,
            )
            for record in snapshot.untracked_files
        ),
    )


def _inspection_limits(limits: ResourceLimits) -> _InspectionLimits:
    return {
        "max_untracked_file_bytes": limits.max_untracked_file_bytes,
        "max_untracked_total_bytes": limits.max_untracked_total_bytes,
    }


def _confirm(prompt: str) -> bool:
    try:
        return typer.confirm(prompt, default=False, abort=False, err=True)
    except (KeyboardInterrupt, typer.Abort):
        return False


def _inline_untrusted(value: str) -> str:
    return neutralize_untrusted_text(value).replace("\n", r"\n").replace("\t", r"\t")


def _render_storage_diagnostics(
    ui: CommandOutput,
    inventory: StorageInventory,
) -> None:
    messages: list[str] = []
    if inventory.active_status == "corrupt":
        messages.append("active.json is corrupt or incomplete")
    if inventory.corrupt_run_ids:
        messages.append(
            f"{len(inventory.corrupt_run_ids)} final receipt(s) are corrupt"
        )
    if inventory.orphan_evidence_run_ids:
        messages.append(
            f"{len(inventory.orphan_evidence_run_ids)} orphan evidence run(s)"
        )
    if inventory.staging_run_ids:
        messages.append(
            f"{len(inventory.staging_run_ids)} interrupted evidence staging run(s)"
        )
    if inventory.temporary_paths:
        messages.append(f"{len(inventory.temporary_paths)} interrupted atomic write(s)")
    if inventory.interrupted_clean:
        messages.append("an interrupted clean marker is present")
    if inventory.unknown_paths:
        messages.append(
            f"{len(inventory.unknown_paths)} unknown Receipt storage entry/entries"
        )
    if messages:
        ui.notice("Receipt storage diagnostics:")
        for message in messages:
            ui.notice(f"Receipt storage: {message}.")
        ui.notice("Inspect or remove recognized data with `receipt clean`.")


def _render_operation_lock_recovery(ui: CommandOutput, recovered: bool) -> None:
    if recovered:
        ui.notice("Recovered stale Receipt lock metadata; the OS lock was available.")


def _render_limit_warnings(
    ui: CommandOutput,
    storage: RepositoryStorage,
    limits: ResourceLimits,
    *,
    evidence_bytes: int,
) -> None:
    if evidence_bytes >= limits.evidence_warning_bytes:
        ui.notice(
            "This evidence set is "
            f"{evidence_bytes} bytes (warning threshold: "
            f"{limits.evidence_warning_bytes} bytes)."
        )
    try:
        inventory = storage.inspect_storage()
    except ReceiptError as error:
        ui.notice(
            "Retained-run count could not be inspected: "
            f"{_inline_untrusted(str(error))}"
        )
        return
    if len(inventory.run_ids) >= limits.retained_run_warning:
        ui.notice(
            f"{len(inventory.run_ids)} final receipts are retained "
            f"(warning threshold: {limits.retained_run_warning}). "
            "Receipt never auto-deletes retained runs."
        )


def _active_evidence_bytes(active: ActiveSession) -> int:
    return (
        active.baseline_execution.stdout.bytes + active.baseline_execution.stderr.bytes
    )


def _receipt_evidence_bytes(receipt: ReceiptV1) -> int:
    return sum(
        (
            receipt.baseline.execution.stdout.bytes,
            receipt.baseline.execution.stderr.bytes,
            receipt.verification.execution.stdout.bytes,
            receipt.verification.execution.stderr.bytes,
            receipt.change.diff.bytes,
            receipt.change.changed_files.bytes,
        )
    )


def _render_existing_active(
    console: Console,
    storage: RepositoryStorage,
) -> None:
    try:
        active = storage.load_active()
    except ActiveSessionReadError:
        console.print(Text("Existing active session: unreadable or invalid"))
        return
    console.print(Text("Existing active session"))
    console.print(Text(f"  Run: {active.run_id}"))
    console.print(Text(f"  Claim: {_inline_untrusted(active.request.claim)}"))


def _run_start(
    options: StartOptions,
    ui: CommandOutput,
) -> int:
    _validate_presentation_options(
        quiet=options.quiet,
        verbose=options.verbose,
        json_output=options.json_output,
    )
    console = ui.console
    session_started = datetime.now(UTC)
    identity = discover_repository(Path.cwd())
    repository_root = identity.repository_root
    ignored = is_repository_path_ignored(
        repository_root,
        ".receipt/active.json",
    )
    if not ignored:
        ui.notice(".receipt/ is not ignored. Receipt will not edit .gitignore.")

    storage = RepositoryStorage(repository_root)
    with storage.operation_lock("start") as operation_lock:
        _render_operation_lock_recovery(
            ui,
            operation_lock.recovered_stale_lock,
        )
        has_active = storage.active_exists()
        if has_active and not options.replace:
            raise ActiveSessionExistsError(
                "An active Receipt session already exists. "
                "Use --replace to replace it explicitly."
            )
        if has_active:
            _render_existing_active(ui.preview_console, storage)
            if not options.yes and not _confirm(
                "Replace this active session only if the new baseline succeeds?"
            ):
                return _fail(
                    ui,
                    _cancelled_diagnostic(
                        "Replacement was cancelled; the existing active "
                        "session is unchanged.",
                        "Run `receipt start --replace` again when ready.",
                    ),
                    status="CANCELLED",
                    heading="BASELINE: NOT CAPTURED",
                )

        request = resolve_start_request(repository_root, options)
        initial_snapshot = inspect_working_tree(
            repository_root,
            **_inspection_limits(request.limits),
        )
        render_start_preview(ui.preview_console, request)
        if not options.yes and not _confirm("Run this check?"):
            return _fail(
                ui,
                _cancelled_diagnostic(
                    "Cancelled. No check was run.",
                    "Run `receipt start` again when ready.",
                ),
                status="CANCELLED",
                heading="BASELINE: NOT CAPTURED",
            )

        baseline_snapshot = inspect_working_tree(
            repository_root,
            **_inspection_limits(request.limits),
        )
        if baseline_snapshot != initial_snapshot:
            raise BaselineStateChangedError(
                "The repository changed while start was being prepared. "
                "Run `receipt start` again."
            )
        baseline_fingerprint = fingerprint_working_tree(baseline_snapshot)
        run_id = generate_run_id()
        staging = storage.create_staging(run_id)
        try:
            result = run_command(
                request.command,
                request.before,
                repository_root,
                stdout_path=staging.baseline_stdout,
                stderr_path=staging.baseline_stderr,
                stdout_evidence_path=staging.baseline_stdout_reference,
                stderr_evidence_path=staging.baseline_stderr_reference,
                terminal_output_bytes=request.limits.terminal_output_bytes,
            )
        except BaseException:
            storage.discard_staging(staging)
            raise

        if ui.verbose and not ui.json_output and not ui.quiet:
            render_captured_output(console, result)
        storage.commit_evidence(staging)
        storage.verify_output(result.execution.stdout)
        storage.verify_output(result.execution.stderr)

        completed_snapshot = inspect_working_tree(
            repository_root,
            **_inspection_limits(request.limits),
        )
        if completed_snapshot != baseline_snapshot:
            return _fail(
                ui,
                diagnostic(
                    DiagnosticCode.DIRTY_POLICY_CONFLICT,
                    "The repository changed while the baseline check ran. "
                    "No active session was written.",
                    "Restore the intended state and run `receipt start` again.",
                    details={
                        "evidence_directory": f".receipt/evidence/{run_id}/",
                    },
                ),
                status="NOT_CAPTURED",
                heading="BASELINE: NOT CAPTURED",
            )

        if not result.execution.expectation_met:
            exit_code = 1 if result.execution.outcome is CommandOutcome.COMPLETED else 2
            return _fail(
                ui,
                _execution_diagnostic(result, stage="baseline"),
                status="NOT_CAPTURED",
                exit_code=exit_code,
                heading="BASELINE: NOT CAPTURED",
            )

        active = ActiveSession(
            schema_version=ACTIVE_SCHEMA_VERSION,
            tool_version=__version__,
            run_id=run_id,
            repository_root=".",
            started_at=session_started,
            request=request,
            baseline_state=_git_state(
                baseline_snapshot,
                baseline_fingerprint,
            ),
            baseline_fingerprint=baseline_fingerprint,
            baseline_execution=result.execution,
            active_sha256="0" * 64,
        )
        active = active.model_copy(
            update={"active_sha256": calculate_active_sha256(active)}
        )
        storage.write_active(active)
        _render_limit_warnings(
            ui,
            storage,
            request.limits,
            evidence_bytes=_active_evidence_bytes(active),
        )

        data = StartOutputData(
            run_id=run_id,
            claim=request.claim,
            baseline_result=observed_result_text(result),
            baseline_fingerprint_sha256=baseline_fingerprint.sha256,
            allow_no_change=request.allow_no_change,
            evidence_directory=f".receipt/evidence/{run_id}/",
            next_action=(
                "Run `receipt verify` when ready; this session explicitly "
                "allows an unchanged repository."
                if request.allow_no_change
                else "Run `receipt verify` after making the repository change."
            ),
        )
        if not ui.json_output:
            render_status(console, "BASELINE", "CAPTURED")
            if not ui.quiet:
                console.print(Text(""))
                render_heading(console, "Claim")
                console.print(Text(f"  {_inline_untrusted(request.claim)}"))
                render_heading(console, "Baseline")
                console.print(Text(f"  Result: {observed_result_text(result)}"))
                console.print(
                    Text(
                        "  Repository change required: "
                        + (
                            "NO (--allow-no-change)"
                            if request.allow_no_change
                            else "YES"
                        )
                    )
                )
                if ui.verbose:
                    console.print(
                        Text(f"  Commit: {baseline_snapshot.identity.head_sha[:12]}")
                    )
                    console.print(Text(f"  Fingerprint: {baseline_fingerprint.sha256}"))
                render_heading(console, "Evidence")
                console.print(Text(f"  .receipt/evidence/{run_id}/"))
                if ui.verbose:
                    console.print(Text("  Active: .receipt/active.json"))
                console.print(Text(""))
                console.print(
                    Text(
                        (
                            "No repository change is required by this session; "
                            "run `receipt verify` when ready."
                        )
                        if request.allow_no_change
                        else "Make the repository change, then run `receipt verify`."
                    )
                )
        return _finish(ui, status="CAPTURED", exit_code=0, data=data)


def start(options: StartOptions) -> int:
    """Capture one expected baseline and atomically publish active state."""
    ui = CommandOutput(
        command="start",
        quiet=options.quiet,
        verbose=options.verbose,
        json_output=options.json_output,
    )
    try:
        return _run_start(options, ui)
    except KeyboardInterrupt:
        return _fail(
            ui,
            _cancelled_diagnostic(
                "Baseline capture was interrupted.",
                "Confirm the repository state, then run `receipt start` again.",
            ),
            status="CANCELLED",
        )
    except ReceiptError as error:
        return _fail(ui, diagnostic_from_exception(error))
    except ValidationError:
        return _fail(
            ui,
            diagnostic(
                DiagnosticCode.CORRUPT_STATE,
                "Internal active-session validation failed.",
                "No active session was published; inspect local evidence and retry.",
            ),
        )
    except Exception as error:
        return _fail(ui, diagnostic_from_exception(error))


def _changed_files_payload(
    files: tuple[ChangedFile, ...],
    statistics: ChangeStatistics,
) -> bytes:
    serialised_files = [item.model_dump(mode="json") for item in files]
    serialised_statistics = statistics.model_dump(mode="json")
    return (
        canonical_json_bytes(
            {
                "files": serialised_files,
                "statistics": serialised_statistics,
            }
        )
        + b"\n"
    )


def _policy_counts(receipt: ReceiptV1) -> tuple[int, int, int, int]:
    outcomes = [result.outcome for result in receipt.policies.results]
    return (
        outcomes.count(PolicyOutcome.FAIL),
        outcomes.count(PolicyOutcome.WARNING),
        outcomes.count(PolicyOutcome.PASS),
        outcomes.count(PolicyOutcome.NOT_APPLICABLE),
    )


def _render_policy_findings(
    console: Console,
    receipt: ReceiptV1,
    *,
    verbose: bool,
) -> None:
    failures, warnings, passed, not_applicable = _policy_counts(receipt)
    render_heading(console, "Integrity")
    console.print(
        Text(
            f"  Rules: {failures} failed / {warnings} warning / "
            f"{passed} passed / {not_applicable} not applicable"
        )
    )
    if not receipt.policies.findings:
        console.print(Text("  Findings: NONE"))
        return
    finding_limit = _VERBOSE_FINDING_LIMIT if verbose else _SUMMARY_FINDING_LIMIT
    console.print(Text("  Findings:"))
    for finding in receipt.policies.findings[:finding_limit]:
        location = (
            f" — {_inline_untrusted(finding.file)}" if finding.file is not None else ""
        )
        console.print(
            Text(
                f"    - {finding.outcome.value} [{finding.rule.value}]{location}: "
                f"{_inline_untrusted(finding.explanation)}"
            )
        )
        evidence_limit = _VERBOSE_EVIDENCE_LIMIT if verbose else _SUMMARY_EVIDENCE_LIMIT
        for evidence in finding.evidence[:evidence_limit]:
            if evidence.kind is PolicyEvidenceKind.ADDED_LINE:
                detail = (
                    f"+{evidence.new_line_number}: "
                    f"{_inline_untrusted(evidence.new_text or '')}"
                )
            elif evidence.kind is PolicyEvidenceKind.REMOVED_LINE:
                detail = (
                    f"-{evidence.old_line_number}: "
                    f"{_inline_untrusted(evidence.old_text or '')}"
                )
            elif evidence.kind is PolicyEvidenceKind.VALUE_INCREASE:
                detail = (
                    f"-{evidence.old_line_number}: "
                    f"{_inline_untrusted(evidence.old_text or '')}; "
                    f"+{evidence.new_line_number}: "
                    f"{_inline_untrusted(evidence.new_text or '')}"
                )
            else:
                detail = _inline_untrusted(evidence.detail)
            console.print(Text(f"      {detail}"))
        if len(finding.evidence) > evidence_limit:
            console.print(
                Text(
                    f"      ... {len(finding.evidence) - evidence_limit} more "
                    "evidence records in receipt JSON"
                )
            )
    if len(receipt.policies.findings) > finding_limit:
        console.print(
            Text(
                f"    ... {len(receipt.policies.findings) - finding_limit} more "
                "findings in receipt JSON"
            )
        )


def _render_verification_summary(
    console: Console,
    receipt: ReceiptV1,
    *,
    quiet: bool,
    verbose: bool,
) -> None:
    render_status(console, "RECEIPT", receipt.verdict.value)
    if quiet:
        return
    console.print(Text(""))
    if receipt.repository_change_detected is False and receipt.allow_no_change is False:
        console.print(Text("No repository change was detected."))
        console.print(Text(""))
        console.print(
            Text(
                "The current working-tree state matches the baseline captured "
                "by `receipt start`."
            )
        )
        console.print(
            Text(
                "Use `--allow-no-change` only when a no-change verification "
                "is intentional."
            )
        )
        console.print(Text(""))
    render_heading(console, "Claim")
    console.print(Text(f"  {_inline_untrusted(receipt.claim)}"))
    render_heading(console, "Baseline")
    console.print(Text(f"  Commit: {receipt.baseline.state.base_commit[:12]}"))
    console.print(
        Text(
            "  Expected/result: "
            f"{receipt.baseline.execution.expectation.describe()} / "
            f"EXIT {receipt.baseline.execution.exit_code}"
        )
    )
    render_heading(console, "Repository state")
    console.print(
        Text(
            "  Change since start: "
            + (
                "YES"
                if receipt.repository_change_detected
                else (
                    "NO"
                    if receipt.repository_change_detected is False
                    else "NOT RECORDED (historical receipt)"
                )
            )
        )
    )
    console.print(
        Text(
            "  No-change verification allowed: "
            + (
                "YES"
                if receipt.allow_no_change
                else (
                    "NO"
                    if receipt.allow_no_change is False
                    else "NOT RECORDED (historical receipt)"
                )
            )
        )
    )
    console.print(
        Text(f"  Base-commit manifest files: {receipt.change.statistics.files_changed}")
    )
    console.print(
        Text(
            f"  Lines: +{receipt.change.statistics.lines_added} / "
            f"-{receipt.change.statistics.lines_deleted}"
        )
    )
    _render_policy_findings(console, receipt, verbose=verbose)
    render_heading(console, "Verification")
    console.print(
        Text(
            "  Expected/result: "
            f"{receipt.verification.execution.expectation.describe()} / "
            + (
                f"EXIT {receipt.verification.execution.exit_code}"
                if receipt.verification.execution.outcome is CommandOutcome.COMPLETED
                else receipt.verification.execution.outcome.value.upper()
            )
        )
    )
    if verbose:
        console.print(
            Text(
                "  Command: "
                + _inline_untrusted(receipt.verification.execution.command.display)
            )
        )
        console.print(Text(f"  Fingerprint: {receipt.verification.fingerprint.sha256}"))
    render_heading(console, "Receipt")
    console.print(Text(f"  .receipt/runs/{receipt.run_id}.json"))
    console.print(Text(f"  SHA-256: {receipt.receipt_sha256}"))
    console.print(Text(""))
    console.print(
        Text(
            "The active session remains available for verification reruns "
            "until `receipt clean`."
        )
    )


def _run_verify(
    *,
    options: VerifyOptions,
    ui: CommandOutput,
) -> int:
    _validate_presentation_options(
        quiet=options.quiet,
        verbose=options.verbose,
        json_output=options.json_output,
    )
    console = ui.console
    identity = discover_repository(Path.cwd())
    repository_root = identity.repository_root
    storage = RepositoryStorage(repository_root)
    inventory = storage.inspect_storage()
    if not storage.active_exists():
        _render_storage_diagnostics(ui, inventory)
        raise ActiveSessionReadError(
            "No active Receipt session exists. Run `receipt start` first."
        )
    with storage.operation_lock("verify") as operation_lock:
        _render_operation_lock_recovery(
            ui,
            operation_lock.recovered_stale_lock,
        )
        if not storage.active_exists():
            raise ActiveSessionReadError(
                "No active Receipt session exists. Run `receipt start` first."
            )
        active = storage.load_active()
        initial_change = inspect_change_from_base(
            repository_root,
            active.baseline_state.base_commit,
            **_inspection_limits(active.request.limits),
        )
        render_verification_preview(
            ui.preview_console,
            active.request.command,
            active.request.after,
            allow_no_change=active.request.allow_no_change,
        )
        if not options.yes and not _confirm("Run this stored check?"):
            return _fail(
                ui,
                _cancelled_diagnostic(
                    "Verification was cancelled; no stored check was run.",
                    "Run `receipt verify` again when ready.",
                ),
                status="CANCELLED",
            )

        verification_change = inspect_change_from_base(
            repository_root,
            active.baseline_state.base_commit,
            **_inspection_limits(active.request.limits),
        )
        if verification_change != initial_change:
            raise BaselineStateChangedError(
                "The repository changed while verify was being prepared. "
                "Run `receipt verify` again."
            )
        verification_fingerprint = fingerprint_working_tree(
            verification_change.snapshot
        )
        repository_change_detected = (
            verification_fingerprint.sha256 != active.baseline_fingerprint.sha256
        )
        policy_evaluation = evaluate_policies(
            active.request.policies,
            verification_change.changed_files,
            canonical_patch=verification_change.canonical_patch,
            untracked_files=verification_change.snapshot.untracked_files,
        )

        run_id = generate_run_id()
        staging = storage.create_verification_staging(run_id)
        try:
            baseline_stdout = storage.copy_baseline_output(
                active.baseline_execution.stdout,
                staging,
                stream="stdout",
            )
            baseline_stderr = storage.copy_baseline_output(
                active.baseline_execution.stderr,
                staging,
                stream="stderr",
            )
            diff_evidence = storage.write_staged_file(
                staging,
                name="diff.patch",
                content=verification_change.canonical_patch,
            )
            manifest_evidence = storage.write_staged_file(
                staging,
                name="changed-files.json",
                content=_changed_files_payload(
                    verification_change.changed_files,
                    verification_change.statistics,
                ),
            )
            result = run_command(
                active.request.command,
                active.request.after,
                repository_root,
                stdout_path=staging.verification_stdout,
                stderr_path=staging.verification_stderr,
                stdout_evidence_path=staging.verification_stdout_reference,
                stderr_evidence_path=staging.verification_stderr_reference,
                terminal_output_bytes=active.request.limits.terminal_output_bytes,
            )
        except BaseException:
            storage.discard_staging(staging)
            raise

        if ui.verbose and not ui.json_output and not ui.quiet:
            render_captured_output(console, result)
        completed_change = inspect_change_from_base(
            repository_root,
            active.baseline_state.base_commit,
            **_inspection_limits(active.request.limits),
        )
        if completed_change != verification_change:
            storage.commit_evidence(staging)
            return _fail(
                ui,
                diagnostic(
                    DiagnosticCode.DIRTY_POLICY_CONFLICT,
                    "The repository changed while the verification check ran. "
                    "No final receipt was written.",
                    "Restore the intended state and run `receipt verify` again.",
                    details={
                        "evidence_directory": f".receipt/evidence/{run_id}/",
                    },
                ),
            )

        storage.commit_evidence(staging)
        baseline_execution = active.baseline_execution.model_copy(
            update={
                "stdout": baseline_stdout,
                "stderr": baseline_stderr,
            }
        )
        verdict: FinalVerdict
        if policy_evaluation.unknown_required_evidence:
            verdict = Verdict.ERROR
        elif result.execution.outcome is CommandOutcome.COMPLETED:
            verdict = (
                Verdict.PASS
                if (
                    result.execution.expectation_met
                    and policy_evaluation.passed
                    and (repository_change_detected or active.request.allow_no_change)
                )
                else Verdict.FAIL
            )
        else:
            verdict = Verdict.ERROR
        receipt = ReceiptV1(
            schema_version=SCHEMA_VERSION,
            tool_version=__version__,
            run_id=run_id,
            session_id=active.run_id,
            claim=active.request.claim,
            repository_root=".",
            started_at=active.started_at,
            completed_at=datetime.now(UTC),
            allow_no_change=active.request.allow_no_change,
            repository_change_detected=repository_change_detected,
            baseline=BaselineEvidence(
                state=active.baseline_state,
                fingerprint=active.baseline_fingerprint,
                execution=baseline_execution,
            ),
            change=ChangeManifest(
                base_commit=active.baseline_state.base_commit,
                canonical_diff_sha256=diff_evidence.sha256,
                diff=diff_evidence,
                changed_files=manifest_evidence,
                files=verification_change.changed_files,
                statistics=verification_change.statistics,
            ),
            verification=VerificationEvidence(
                state=_git_state(
                    verification_change.snapshot,
                    verification_fingerprint,
                ),
                fingerprint=verification_fingerprint,
                execution=result.execution,
            ),
            policies=policy_evaluation,
            limits=active.request.limits,
            verdict=verdict,
            receipt_sha256="0" * 64,
        )
        receipt = receipt.model_copy(
            update={"receipt_sha256": calculate_receipt_sha256(receipt)}
        )
        storage.write_receipt(receipt)
        _render_limit_warnings(
            ui,
            storage,
            receipt.limits,
            evidence_bytes=_receipt_evidence_bytes(receipt),
        )
        failures, warnings, _, _ = _policy_counts(receipt)
        diagnostics: list[Diagnostic] = []
        if not repository_change_detected and not active.request.allow_no_change:
            diagnostics.append(
                diagnostic(
                    DiagnosticCode.NO_REPOSITORY_CHANGE,
                    "No repository change was detected. The current working-tree "
                    "state matches the baseline captured by `receipt start`.",
                    "Make a repository change, or start a replacement session "
                    "with `--allow-no-change` when no change is intentional.",
                    details={
                        "allow_no_change": False,
                        "repository_change_detected": False,
                    },
                )
            )
        if not result.execution.expectation_met:
            diagnostics.append(_execution_diagnostic(result, stage="verification"))
        if failures:
            diagnostics.append(
                diagnostic(
                    DiagnosticCode.POLICY_FAILURE,
                    f"{failures} blocking integrity rule(s) failed.",
                    "Review the exact findings, restore protected behavior, "
                    "and verify again.",
                    details={
                        "blocking_failures": failures,
                        "warning_findings": warnings,
                    },
                )
            )
        if policy_evaluation.unknown_required_evidence:
            diagnostics.append(
                diagnostic(
                    DiagnosticCode.UNSUPPORTED_STATE,
                    "Required policy evidence could not be evaluated safely.",
                    "Review the receipt findings and resolve every unknown "
                    "evidence item.",
                    details={
                        "unknown_evidence_count": len(
                            policy_evaluation.unknown_required_evidence
                        )
                    },
                )
            )
        exit_code = (
            0 if verdict is Verdict.PASS else (1 if verdict is Verdict.FAIL else 2)
        )
        next_action = (
            "Run `receipt show` to re-check freshness."
            if verdict is Verdict.PASS
            else (
                "Make a repository change, or replace the active session with "
                "`--allow-no-change` if an unchanged verification is intentional."
                if not repository_change_detected and not active.request.allow_no_change
                else "Review the diagnostics and run `receipt verify` again."
            )
        )
        data = VerifyOutputData(
            run_id=receipt.run_id,
            verdict=receipt.verdict,
            verification_result=observed_result_text(result),
            receipt_path=f".receipt/runs/{receipt.run_id}.json",
            receipt_sha256=receipt.receipt_sha256,
            allow_no_change=active.request.allow_no_change,
            repository_change_detected=repository_change_detected,
            files_changed=receipt.change.statistics.files_changed,
            lines_added=receipt.change.statistics.lines_added,
            lines_deleted=receipt.change.statistics.lines_deleted,
            policy_failures=failures,
            policy_warnings=warnings,
            next_action=next_action,
        )
        if not ui.json_output:
            _render_verification_summary(
                console,
                receipt,
                quiet=ui.quiet,
                verbose=ui.verbose,
            )
            if diagnostics and not ui.quiet:
                for value in diagnostics:
                    if value.code is DiagnosticCode.NO_REPOSITORY_CHANGE:
                        continue
                    ui.diagnostic(value, heading="Diagnostic")
        return _finish(
            ui,
            status=verdict.value,
            exit_code=exit_code,
            data=data,
            diagnostics=tuple(diagnostics),
        )


def verify(options: VerifyOptions | None = None, *, yes: bool | None = None) -> int:
    """Execute the exact stored check and publish one immutable receipt."""
    resolved = options or VerifyOptions(yes=bool(yes))
    if options is not None and yes is not None:
        raise ValueError("Pass VerifyOptions or yes, not both.")
    ui = CommandOutput(
        command="verify",
        quiet=resolved.quiet,
        verbose=resolved.verbose,
        json_output=resolved.json_output,
    )
    try:
        return _run_verify(options=resolved, ui=ui)
    except KeyboardInterrupt:
        return _fail(
            ui,
            _cancelled_diagnostic(
                "Verification was interrupted.",
                "Confirm the repository state, then run `receipt verify` again.",
            ),
            status="CANCELLED",
        )
    except ReceiptError as error:
        return _fail(ui, diagnostic_from_exception(error))
    except ValidationError:
        return _fail(
            ui,
            diagnostic(
                DiagnosticCode.CORRUPT_STATE,
                "Stored or generated receipt validation failed.",
                "Do not trust the state; inspect it with `receipt show` or "
                "`receipt clean`.",
            ),
        )
    except Exception as error:
        return _fail(ui, diagnostic_from_exception(error))


def _markdown_escape(value: str) -> str:
    safe = (
        neutralize_untrusted_text(value)
        .replace("\n", " ")
        .replace("`", "\N{MODIFIER LETTER GRAVE ACCENT}")
    )
    for character in "\\*_{}[]<>#|":
        safe = safe.replace(character, f"\\{character}")
    return safe


def _receipt_markdown(
    receipt: ReceiptV1,
    freshness: str,
    *,
    verbose: bool,
) -> str:
    failures, warnings, passed, not_applicable = _policy_counts(receipt)
    lines = [
        f"# Receipt: {freshness}",
        "",
        f"- Stored verdict: `{receipt.verdict.value}`",
        f"- Run: `{receipt.run_id}`",
        f"- Claim: {_markdown_escape(receipt.claim)}",
        f"- Baseline commit: `{receipt.baseline.state.base_commit}`",
        f"- Files changed: {receipt.change.statistics.files_changed}",
        (
            f"- Lines: +{receipt.change.statistics.lines_added} / "
            f"-{receipt.change.statistics.lines_deleted}"
        ),
        (
            "- Verification expectation met: "
            + ("YES" if receipt.verification.execution.expectation_met else "NO")
        ),
        (
            "- Repository change since start: "
            + (
                "YES"
                if receipt.repository_change_detected
                else (
                    "NO"
                    if receipt.repository_change_detected is False
                    else "NOT RECORDED (historical receipt)"
                )
            )
        ),
        (
            "- No-change verification allowed: "
            + (
                "YES"
                if receipt.allow_no_change
                else (
                    "NO"
                    if receipt.allow_no_change is False
                    else "NOT RECORDED (historical receipt)"
                )
            )
        ),
        (
            f"- Integrity rules: {failures} failed / {warnings} warning / "
            f"{passed} passed / {not_applicable} not applicable"
        ),
    ]
    if verbose:
        lines.extend(
            [
                (
                    "- Command: `"
                    + _markdown_escape(receipt.verification.execution.command.display)
                    + "`"
                ),
                f"- Verified fingerprint: `{receipt.verification.fingerprint.sha256}`",
                f"- Receipt SHA-256: `{receipt.receipt_sha256}`",
                "",
                "## Changed files",
                "",
            ]
        )
        lines.extend(
            f"- `{_markdown_escape(changed.path)}` ({changed.status.value})"
            for changed in receipt.change.files[:_VERBOSE_FILE_LIMIT]
        )
        if len(receipt.change.files) > _VERBOSE_FILE_LIMIT:
            lines.append(
                f"- ... {len(receipt.change.files) - _VERBOSE_FILE_LIMIT} "
                "more files in receipt JSON"
            )
        lines.extend(["", "## Integrity findings", ""])
        if receipt.policies.findings:
            for finding in receipt.policies.findings[:_VERBOSE_FINDING_LIMIT]:
                location = (
                    f" in `{_markdown_escape(finding.file)}`"
                    if finding.file is not None
                    else ""
                )
                lines.append(
                    f"- **{finding.outcome.value}** "
                    f"`{finding.rule.value}`{location}: "
                    f"{_markdown_escape(finding.explanation)}"
                )
                for evidence in finding.evidence[:_VERBOSE_EVIDENCE_LIMIT]:
                    if evidence.kind is PolicyEvidenceKind.ADDED_LINE:
                        detail = (
                            f"+{evidence.new_line_number}: {evidence.new_text or ''}"
                        )
                    elif evidence.kind is PolicyEvidenceKind.REMOVED_LINE:
                        detail = (
                            f"-{evidence.old_line_number}: {evidence.old_text or ''}"
                        )
                    elif evidence.kind is PolicyEvidenceKind.VALUE_INCREASE:
                        detail = (
                            f"-{evidence.old_line_number}: "
                            f"{evidence.old_text or ''}; "
                            f"+{evidence.new_line_number}: "
                            f"{evidence.new_text or ''}"
                        )
                    else:
                        detail = evidence.detail
                    lines.append(f"  - {_markdown_escape(detail)}")
                if len(finding.evidence) > _VERBOSE_EVIDENCE_LIMIT:
                    lines.append(
                        f"  - ... "
                        f"{len(finding.evidence) - _VERBOSE_EVIDENCE_LIMIT} "
                        "more evidence records in receipt JSON"
                    )
            if len(receipt.policies.findings) > _VERBOSE_FINDING_LIMIT:
                lines.append(
                    f"- ... "
                    f"{len(receipt.policies.findings) - _VERBOSE_FINDING_LIMIT} "
                    "more findings in receipt JSON"
                )
        else:
            lines.append("- None")
    return "\n".join(lines) + "\n"


def _render_show_text(
    console: Console,
    receipt: ReceiptV1,
    freshness: str,
    *,
    quiet: bool,
    verbose: bool,
) -> None:
    render_status(console, "RECEIPT", freshness)
    if quiet:
        return
    if freshness == "STALE":
        console.print(Text(""))
        console.print(Text("The code has changed since verification."))
        console.print(Text("Run `receipt verify` again."))
    console.print(Text(""))
    console.print(Text(f"Stored verdict: {receipt.verdict.value}"))
    console.print(Text(f"Run: {receipt.run_id}"))
    console.print(Text(f"Claim: {_inline_untrusted(receipt.claim)}"))
    console.print(
        Text(
            "Repository change since start: "
            + (
                "YES"
                if receipt.repository_change_detected
                else (
                    "NO"
                    if receipt.repository_change_detected is False
                    else "NOT RECORDED (historical receipt)"
                )
            )
        )
    )
    console.print(
        Text(
            "No-change verification allowed: "
            + (
                "YES"
                if receipt.allow_no_change
                else (
                    "NO"
                    if receipt.allow_no_change is False
                    else "NOT RECORDED (historical receipt)"
                )
            )
        )
    )
    console.print(
        Text(f"Base-commit manifest files: {receipt.change.statistics.files_changed}")
    )
    console.print(
        Text(
            f"Verification expectation met: "
            f"{'YES' if receipt.verification.execution.expectation_met else 'NO'}"
        )
    )
    _render_policy_findings(console, receipt, verbose=verbose)
    if verbose:
        console.print(
            Text(
                "Command: "
                + _inline_untrusted(receipt.verification.execution.command.display)
            )
        )
        console.print(
            Text(f"Verified fingerprint: {receipt.verification.fingerprint.sha256}")
        )
        console.print(Text("Changed files:"))
        for changed in receipt.change.files[:_VERBOSE_FILE_LIMIT]:
            console.print(
                Text(f"  {_inline_untrusted(changed.path)} ({changed.status.value})")
            )
        if len(receipt.change.files) > _VERBOSE_FILE_LIMIT:
            console.print(
                Text(
                    f"  ... {len(receipt.change.files) - _VERBOSE_FILE_LIMIT} "
                    "more files in receipt JSON"
                )
            )
        console.print(Text("Evidence:"))
        for reference in (
            receipt.change.diff.path,
            receipt.change.changed_files.path,
            receipt.verification.execution.stdout.path,
            receipt.verification.execution.stderr.path,
        ):
            console.print(Text(f"  {reference}"))
    console.print(Text(f"Receipt SHA-256: {receipt.receipt_sha256}"))


def _run_show(
    options: ShowOptions,
    ui: CommandOutput,
) -> int:
    _validate_presentation_options(
        quiet=options.quiet,
        verbose=options.verbose,
        json_output=options.json_output,
        markdown=options.markdown,
    )
    console = ui.console
    identity = discover_repository(Path.cwd())
    storage = RepositoryStorage(identity.repository_root)
    inventory = storage.inspect_storage()
    _render_storage_diagnostics(ui, inventory)
    receipt = (
        storage.load_receipt(options.run_id)
        if options.run_id is not None
        else storage.load_latest_receipt()
    )
    if options.no_state_check:
        freshness = "NOT CHECKED"
        ui.notice(
            "DANGEROUS: --no-state-check skips comparison with the current "
            "working tree."
        )
    else:
        snapshot = inspect_working_tree(
            identity.repository_root,
            **_inspection_limits(receipt.limits),
        )
        fingerprint = fingerprint_working_tree(snapshot)
        freshness = (
            "CURRENT"
            if fingerprint.sha256 == receipt.verification.fingerprint.sha256
            else "STALE"
        )

    _render_limit_warnings(
        ui,
        storage,
        receipt.limits,
        evidence_bytes=_receipt_evidence_bytes(receipt),
    )
    if options.markdown:
        console.print(
            _receipt_markdown(
                receipt,
                freshness,
                verbose=options.verbose,
            ),
            end="",
        )
    elif not options.json_output:
        _render_show_text(
            console,
            receipt,
            freshness,
            quiet=options.quiet,
            verbose=options.verbose,
        )
    machine_freshness = {
        "CURRENT": Freshness.CURRENT,
        "STALE": Freshness.STALE,
        "NOT CHECKED": Freshness.NOT_CHECKED,
    }[freshness]
    data = ShowOutputData(
        run_id=receipt.run_id,
        freshness=machine_freshness,
        state_check_performed=not options.no_state_check,
        stored_verdict=receipt.verdict,
        receipt_sha256=receipt.receipt_sha256,
        receipt=receipt,
    )
    if freshness == "STALE":
        value = diagnostic(
            DiagnosticCode.STALE,
            "The code has changed since this receipt was verified.",
            "Run `receipt verify` again.",
            details={"run_id": receipt.run_id},
        )
        return _finish(
            ui,
            status="STALE",
            exit_code=3,
            data=data,
            diagnostics=(value,),
        )
    return _finish(ui, status=machine_freshness.value, exit_code=0, data=data)


def show(options: ShowOptions | None = None) -> int:
    """Validate and display an immutable receipt with freshness by default."""
    resolved = options or ShowOptions()
    ui = CommandOutput(
        command="show",
        quiet=resolved.quiet,
        verbose=resolved.verbose,
        json_output=resolved.json_output,
    )
    try:
        return _run_show(resolved, ui)
    except KeyboardInterrupt:
        return _fail(
            ui,
            _cancelled_diagnostic(
                "Receipt inspection was interrupted.",
                "Run `receipt show` again.",
            ),
            status="CANCELLED",
        )
    except ReceiptError as error:
        return _fail(ui, diagnostic_from_exception(error))
    except ValidationError:
        return _fail(
            ui,
            diagnostic(
                DiagnosticCode.CORRUPT_STATE,
                "Stored receipt validation failed.",
                "Do not trust this receipt; inspect recognized storage with "
                "`receipt clean`.",
            ),
        )
    except Exception as error:
        return _fail(ui, diagnostic_from_exception(error))


def _clean_scope(options: CleanOptions) -> tuple[str, str | None]:
    selectors = (
        int(options.active_only)
        + int(options.run_id is not None)
        + int(options.all_data)
    )
    if selectors > 1:
        raise CommandConfigurationError(
            "--active-only, --run, and --all are mutually exclusive."
        )
    if options.active_only:
        return "active-only", None
    if options.run_id is not None:
        return "run", options.run_id
    return "all", None


def _render_clean_inventory(
    console: Console,
    inventory: StorageInventory,
    plan: CleanPlan | None,
    *,
    scope: str,
    run_id: str | None,
    verbose: bool,
) -> None:
    render_heading(console, "Receipt cleanup")
    console.print(
        Text(
            "  Active session: "
            + (
                "none"
                if inventory.active_status == "absent"
                else inventory.active_status
            )
        )
    )
    console.print(
        Text(
            f"  Final receipts: {len(inventory.run_ids)} "
            f"({len(inventory.valid_run_ids)} valid, "
            f"{len(inventory.corrupt_run_ids)} corrupt)"
        )
    )
    console.print(Text(f"  Incomplete artifacts: {inventory.incomplete_count}"))
    console.print(Text(f"  Unknown entries: {len(inventory.unknown_paths)}"))
    if scope == "active-only":
        description = (
            ".receipt/active.json and its validated baseline evidence directory"
        )
    elif scope == "run":
        description = f".receipt/runs/{run_id}.json and .receipt/evidence/{run_id}/"
    else:
        description = (
            "all recognized Receipt active, run, evidence, staging, and temporary data"
        )
    render_heading(console, "Deletion scope")
    console.print(Text(f"  {description}"))
    console.print(
        Text("  Repository files, unknown entries, operational directories, and ")
    )
    console.print(Text("  .receipt/start.lock are never selected."))
    if plan is not None:
        file_count = sum(not target.is_directory for target in plan.targets)
        directory_count = sum(target.is_directory for target in plan.targets)
        console.print(
            Text(
                f"  Selected: {file_count} file(s), {directory_count} "
                f"directory/directories, {plan.evidence_bytes} bytes"
            )
        )
        if verbose and plan.targets:
            render_heading(console, "Selected paths")
            for target in plan.targets:
                suffix = "/" if target.is_directory else ""
                console.print(Text(f"  {target.relative_path}{suffix}"))


def _run_clean(
    options: CleanOptions,
    ui: CommandOutput,
) -> int:
    _validate_presentation_options(
        quiet=options.quiet,
        verbose=options.verbose,
        json_output=options.json_output,
    )
    console = ui.console
    preview_console = ui.preview_console
    scope_text, run_id = _clean_scope(options)
    scope = cast(
        Literal["all", "active-only", "run"],
        scope_text,
    )
    identity = discover_repository(Path.cwd())
    storage = RepositoryStorage(identity.repository_root)
    inventory = storage.inspect_storage()
    if not inventory.exists:
        if not ui.json_output:
            if ui.quiet:
                render_status(console, "RECEIPT DATA", "NOTHING TO DELETE")
            else:
                console.print(Text("Receipt cleanup: no .receipt/ storage exists."))
        return _finish(
            ui,
            status="NOTHING_TO_DELETE",
            exit_code=0,
            data=CleanOutputData(
                scope=scope,
                selected_run_id=run_id,
                files_deleted=0,
                directories_deleted=0,
                bytes_deleted=0,
                nothing_to_delete=True,
            ),
        )
    _render_storage_diagnostics(ui, inventory)
    try:
        preview_plan = storage.plan_clean(scope=scope, run_id=run_id)
    except StorageCleanupError:
        _render_clean_inventory(
            preview_console,
            inventory,
            None,
            scope=scope,
            run_id=run_id,
            verbose=options.verbose,
        )
        raise
    _render_clean_inventory(
        preview_console,
        inventory,
        preview_plan,
        scope=scope,
        run_id=run_id,
        verbose=options.verbose,
    )
    if not preview_plan.targets and not (
        scope == "all" and inventory.interrupted_clean
    ):
        if not ui.json_output:
            if ui.quiet:
                render_status(console, "RECEIPT DATA", "NOTHING TO DELETE")
            else:
                console.print(Text("Nothing in the selected scope needs deletion."))
        return _finish(
            ui,
            status="NOTHING_TO_DELETE",
            exit_code=0,
            data=CleanOutputData(
                scope=scope,
                selected_run_id=run_id,
                files_deleted=0,
                directories_deleted=0,
                bytes_deleted=0,
                nothing_to_delete=True,
            ),
        )
    if not options.yes and not _confirm("Delete exactly this Receipt-owned data?"):
        return _fail(
            ui,
            _cancelled_diagnostic(
                "Cancelled. No Receipt data was deleted.",
                "Run `receipt clean` again when ready.",
            ),
            status="CANCELLED",
        )

    with storage.operation_lock("clean") as operation_lock:
        _render_operation_lock_recovery(
            ui,
            operation_lock.recovered_stale_lock,
        )
        current_plan = storage.plan_clean(scope=scope, run_id=run_id)
        if current_plan != preview_plan:
            raise StorageCleanupError(
                "Receipt storage changed after the cleanup preview. "
                "No data was deleted; run `receipt clean` again."
            )
        result = storage.execute_clean(current_plan)
    if not ui.json_output:
        render_status(console, "RECEIPT DATA", "CLEANED")
        if not ui.quiet:
            console.print(
                Text(
                    f"Deleted {result.files_deleted} file(s), "
                    f"{result.directories_deleted} directory/directories, "
                    f"{result.bytes_deleted} bytes."
                )
            )
            console.print(
                Text("Receipt operational directories and .receipt/start.lock remain.")
            )
    return _finish(
        ui,
        status="CLEANED",
        exit_code=0,
        data=CleanOutputData(
            scope=scope,
            selected_run_id=run_id,
            files_deleted=result.files_deleted,
            directories_deleted=result.directories_deleted,
            bytes_deleted=result.bytes_deleted,
            nothing_to_delete=False,
        ),
    )


def clean(options: CleanOptions | None = None) -> int:
    """Remove only confirmed Receipt-owned data using an exact safe plan."""
    resolved = options or CleanOptions()
    ui = CommandOutput(
        command="clean",
        quiet=resolved.quiet,
        verbose=resolved.verbose,
        json_output=resolved.json_output,
    )
    try:
        return _run_clean(resolved, ui)
    except KeyboardInterrupt:
        return _fail(
            ui,
            _cancelled_diagnostic(
                "Cleanup was interrupted.",
                "Inspect the exact remaining scope with `receipt clean`.",
            ),
            status="CANCELLED",
        )
    except ReceiptError as error:
        return _fail(ui, diagnostic_from_exception(error))
    except ValidationError:
        return _fail(
            ui,
            diagnostic(
                DiagnosticCode.CORRUPT_STATE,
                "Receipt storage validation failed during cleanup.",
                "No unknown repository data was selected; inspect .receipt/ manually.",
            ),
        )
    except Exception as error:
        return _fail(ui, diagnostic_from_exception(error))


__all__ = [
    "DEFAULT_COMMAND_TIMEOUT_SECONDS",
    "CleanOptions",
    "ShowOptions",
    "StartOptions",
    "VerifyOptions",
    "clean",
    "resolve_start_request",
    "show",
    "start",
    "verify",
]
