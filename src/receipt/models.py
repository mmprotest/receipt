"""Typed contracts for command capture, Git state, and receipt evidence."""

from __future__ import annotations

import hashlib
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal, Self, TypeAlias

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    model_validator,
)

SCHEMA_VERSION: Literal["receipt-v1"] = "receipt-v1"
ACTIVE_SCHEMA_VERSION: Literal["active-v1"] = "active-v1"
FINGERPRINT_SCHEMA_VERSION: Literal["working-tree-v1"] = "working-tree-v1"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
GIT_OBJECT_ID_PATTERN = r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$"
RUN_ID_PATTERN = r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$"

DEFAULT_TEST_FILE_PATTERNS = (
    "tests/**",
    "test/**",
    "spec/**",
    "**/tests/**",
    "**/test/**",
    "**/spec/**",
    "test_*.py",
    "**/test_*.py",
    "*_test.py",
    "**/*_test.py",
    "*.test.js",
    "**/*.test.js",
    "*.test.jsx",
    "**/*.test.jsx",
    "*.test.ts",
    "**/*.test.ts",
    "*.test.tsx",
    "**/*.test.tsx",
    "*.spec.js",
    "**/*.spec.js",
    "*.spec.jsx",
    "**/*.spec.jsx",
    "*.spec.ts",
    "**/*.spec.ts",
    "*.spec.tsx",
    "**/*.spec.tsx",
)
DEFAULT_CI_FILE_PATTERNS = (
    ".github/workflows/**",
    ".gitlab-ci.yml",
    ".circleci/**",
    ".buildkite/**",
    "azure-pipelines.yml",
    "Jenkinsfile",
    "bitbucket-pipelines.yml",
    ".travis.yml",
    "appveyor.yml",
)
DEFAULT_DEPENDENCY_MANIFEST_PATTERNS = (
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements*.txt",
    "**/requirements*.txt",
    "Pipfile",
    "package.json",
    "**/package.json",
    "Cargo.toml",
    "**/Cargo.toml",
    "go.mod",
    "**/go.mod",
    "Gemfile",
    "**/Gemfile",
    "pom.xml",
    "**/pom.xml",
    "build.gradle",
    "**/build.gradle",
    "build.gradle.kts",
    "**/build.gradle.kts",
    "composer.json",
    "**/composer.json",
    "*.csproj",
    "**/*.csproj",
)
DEFAULT_DEPENDENCY_LOCKFILE_PATTERNS = (
    "uv.lock",
    "poetry.lock",
    "pdm.lock",
    "Pipfile.lock",
    "package-lock.json",
    "**/package-lock.json",
    "yarn.lock",
    "**/yarn.lock",
    "pnpm-lock.yaml",
    "**/pnpm-lock.yaml",
    "Cargo.lock",
    "**/Cargo.lock",
    "go.sum",
    "**/go.sum",
    "Gemfile.lock",
    "**/Gemfile.lock",
    "composer.lock",
    "**/composer.lock",
)

Sha256: TypeAlias = Annotated[str, Field(pattern=SHA256_PATTERN)]
GitObjectId: TypeAlias = Annotated[str, Field(pattern=GIT_OBJECT_ID_PATTERN)]
RepositoryPath: TypeAlias = Annotated[str, Field(min_length=1)]


