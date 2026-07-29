"""Golden canonical hashing tests for immutable receipt-v1 envelopes."""

import json
from datetime import UTC, datetime
from pathlib import Path

from receipt.hashing import calculate_receipt_sha256
from receipt.models import (
    BaselineEvidence,
    ChangeManifest,
    ChangeStatistics,
    CommandExecution,
    CommandExpectation,
    CommandOutcome,
    CommandSpec,
    FileEvidence,
    GitState,
    OutputEvidence,
    PolicyConfiguration,
    PolicyEvaluation,
    PolicyOutcome,
    PolicyRule,
    PolicyRuleResult,
    ReceiptV1,
    ResourceLimits,
    ShellMode,
    Verdict,
    VerificationEvidence,
    WorkingTreeFingerprint,
)

PROJECT_ROOT = Path(__file__).parents[2]
GOLDEN_PATH = PROJECT_ROOT / "tests" / "fixtures" / "receipt-v1-hash.json"
RUN_ID = "20260729-120100-cafebabe"
SESSION_ID = "20260729-120000-deadbeef"


def _output(name: str, sha256: str, byte_count: int) -> OutputEvidence:
    return OutputEvidence(
        path=f".receipt/evidence/{RUN_ID}/{name}",
        sha256=sha256,
        bytes=byte_count,
        terminal_output_truncated=False,
    )


