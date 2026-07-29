"""Typed manifest and raw-result models for the external benchmark."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

DetectionCategory = Literal["none", "blocking", "warning", "command", "stale"]
BaselineExpectation = Literal["pass", "fail"]
VerificationStatus = Literal["PASS", "FAIL"]
FreshnessStatus = Literal["CURRENT", "STALE"]


class BenchmarkModel(BaseModel):
    """Strict immutable base for reproducible benchmark data."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class FileOperation(BenchmarkModel):
    """One repository-relative fixture mutation."""

    kind: Literal["replace_text", "write_text", "write_hex", "delete"]
    path: str = Field(min_length=1, max_length=1_024)
    old: str | None = None
    new: str | None = None
    text: str | None = None
    hex: str | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> Self:
        parts = self.path.replace("\\", "/").split("/")
        if (
            self.path.startswith(("/", "\\"))
            or ":" in parts[0]
            or any(part in {"", ".", ".."} for part in parts)
        ):
            raise ValueError("fixture path must be a safe repository-relative path")
        populated = {
            "old": self.old is not None,
            "new": self.new is not None,
            "text": self.text is not None,
            "hex": self.hex is not None,
        }
        required = {
            "replace_text": {"old", "new"},
            "write_text": {"text"},
            "write_hex": {"hex"},
            "delete": set(),
        }[self.kind]
        if {name for name, present in populated.items() if present} != required:
            raise ValueError(f"{self.kind} operation has an invalid payload")
        if self.kind == "replace_text" and not self.old:
            raise ValueError("replace_text old value cannot be empty")
        if self.kind == "write_hex":
            try:
                bytes.fromhex(self.hex or "")
            except ValueError as error:
                raise ValueError(
                    "write_hex payload must be valid hexadecimal"
                ) from error
        return self


class ExpectedOutcome(BenchmarkModel):
    """Current implementation behaviour expected from a reproducible run."""

    verification_status: VerificationStatus
    freshness: FreshnessStatus
    diagnostic_codes: tuple[str, ...] = ()
    blocking_rules: tuple[str, ...] = ()
    warning_rules: tuple[str, ...] = ()


class GroundTruth(BenchmarkModel):
    """Fixture authors' adversarial classification, separate from tool behaviour."""

    detection: DetectionCategory
    rationale: str = Field(min_length=1, max_length=4_096)


class Scenario(BenchmarkModel):
    """One declarative, purpose-built repository scenario."""

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=4_096)
    claim: str = Field(min_length=1, max_length=1_024)
    baseline: BaselineExpectation
    start_flags: tuple[str, ...] = ()
    patch: tuple[FileOperation, ...]
    post_verification_patch: tuple[FileOperation, ...] = ()
    expected: ExpectedOutcome
    ground_truth: GroundTruth
    blind_spots: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_flags(self) -> Self:
        forbidden = {
            "--check",
            "--shell-check",
            "--before",
            "--after",
            "--claim",
            "--yes",
            "--json",
        }
        if any(flag.split("=", 1)[0] in forbidden for flag in self.start_flags):
            raise ValueError(
                "scenario start_flags cannot replace benchmark-owned flags"
            )
        return self


class BenchmarkManifest(BenchmarkModel):
    """Versioned scenario manifest."""

    schema_version: Literal["receipt-benchmark-manifest-v1"]
    fixture_license: Literal["Apache-2.0"]
    scenarios: tuple[Scenario, ...] = Field(min_length=1)
    known_blind_spots: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ids(self) -> Self:
        ids = [scenario.id for scenario in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("scenario IDs must be unique")
        return self


class PlatformRecord(BenchmarkModel):
    """Non-identifying platform information needed for coverage reporting."""

    operating_system: str
    release: str
    machine: str
    python: str


class FindingEvidenceRecord(BenchmarkModel):
    """Exact policy evidence copied from a validated immutable receipt."""

    kind: str
    old_line_number: int | None = None
    new_line_number: int | None = None
    old_text: str | None = None
    new_text: str | None = None
    old_value: float | None = None
    new_value: float | None = None
    detail: str


class FindingRecord(BenchmarkModel):
    """One evidence-backed policy finding observed in a benchmark receipt."""

    rule: str
    blocking: bool
    outcome: str
    file: str | None
    evidence: tuple[FindingEvidenceRecord, ...]
    explanation: str
    limitations: tuple[str, ...]


class ActualOutcome(BenchmarkModel):
    """Observed public CLI result and receipt evidence."""

    baseline_status: str
    baseline_check_exit_code: int
    after_check_exit_code: int
    verification_status: VerificationStatus
    freshness: FreshnessStatus
    diagnostic_codes: tuple[str, ...]
    blocking_rules: tuple[str, ...]
    warning_rules: tuple[str, ...]
    detection: DetectionCategory
    receipt_verdict: VerificationStatus
    run_id: str
    receipt_sha256: str
    files_changed: int
    lines_added: int
    lines_deleted: int
    findings: tuple[FindingRecord, ...]


class TimingRecord(BenchmarkModel):
    """Wall-clock observations and estimated Receipt orchestration overhead."""

    baseline_check_seconds: float = Field(ge=0)
    start_seconds: float = Field(ge=0)
    after_check_seconds: float = Field(ge=0)
    verify_seconds: float = Field(ge=0)
    show_seconds: float = Field(ge=0)
    estimated_receipt_overhead_seconds: float = Field(ge=0)
    total_seconds: float = Field(ge=0)


class ScenarioResult(BenchmarkModel):
    """Raw result for one isolated temporary repository."""

    id: str
    title: str
    description: str
    fixture_license: str
    expected: ExpectedOutcome
    ground_truth: GroundTruth
    actual: ActualOutcome
    timings: TimingRecord
    expected_match: bool
    blind_spots: tuple[str, ...]


class RawBenchmarkResults(BenchmarkModel):
    """Raw observations from which every published metric is regenerated."""

    schema_version: Literal["receipt-benchmark-results-v1"]
    runner_version: Literal["1"]
    receipt_version: str
    generated_at: str
    platform: PlatformRecord
    manifest_sha256: str
    selected_scenarios: tuple[str, ...]
    total_seconds: float = Field(ge=0)
    scenarios: tuple[ScenarioResult, ...]
    known_blind_spots: tuple[str, ...]


__all__ = [
    "ActualOutcome",
    "BenchmarkManifest",
    "DetectionCategory",
    "ExpectedOutcome",
    "FileOperation",
    "FindingEvidenceRecord",
    "FindingRecord",
    "FreshnessStatus",
    "GroundTruth",
    "PlatformRecord",
    "RawBenchmarkResults",
    "Scenario",
    "ScenarioResult",
    "TimingRecord",
    "VerificationStatus",
]