class ReceiptModel(BaseModel):
    """Strict base model for receipt-v1 records."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ExpectedResult(StrEnum):
    """Expected result declared by the user."""

    PASS = "pass"
    FAIL = "fail"


class ObservedResult(StrEnum):
    """Normalised result observed from a check process."""

    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"


class Verdict(StrEnum):
    """Public receipt verdict."""

    PASS = "PASS"
    FAIL = "FAIL"
    STALE = "STALE"
    ERROR = "ERROR"


FinalVerdict: TypeAlias = Literal[Verdict.PASS, Verdict.FAIL, Verdict.ERROR]


class ShellMode(StrEnum):
    """How the exact check command is intended to execute."""

    DIRECT = "direct"
    EXPLICIT_SHELL = "explicit-shell"


class ExpectationKind(StrEnum):
    """Portable command-result expectation."""

    PASS = "pass"
    FAIL = "fail"
    EXIT = "exit"


class CommandOutcome(StrEnum):
    """How an attempted command execution ended."""

    COMPLETED = "completed"
    TIMED_OUT = "timed-out"
    CANCELLED = "cancelled"
    LAUNCH_ERROR = "launch-error"


class CommandLaunchError(StrEnum):
    """Launch failures that are safe to persist without host details."""

    EXECUTABLE_NOT_FOUND = "executable-not-found"
    OS_ERROR = "os-error"


class ChangeStatus(StrEnum):
    """Portable changed-file status."""

    ADDED = "added"
    COPIED = "copied"
    DELETED = "deleted"
    MODIFIED = "modified"
    RENAMED = "renamed"
    TYPE_CHANGED = "type-changed"
    UNMERGED = "unmerged"
    UNKNOWN = "unknown"


class TrackedDiffKind(StrEnum):
    """Which tracked transition a canonical patch represents."""

    STAGED = "staged"
    UNSTAGED = "unstaged"


class UntrackedFileKind(StrEnum):
    """Safely supported untracked entry types."""

    REGULAR = "regular"
    SYMLINK = "symlink"


class PolicyRule(StrEnum):
    """Transparent rules permitted by the v0.1 constitution."""

    ALLOWED_PATHS = "allowed-paths"
    FORBIDDEN_PATHS = "forbidden-paths"
    MAXIMUM_FILES = "maximum-files"
    PROTECTED_TESTS = "protected-tests"
    PROTECTED_CI = "protected-ci"
    DELETED_FILES = "deleted-files"
    ADDED_DEPENDENCIES = "added-dependencies"
    NEW_SKIP_OR_XFAIL = "new-skip-or-xfail"
    REMOVED_ASSERTION_LIKE_CALLS = "removed-assertion-like-calls"
    INCREASED_TIMEOUT_LIKE_VALUES = "increased-timeout-like-values"
    INCREASED_RETRY_LIKE_VALUES = "increased-retry-like-values"
    VERIFICATION_COMMAND_CHANGED = "verification-command-changed"
    REQUIRED_EVIDENCE_MISSING = "required-evidence-missing"


POLICY_RULE_ORDER = (
    PolicyRule.ALLOWED_PATHS,
    PolicyRule.FORBIDDEN_PATHS,
    PolicyRule.MAXIMUM_FILES,
    PolicyRule.PROTECTED_TESTS,
    PolicyRule.PROTECTED_CI,
    PolicyRule.ADDED_DEPENDENCIES,
    PolicyRule.DELETED_FILES,
    PolicyRule.NEW_SKIP_OR_XFAIL,
    PolicyRule.REMOVED_ASSERTION_LIKE_CALLS,
    PolicyRule.INCREASED_TIMEOUT_LIKE_VALUES,
    PolicyRule.INCREASED_RETRY_LIKE_VALUES,
)


class PolicyOutcome(StrEnum):
    """Internal deterministic result of one transparent policy rule."""

    PASS = "PASS"
    FAIL = "FAIL"
    WARNING = "WARNING"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class PolicyEvidenceKind(StrEnum):
    """Portable evidence shapes emitted by policy checks."""

    CHANGED_FILE = "changed-file"
    ADDED_LINE = "added-line"
    REMOVED_LINE = "removed-line"
    VALUE_INCREASE = "value-increase"
    FILE_COUNT = "file-count"


class CommandSpec(ReceiptModel):
    """Exact command declaration; only one check is supported in v0.1."""

    name: Annotated[str, Field(max_length=256)] | None = None
    argv: tuple[str, ...] = ()
    shell_mode: ShellMode
    shell_command: str | None
    shell_executable: str | None = None
    display: str = Field(min_length=1, max_length=32_768)
    working_directory: Literal["."]
    timeout_seconds: Annotated[float, Field(gt=0, le=86_400)]

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        if self.name is not None and not self.name.strip():
            raise ValueError("command name cannot be blank")
        if "\x00" in self.display:
            raise ValueError("command display cannot contain NUL")
        if self.shell_mode is ShellMode.DIRECT:
            if not self.argv or not self.argv[0].strip():
                raise ValueError("argv mode requires a non-empty executable")
            if self.shell_command is not None:
                raise ValueError("argv mode cannot contain a shell command")
            if self.shell_executable is not None:
                raise ValueError("argv mode cannot contain a shell executable")
            if any("\x00" in argument for argument in self.argv):
                raise ValueError("argv cannot contain NUL")
            if len(self.argv) > 1_024:
                raise ValueError("argv contains too many arguments")
            if sum(len(argument.encode("utf-8")) for argument in self.argv) > 32_768:
                raise ValueError("argv exceeds the declaration size limit")
        else:
            if self.argv:
                raise ValueError("explicit shell mode cannot contain argv")
            if self.shell_command is None or not self.shell_command.strip():
                raise ValueError("explicit shell mode requires shell text")
            if self.shell_executable is None or not self.shell_executable.strip():
                raise ValueError("explicit shell mode requires a shell executable")
            if "\x00" in self.shell_command:
                raise ValueError("shell text cannot contain NUL")
            if "\x00" in self.shell_executable:
                raise ValueError("shell executable cannot contain NUL")
            if len(self.shell_command.encode("utf-8")) > 32_768:
                raise ValueError("shell text exceeds the declaration size limit")
        return self


class CommandExpectation(ReceiptModel):
    """Expected command result: pass, fail, or one exact exit code."""

    kind: ExpectationKind
    exit_code: int | None = None

    @model_validator(mode="after")
    def validate_exit_code(self) -> Self:
        if self.kind is ExpectationKind.EXIT and self.exit_code is None:
            raise ValueError("an exact expectation requires an exit code")
        if self.kind is not ExpectationKind.EXIT and self.exit_code is not None:
            raise ValueError("pass/fail expectations cannot contain an exit code")
        return self

    @classmethod
    def parse(cls, value: str) -> Self:
        """Parse the documented ``pass``, ``fail``, or ``exit:<n>`` syntax."""
        normalised = value.strip().lower()
        if normalised == "pass":
            return cls(kind=ExpectationKind.PASS)
        if normalised == "fail":
            return cls(kind=ExpectationKind.FAIL)
        if normalised.startswith("exit:"):
            raw_code = normalised[5:]
            if not raw_code or raw_code in {"+", "-"}:
                raise ValueError("expectation must be pass, fail, or exit:<integer>")
            try:
                exit_code = int(raw_code, 10)
            except ValueError as error:
                raise ValueError(
                    "expectation must be pass, fail, or exit:<integer>"
                ) from error
            return cls(kind=ExpectationKind.EXIT, exit_code=exit_code)
        raise ValueError("expectation must be pass, fail, or exit:<integer>")

    def matches(self, exit_code: int) -> bool:
        """Return whether a completed process result meets this expectation."""
        if self.kind is ExpectationKind.PASS:
            return exit_code == 0
        if self.kind is ExpectationKind.FAIL:
            return exit_code != 0
        return exit_code == self.exit_code

    def describe(self) -> str:
        """Return the stable user-facing expectation text."""
        if self.kind is ExpectationKind.EXIT:
            return f"exit:{self.exit_code}"
        return self.kind.value


class OutputEvidence(ReceiptModel):
    """Repository-relative output evidence reference and content digest."""

    path: Annotated[str, Field(min_length=1, max_length=1_024)]
    sha256: Sha256
    bytes: NonNegativeInt
    terminal_output_truncated: bool


class CommandExecution(ReceiptModel):
    """Recorded facts from one controlled command execution."""

    command: CommandSpec
    expectation: CommandExpectation
    outcome: CommandOutcome
    started_at: AwareDatetime
    ended_at: AwareDatetime
    exit_code: int | None
    expectation_met: bool
    timed_out: bool
    cancelled: bool
    launch_error: CommandLaunchError | None
    stdout: OutputEvidence
    stderr: OutputEvidence

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        if self.ended_at < self.started_at:
            raise ValueError("command end time cannot precede start time")
        if self.outcome is CommandOutcome.COMPLETED:
            if self.exit_code is None:
                raise ValueError("completed commands require an exit code")
            if self.timed_out or self.cancelled or self.launch_error is not None:
                raise ValueError("completed command flags are inconsistent")
            expected_met = self.expectation.matches(self.exit_code)
        elif self.outcome is CommandOutcome.TIMED_OUT:
            if not self.timed_out or self.cancelled or self.launch_error is not None:
                raise ValueError("timeout command flags are inconsistent")
            expected_met = False
        elif self.outcome is CommandOutcome.CANCELLED:
            if self.timed_out or not self.cancelled or self.launch_error is not None:
                raise ValueError("cancelled command flags are inconsistent")
            expected_met = False
        else:
            if (
                self.exit_code is not None
                or self.timed_out
                or self.cancelled
                or self.launch_error is None
            ):
                raise ValueError("launch-error command flags are inconsistent")
            expected_met = False
        if self.expectation_met is not expected_met:
            raise ValueError("expectation_met does not match the recorded outcome")
        return self


CheckCommand: TypeAlias = CommandSpec
EvidenceFile: TypeAlias = OutputEvidence
CheckExecution: TypeAlias = CommandExecution


class UntrackedFile(ReceiptModel):
    """Untracked path and content digest included in a tree fingerprint."""

    path: RepositoryPath
    content_sha256: Sha256
    mode: str | None


class GitState(ReceiptModel):
    """Deterministic description of a captured Git working state."""

    base_commit: GitObjectId
    branch: str | None
    detached_head: bool
    fingerprint_sha256: Sha256
    staged_diff_sha256: Sha256
    unstaged_diff_sha256: Sha256
    untracked_files: tuple[UntrackedFile, ...]


class RepositoryIdentity(ReceiptModel):
    """Local repository identity recorded outside canonical fingerprints."""

    repository_root: Path
    head_sha: GitObjectId
    branch: str | None
    detached_head: bool


class GitStatus(ReceiptModel):
    """One parsed porcelain-v2 working-tree status record."""

    path: RepositoryPath
    previous_path: RepositoryPath | None
    index_status: ChangeStatus | None
    worktree_status: ChangeStatus | None
    untracked: bool
    submodule: str | None
    head_mode: str | None
    index_mode: str | None
    worktree_mode: str | None
    head_oid: GitObjectId | None
    index_oid: GitObjectId | None
    rename_score: NonNegativeInt | None
    conflict_modes: tuple[str, str, str] | None
    conflict_oids: tuple[GitObjectId, GitObjectId, GitObjectId] | None


class TrackedDiff(ReceiptModel):
    """Canonical staged or unstaged patch bytes and digest."""

    kind: TrackedDiffKind
    patch: bytes = Field(repr=False)
    sha256: Sha256
    byte_count: NonNegativeInt


class UntrackedFileRecord(ReceiptModel):
    """Raw-content evidence for one safe untracked entry."""

    path: RepositoryPath
    kind: UntrackedFileKind
    content_sha256: Sha256
    size_bytes: NonNegativeInt
    mode: str
    line_count: NonNegativeInt | None
    content: bytes = Field(repr=False)

    @model_validator(mode="after")
    def validate_content(self) -> Self:
        if len(self.content) != self.size_bytes:
            raise ValueError("untracked content size does not match its record")
        if hashlib.sha256(self.content).hexdigest() != self.content_sha256:
            raise ValueError("untracked content digest does not match its record")
        if self.kind is UntrackedFileKind.SYMLINK and self.line_count is not None:
            raise ValueError("symlink records cannot contain a line count")
        return self


class BaselineEvidence(ReceiptModel):
    """Baseline Git state and declared-check result."""

    state: GitState
    fingerprint: WorkingTreeFingerprint
    execution: CommandExecution

    @model_validator(mode="after")
    def validate_fingerprint(self) -> Self:
        if self.state.fingerprint_sha256 != self.fingerprint.sha256:
            raise ValueError("baseline state and fingerprint do not agree")
        return self


class ChangedFile(ReceiptModel):
    """One entry in the normalised changed-file manifest."""

    path: RepositoryPath
    status: ChangeStatus
    previous_path: RepositoryPath | None
    old_mode: str | None
    new_mode: str | None
    additions: NonNegativeInt | None
    deletions: NonNegativeInt | None
    content_sha256: Sha256 | None


class ChangeStatistics(ReceiptModel):
    """Deterministic changed-file and line totals."""

    files_changed: NonNegativeInt
    lines_added: NonNegativeInt
    lines_deleted: NonNegativeInt
    binary_files: NonNegativeInt
    staged_files: NonNegativeInt
    unstaged_files: NonNegativeInt
    untracked_files: NonNegativeInt
    deleted_files: NonNegativeInt
    renamed_files: NonNegativeInt
    copied_files: NonNegativeInt
    mode_changed_files: NonNegativeInt


class WorkingTreeSnapshot(ReceiptModel):
    """Complete read-only state captured for fingerprinting."""

    identity: RepositoryIdentity
    statuses: tuple[GitStatus, ...]
    staged_diff: TrackedDiff
    unstaged_diff: TrackedDiff
    untracked_files: tuple[UntrackedFileRecord, ...]
    changed_files: tuple[ChangedFile, ...]
    statistics: ChangeStatistics


class WorkingTreeFingerprint(ReceiptModel):
    """SHA-256 over the canonical location- and time-independent payload."""

    schema_version: Literal["working-tree-v1"]
    algorithm: Literal["sha256"]
    sha256: Sha256
    canonical_json: str


class FileEvidence(ReceiptModel):
    """Repository-local immutable file reference and exact digest."""

    path: Annotated[str, Field(min_length=1, max_length=1_024)]
    sha256: Sha256
    bytes: NonNegativeInt


class ChangeManifest(ReceiptModel):
    """Canonical transition from the session base commit to verified state."""

    base_commit: GitObjectId
    canonical_diff_sha256: Sha256
    diff: FileEvidence
    changed_files: FileEvidence
    files: tuple[ChangedFile, ...]
    statistics: ChangeStatistics

    @model_validator(mode="after")
    def validate_change_evidence(self) -> Self:
        if self.canonical_diff_sha256 != self.diff.sha256:
            raise ValueError("canonical diff hashes do not agree")
        if self.statistics.files_changed != len(self.files):
            raise ValueError("changed-file count does not match the manifest")
        paths = [item.path for item in self.files]
        if paths != sorted(paths, key=lambda item: item.encode("utf-8")):
            raise ValueError("changed-file manifest must use canonical path ordering")
        if len(paths) != len(set(paths)):
            raise ValueError("changed-file manifest contains duplicate paths")
        return self


class PolicyClassification(ReceiptModel):
    """Configurable, repository-agnostic file classifiers."""

    test_files: tuple[str, ...] = DEFAULT_TEST_FILE_PATTERNS
    ci_files: tuple[str, ...] = DEFAULT_CI_FILE_PATTERNS
    dependency_manifests: tuple[str, ...] = DEFAULT_DEPENDENCY_MANIFEST_PATTERNS
    dependency_lockfiles: tuple[str, ...] = DEFAULT_DEPENDENCY_LOCKFILE_PATTERNS

    @model_validator(mode="after")
    def validate_patterns(self) -> Self:
        for pattern in (
            *self.test_files,
            *self.ci_files,
            *self.dependency_manifests,
            *self.dependency_lockfiles,
        ):
            if not pattern or "\x00" in pattern or len(pattern) > 4_096:
                raise ValueError(
                    "classification patterns must be non-empty bounded text"
                )
        return self


class PolicyConfiguration(ReceiptModel):
    """Policy inputs recorded exactly with the receipt."""

    allowed_paths: tuple[str, ...] = ()
    forbidden_paths: tuple[str, ...] = ()
    max_files: PositiveInt | None = None
    tests_may_change: bool = False
    ci_may_change: bool = False
    dependencies_may_change: bool = False
    block_deleted_files: bool = True
    block_new_skips: bool = True
    block_removed_assertions: bool = True
    block_increased_timeouts: bool = False
    block_increased_retries: bool = False
    classification: PolicyClassification = Field(default_factory=PolicyClassification)

    @model_validator(mode="after")
    def validate_patterns(self) -> Self:
        for pattern in (*self.allowed_paths, *self.forbidden_paths):
            if not pattern or "\x00" in pattern or len(pattern) > 4_096:
                raise ValueError("scope patterns must be non-empty bounded text")
        return self


class ResourceLimits(ReceiptModel):
    """Persisted safety and local-storage warning thresholds."""

    terminal_output_bytes: int = Field(
        default=8 * 1024,
        ge=0,
        le=16 * 1024 * 1024,
    )
    max_untracked_file_bytes: int = Field(
        default=16 * 1024 * 1024,
        ge=0,
        le=1024 * 1024 * 1024 * 1024,
    )
    max_untracked_total_bytes: int = Field(
        default=64 * 1024 * 1024,
        ge=0,
        le=1024 * 1024 * 1024 * 1024,
    )
    evidence_warning_bytes: int = Field(
        default=100 * 1024 * 1024,
        ge=0,
        le=1024 * 1024 * 1024 * 1024,
    )
    retained_run_warning: int = Field(default=100, ge=1, le=1_000_000)

    @model_validator(mode="after")
    def validate_untracked_limits(self) -> Self:
        if self.max_untracked_total_bytes < self.max_untracked_file_bytes:
            raise ValueError(
                "total untracked byte limit cannot be smaller than the per-file limit"
            )
        return self


class StartRequest(ReceiptModel):
    """Resolved start declaration after CLI/config/default precedence."""

    claim: str = Field(min_length=1, max_length=4_096)
    command: CommandSpec
    before: CommandExpectation
    after: CommandExpectation
    allow_no_change: bool = False
    policies: PolicyConfiguration
    limits: ResourceLimits = Field(default_factory=ResourceLimits)

    @model_validator(mode="after")
    def validate_claim(self) -> Self:
        if not self.claim.strip():
            raise ValueError("claim cannot be blank")
        if "\x00" in self.claim:
            raise ValueError("claim cannot contain NUL")
        return self


class PolicyEvidence(ReceiptModel):
    """One concrete changed-file or exact diff-line observation."""

    kind: PolicyEvidenceKind
    old_line_number: NonNegativeInt | None = None
    new_line_number: NonNegativeInt | None = None
    old_text: str | None = None
    new_text: str | None = None
    old_value: float | None = None
    new_value: float | None = None
    detail: str = Field(min_length=1, max_length=16_384)

    @model_validator(mode="after")
    def validate_shape(self) -> Self:
        if self.kind is PolicyEvidenceKind.ADDED_LINE:
            if self.new_line_number is None or self.new_text is None:
                raise ValueError("added-line evidence requires a new line")
        elif self.kind is PolicyEvidenceKind.REMOVED_LINE:
            if self.old_line_number is None or self.old_text is None:
                raise ValueError("removed-line evidence requires an old line")
        elif self.kind is PolicyEvidenceKind.VALUE_INCREASE and (
            self.old_line_number is None
            or self.new_line_number is None
            or self.old_text is None
            or self.new_text is None
            or self.old_value is None
            or self.new_value is None
            or self.new_value <= self.old_value
        ):
            raise ValueError("value-increase evidence is incomplete")
        return self


class PolicyRuleResult(ReceiptModel):
    """Aggregate result for one stable policy rule ID."""

    rule: PolicyRule
    blocking: bool
    outcome: PolicyOutcome
    finding_count: NonNegativeInt
    explanation: str = Field(min_length=1, max_length=4_096)
    limitations: tuple[str, ...]

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        if self.outcome in {PolicyOutcome.FAIL, PolicyOutcome.WARNING}:
            if self.finding_count == 0:
                raise ValueError("failure and warning results require findings")
        elif self.finding_count != 0:
            raise ValueError("pass and not-applicable results cannot have findings")
        if self.outcome is PolicyOutcome.FAIL and not self.blocking:
            raise ValueError("FAIL policy results must be blocking")
        if self.outcome is PolicyOutcome.WARNING and self.blocking:
            raise ValueError("WARNING policy results cannot be blocking")
        return self


class PolicyFinding(ReceiptModel):
    """Concrete, deterministic policy evidence."""

    rule: PolicyRule
    blocking: bool
    outcome: Literal[PolicyOutcome.FAIL, PolicyOutcome.WARNING]
    file: RepositoryPath | None
    evidence: tuple[PolicyEvidence, ...] = Field(min_length=1)
    explanation: str = Field(min_length=1, max_length=4_096)
    limitations: tuple[str, ...]

    @model_validator(mode="after")
    def validate_outcome(self) -> Self:
        if self.outcome is PolicyOutcome.FAIL and not self.blocking:
            raise ValueError("FAIL findings must be blocking")
        if self.outcome is PolicyOutcome.WARNING and self.blocking:
            raise ValueError("WARNING findings cannot be blocking")
        return self


class PolicyEvaluation(ReceiptModel):
    """Recorded configuration, findings, and fail-closed evidence gaps."""

    configuration: PolicyConfiguration
    passed: bool
    results: tuple[PolicyRuleResult, ...]
    findings: tuple[PolicyFinding, ...]
    unknown_required_evidence: tuple[str, ...]

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        rules = [result.rule for result in self.results]
        if tuple(rules) != POLICY_RULE_ORDER:
            raise ValueError("policy results do not use the required stable rule order")
        findings_by_rule: dict[PolicyRule, int] = {}
        for finding in self.findings:
            findings_by_rule[finding.rule] = findings_by_rule.get(finding.rule, 0) + 1
        for result in self.results:
            rule_findings = tuple(
                finding for finding in self.findings if finding.rule is result.rule
            )
            if len(rule_findings) != result.finding_count:
                raise ValueError("policy result count does not match its findings")
            if any(
                finding.blocking is not result.blocking
                or finding.outcome is not result.outcome
                for finding in rule_findings
            ):
                raise ValueError("policy result severity does not match its findings")
            expected_outcome = (
                PolicyOutcome.FAIL
                if result.blocking and result.finding_count
                else (PolicyOutcome.WARNING if result.finding_count else result.outcome)
            )
            if result.outcome is not expected_outcome:
                raise ValueError("policy result outcome does not match its findings")
        if set(findings_by_rule) - set(rules):
            raise ValueError("policy finding has no corresponding rule result")
        expected = (
            not any(finding.blocking for finding in self.findings)
            and not self.unknown_required_evidence
        )
        if self.passed is not expected:
            raise ValueError("policy pass flag does not match findings/evidence gaps")
        return self


class VerificationEvidence(ReceiptModel):
    """Verified Git state and declared-check result."""

    state: GitState
    fingerprint: WorkingTreeFingerprint
    execution: CommandExecution

    @model_validator(mode="after")
    def validate_fingerprint(self) -> Self:
        if self.state.fingerprint_sha256 != self.fingerprint.sha256:
            raise ValueError("verification state and fingerprint do not agree")
        return self


class ActiveSession(ReceiptModel):
    """Versioned active baseline written only after expectation success."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "$id": "https://receipt.dev/schemas/active-v1.schema.json",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
        },
    )

    schema_version: Literal["active-v1"]
    tool_version: str = Field(min_length=1)
    run_id: str = Field(pattern=RUN_ID_PATTERN)
    repository_root: Literal["."]
    started_at: AwareDatetime
    request: StartRequest
    baseline_state: GitState
    baseline_fingerprint: WorkingTreeFingerprint
    baseline_execution: CommandExecution
    active_sha256: Sha256

    @model_validator(mode="after")
    def validate_baseline(self) -> Self:
        if self.baseline_execution.command != self.request.command:
            raise ValueError("baseline execution command differs from the request")
        if self.baseline_execution.expectation != self.request.before:
            raise ValueError("baseline expectation differs from the request")
        if not self.baseline_execution.expectation_met:
            raise ValueError("an active session requires a successful baseline")
        if self.baseline_state.fingerprint_sha256 != self.baseline_fingerprint.sha256:
            raise ValueError("baseline fingerprint fields do not agree")
        evidence_prefix = f".receipt/evidence/{self.run_id}/"
        if self.baseline_execution.stdout.path != (
            evidence_prefix + "baseline.stdout.txt"
        ):
            raise ValueError("active stdout evidence path is invalid")
        if self.baseline_execution.stderr.path != (
            evidence_prefix + "baseline.stderr.txt"
        ):
            raise ValueError("active stderr evidence path is invalid")
        if self.started_at > self.baseline_execution.started_at:
            raise ValueError("active session starts after its baseline execution")
        return self