def sample_receipt() -> ReceiptV1:
    timestamp = datetime(2026, 7, 29, 12, 0, tzinfo=UTC)
    command = CommandSpec(
        name="regression",
        argv=("python", "-c", "raise SystemExit(0)"),
        shell_mode=ShellMode.DIRECT,
        shell_command=None,
        shell_executable=None,
        display='python -c "raise SystemExit(0)"',
        working_directory=".",
        timeout_seconds=120,
    )
    before = CommandExpectation.parse("fail")
    after = CommandExpectation.parse("pass")
    baseline_execution = CommandExecution(
        command=command,
        expectation=before,
        outcome=CommandOutcome.COMPLETED,
        started_at=timestamp,
        ended_at=timestamp,
        exit_code=7,
        expectation_met=True,
        timed_out=False,
        cancelled=False,
        launch_error=None,
        stdout=_output("baseline.stdout.txt", "1" * 64, 3),
        stderr=_output("baseline.stderr.txt", "2" * 64, 5),
    )
    verification_execution = CommandExecution(
        command=command,
        expectation=after,
        outcome=CommandOutcome.COMPLETED,
        started_at=timestamp,
        ended_at=timestamp,
        exit_code=0,
        expectation_met=True,
        timed_out=False,
        cancelled=False,
        launch_error=None,
        stdout=_output("verification.stdout.txt", "3" * 64, 7),
        stderr=_output("verification.stderr.txt", "4" * 64, 0),
    )
    fingerprint = WorkingTreeFingerprint(
        schema_version="working-tree-v1",
        algorithm="sha256",
        sha256="5" * 64,
        canonical_json='{"sample":true}',
    )
    verification_fingerprint = WorkingTreeFingerprint(
        schema_version="working-tree-v1",
        algorithm="sha256",
        sha256="a" * 64,
        canonical_json='{"sample":"changed"}',
    )
    state = GitState(
        base_commit="a" * 40,
        branch="main",
        detached_head=False,
        fingerprint_sha256=fingerprint.sha256,
        staged_diff_sha256="6" * 64,
        unstaged_diff_sha256="7" * 64,
        untracked_files=(),
    )
    statistics = ChangeStatistics(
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
    )
    policies = PolicyConfiguration(
        allowed_paths=(),
        forbidden_paths=(),
        max_files=None,
        tests_may_change=False,
        ci_may_change=False,
    )
    receipt = ReceiptV1(
        schema_version="receipt-v1",
        tool_version="0.1.0",
        run_id=RUN_ID,
        session_id=SESSION_ID,
        claim="Fix deterministic receipt hashing",
        repository_root=".",
        started_at=timestamp,
        completed_at=timestamp,
        allow_no_change=False,
        repository_change_detected=True,
        baseline=BaselineEvidence(
            state=state,
            fingerprint=fingerprint,
            execution=baseline_execution,
        ),
        change=ChangeManifest(
            base_commit=state.base_commit,
            canonical_diff_sha256="8" * 64,
            diff=FileEvidence(
                path=f".receipt/evidence/{RUN_ID}/diff.patch",
                sha256="8" * 64,
                bytes=0,
            ),
            changed_files=FileEvidence(
                path=f".receipt/evidence/{RUN_ID}/changed-files.json",
                sha256="9" * 64,
                bytes=29,
            ),
            files=(),
            statistics=statistics,
        ),
        verification=VerificationEvidence(
            state=state.model_copy(
                update={
                    "fingerprint_sha256": verification_fingerprint.sha256,
                }
            ),
            fingerprint=verification_fingerprint,
            execution=verification_execution,
        ),
        policies=PolicyEvaluation(
            configuration=policies,
            passed=True,
            results=tuple(
                PolicyRuleResult(
                    rule=rule,
                    blocking=blocking,
                    outcome=outcome,
                    finding_count=0,
                    explanation="Golden deterministic policy result.",
                    limitations=("Golden fixture contains no changed files.",),
                )
                for rule, blocking, outcome in (
                    (PolicyRule.ALLOWED_PATHS, True, PolicyOutcome.NOT_APPLICABLE),
                    (
                        PolicyRule.FORBIDDEN_PATHS,
                        True,
                        PolicyOutcome.NOT_APPLICABLE,
                    ),
                    (
                        PolicyRule.MAXIMUM_FILES,
                        True,
                        PolicyOutcome.NOT_APPLICABLE,
                    ),
                    (PolicyRule.PROTECTED_TESTS, True, PolicyOutcome.PASS),
                    (PolicyRule.PROTECTED_CI, True, PolicyOutcome.PASS),
                    (PolicyRule.ADDED_DEPENDENCIES, True, PolicyOutcome.PASS),
                    (PolicyRule.DELETED_FILES, True, PolicyOutcome.PASS),
                    (
                        PolicyRule.NEW_SKIP_OR_XFAIL,
                        True,
                        PolicyOutcome.NOT_APPLICABLE,
                    ),
                    (
                        PolicyRule.REMOVED_ASSERTION_LIKE_CALLS,
                        True,
                        PolicyOutcome.NOT_APPLICABLE,
                    ),
                    (
                        PolicyRule.INCREASED_TIMEOUT_LIKE_VALUES,
                        False,
                        PolicyOutcome.NOT_APPLICABLE,
                    ),
                    (
                        PolicyRule.INCREASED_RETRY_LIKE_VALUES,
                        False,
                        PolicyOutcome.NOT_APPLICABLE,
                    ),
                )
            ),
            findings=(),
            unknown_required_evidence=(),
        ),
        limits=ResourceLimits(),
        verdict=Verdict.PASS,
        receipt_sha256="0" * 64,
    )
    return receipt.model_copy(
        update={"receipt_sha256": calculate_receipt_sha256(receipt)}
    )


def test_receipt_hash_matches_golden_and_excludes_its_own_field() -> None:
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    receipt = sample_receipt()

    assert receipt.receipt_sha256 == golden["sha256"]
    assert calculate_receipt_sha256(receipt) == golden["sha256"]
    assert (
        calculate_receipt_sha256(
            receipt.model_copy(update={"receipt_sha256": "f" * 64})
        )
        == golden["sha256"]
    )


def test_receipt_hash_changes_with_bound_claim_and_round_trips() -> None:
    receipt = sample_receipt()

    changed = receipt.model_copy(update={"claim": receipt.claim + "!"})

    assert calculate_receipt_sha256(changed) != receipt.receipt_sha256
    assert ReceiptV1.model_validate_json(receipt.model_dump_json()) == receipt