class ReceiptV1(ReceiptModel):
    """Versioned final receipt envelope.

    ``receipt_sha256`` is defined over canonical JSON with that field omitted.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "$id": "https://receipt.dev/schemas/receipt-v1.schema.json",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
        },
    )

    schema_version: Literal["receipt-v1"]
    tool_version: str = Field(min_length=1)
    run_id: str = Field(pattern=RUN_ID_PATTERN)
    session_id: str = Field(pattern=RUN_ID_PATTERN)
    claim: str = Field(min_length=1, max_length=4_096)
    repository_root: Literal["."]
    started_at: AwareDatetime
    completed_at: AwareDatetime
    allow_no_change: bool | None = None
    repository_change_detected: bool | None = None
    baseline: BaselineEvidence
    change: ChangeManifest
    verification: VerificationEvidence
    policies: PolicyEvaluation
    limits: ResourceLimits
    verdict: FinalVerdict
    receipt_sha256: Sha256

    @model_validator(mode="after")
    def validate_receipt(self) -> Self:
        if self.completed_at < self.started_at:
            raise ValueError("receipt completion precedes session start")
        if (self.allow_no_change is None) is not (
            self.repository_change_detected is None
        ):
            raise ValueError(
                "receipt change configuration and finding must be recorded together"
            )
        if (
            self.allow_no_change is None
            and {
                "allow_no_change",
                "repository_change_detected",
            }
            & self.model_fields_set
        ):
            raise ValueError(
                "historical change fields must be omitted rather than null"
            )
        if self.baseline.execution.command != self.verification.execution.command:
            raise ValueError("verification command differs from the stored baseline")
        if not self.baseline.execution.expectation_met:
            raise ValueError("receipt baseline did not meet its expectation")
        evidence_prefix = f".receipt/evidence/{self.run_id}/"
        expected_paths = {
            self.baseline.execution.stdout.path: "baseline.stdout.txt",
            self.baseline.execution.stderr.path: "baseline.stderr.txt",
            self.verification.execution.stdout.path: "verification.stdout.txt",
            self.verification.execution.stderr.path: "verification.stderr.txt",
            self.change.diff.path: "diff.patch",
            self.change.changed_files.path: "changed-files.json",
        }
        for path, name in expected_paths.items():
            if path != evidence_prefix + name:
                raise ValueError("receipt evidence path is invalid")
        if self.change.base_commit != self.baseline.state.base_commit:
            raise ValueError("change base does not match the baseline commit")
        change_requirement_met = True
        if self.repository_change_detected is not None:
            expected_change_detected = (
                self.baseline.fingerprint.sha256 != self.verification.fingerprint.sha256
            )
            if self.repository_change_detected is not expected_change_detected:
                raise ValueError(
                    "repository-change finding does not match the bound fingerprints"
                )
            change_requirement_met = self.repository_change_detected or bool(
                self.allow_no_change
            )
        success = (
            self.verification.execution.expectation_met
            and self.policies.passed
            and not self.policies.unknown_required_evidence
            and change_requirement_met
        )
        if self.verdict is Verdict.PASS and not success:
            raise ValueError("PASS requires the expectation and all policies")
        if self.verdict is Verdict.FAIL and (
            success
            or self.verification.execution.outcome is not CommandOutcome.COMPLETED
        ):
            raise ValueError("FAIL requires a completed expectation or policy mismatch")
        if self.verdict is Verdict.ERROR and (
            self.verification.execution.outcome is CommandOutcome.COMPLETED
            and not self.policies.unknown_required_evidence
        ):
            raise ValueError("ERROR requires an execution or required-evidence error")
        return self


def receipt_v1_json_schema() -> dict[str, object]:
    """Return the authoritative Pydantic-generated receipt-v1 JSON Schema."""
    return ReceiptV1.model_json_schema()


def active_v1_json_schema() -> dict[str, object]:
    """Return the authoritative Pydantic-generated active-v1 JSON Schema."""
    return ActiveSession.model_json_schema()


__all__ = [
    "ACTIVE_SCHEMA_VERSION",
    "DEFAULT_CI_FILE_PATTERNS",
    "DEFAULT_DEPENDENCY_LOCKFILE_PATTERNS",
    "DEFAULT_DEPENDENCY_MANIFEST_PATTERNS",
    "DEFAULT_TEST_FILE_PATTERNS",
    "FINGERPRINT_SCHEMA_VERSION",
    "POLICY_RULE_ORDER",
    "SCHEMA_VERSION",
    "ActiveSession",
    "BaselineEvidence",
    "ChangeManifest",
    "ChangeStatistics",
    "ChangeStatus",
    "ChangedFile",
    "CheckCommand",
    "CheckExecution",
    "CommandExecution",
    "CommandExpectation",
    "CommandLaunchError",
    "CommandOutcome",
    "CommandSpec",
    "EvidenceFile",
    "ExpectationKind",
    "ExpectedResult",
    "FileEvidence",
    "FinalVerdict",
    "GitState",
    "GitStatus",
    "ObservedResult",
    "OutputEvidence",
    "PolicyClassification",
    "PolicyConfiguration",
    "PolicyEvaluation",
    "PolicyEvidence",
    "PolicyEvidenceKind",
    "PolicyFinding",
    "PolicyOutcome",
    "PolicyRule",
    "PolicyRuleResult",
    "ReceiptV1",
    "RepositoryIdentity",
    "ResourceLimits",
    "ShellMode",
    "StartRequest",
    "TrackedDiff",
    "TrackedDiffKind",
    "UntrackedFile",
    "UntrackedFileKind",
    "UntrackedFileRecord",
    "Verdict",
    "VerificationEvidence",
    "WorkingTreeFingerprint",
    "WorkingTreeSnapshot",
    "active_v1_json_schema",
    "receipt_v1_json_schema",
]
