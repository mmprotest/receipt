"""Golden tests for stable CLI envelopes and diagnostic IDs."""

import hashlib
import json
from pathlib import Path

import pytest

from receipt.errors import (
    BaselineStateChangedError,
    ReceiptReadError,
    StorageLockError,
    UnsupportedUntrackedFileError,
)
from receipt.models import Verdict
from receipt.output import (
    CLI_OUTPUT_SCHEMA_VERSION,
    CleanOutputData,
    CliOutputEnvelope,
    DiagnosticCode,
    Freshness,
    ShowOutputData,
    StartOutputData,
    VerifyOutputData,
    cli_output_v1_json_schema,
    diagnostic,
    diagnostic_from_exception,
    output_envelope,
    output_json,
)
from tests.unit.test_receipt_hashing import sample_receipt

PROJECT_ROOT = Path(__file__).parents[2]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "cli-output-v1.schema.json"
GOLDEN_PATH = PROJECT_ROOT / "tests" / "fixtures" / "cli-output-v1-golden.json"


def sample_output_envelopes() -> dict[str, CliOutputEnvelope]:
    receipt = sample_receipt()
    start = output_envelope(
        "start",
        "CAPTURED",
        0,
        data=StartOutputData(
            run_id="20260729-120000-deadbeef",
            claim="Fix deterministic receipt hashing",
            baseline_result="EXIT 7",
            baseline_fingerprint_sha256="5" * 64,
            allow_no_change=False,
            evidence_directory=".receipt/evidence/20260729-120000-deadbeef/",
            next_action="Run `receipt verify` after making the repository change.",
        ),
        notices=(".receipt/ is not ignored.",),
    )
    verify = output_envelope(
        "verify",
        "PASS",
        0,
        data=VerifyOutputData(
            run_id=receipt.run_id,
            verdict=Verdict.PASS,
            verification_result="EXIT 0",
            receipt_path=f".receipt/runs/{receipt.run_id}.json",
            receipt_sha256=receipt.receipt_sha256,
            allow_no_change=False,
            repository_change_detected=True,
            files_changed=0,
            lines_added=0,
            lines_deleted=0,
            policy_failures=0,
            policy_warnings=0,
            next_action="Run `receipt show` to re-check freshness.",
        ),
    )
    show = output_envelope(
        "show",
        "CURRENT",
        0,
        data=ShowOutputData(
            run_id=receipt.run_id,
            freshness=Freshness.CURRENT,
            state_check_performed=True,
            stored_verdict=receipt.verdict,
            receipt_sha256=receipt.receipt_sha256,
            receipt=receipt,
        ),
    )
    clean = output_envelope(
        "clean",
        "CLEANED",
        0,
        data=CleanOutputData(
            scope="run",
            selected_run_id=receipt.run_id,
            files_deleted=7,
            directories_deleted=1,
            bytes_deleted=4_096,
            nothing_to_delete=False,
        ),
    )
    error_value = diagnostic(
        DiagnosticCode.NOT_A_REPOSITORY,
        "Not inside a Git working tree.",
        "Run Receipt from inside a Git working tree.",
    )
    error = output_envelope(
        "show",
        "ERROR",
        2,
        diagnostics=(error_value,),
    )
    return {
        "clean": clean,
        "error": error,
        "show": show,
        "start": start,
        "verify": verify,
    }


def test_cli_output_schema_is_checked_in_and_strict() -> None:
    checked_in = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    generated = cli_output_v1_json_schema()

    assert checked_in == generated
    properties = generated["properties"]
    assert isinstance(properties, dict)
    version = properties["schema_version"]
    assert isinstance(version, dict)
    assert version["const"] == CLI_OUTPUT_SCHEMA_VERSION
    assert generated["additionalProperties"] is False


def test_cli_output_json_and_diagnostic_ids_match_golden() -> None:
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    envelopes = sample_output_envelopes()

    assert golden["schema_version"] == "receipt-cli-output-golden-v1"
    assert golden["diagnostic_ids"] == [code.value for code in DiagnosticCode]
    assert golden["sha256"] == {
        name: hashlib.sha256(output_json(envelope).encode("utf-8")).hexdigest()
        for name, envelope in envelopes.items()
    }


def test_every_golden_output_round_trips_as_one_envelope() -> None:
    for envelope in sample_output_envelopes().values():
        rendered = output_json(envelope)

        assert rendered.endswith("\n")
        assert rendered.count("\n{") == 0
        assert CliOutputEnvelope.model_validate_json(rendered) == envelope


@pytest.mark.parametrize(
    ("error", "expected_code"),
    (
        (
            BaselineStateChangedError("state changed"),
            DiagnosticCode.DIRTY_POLICY_CONFLICT,
        ),
        (StorageLockError("locked"), DiagnosticCode.LOCK_CONFLICT),
        (ReceiptReadError("corrupt"), DiagnosticCode.CORRUPT_STATE),
        (
            UnsupportedUntrackedFileError("socket", "special"),
            DiagnosticCode.UNSUPPORTED_STATE,
        ),
        (RuntimeError("private detail"), DiagnosticCode.INTERNAL_ERROR),
    ),
)
def test_exception_taxonomy_is_actionable_and_does_not_leak_internal_errors(
    error: Exception,
    expected_code: DiagnosticCode,
) -> None:
    result = diagnostic_from_exception(error)

    assert result.code is expected_code
    assert result.action
    if expected_code is DiagnosticCode.INTERNAL_ERROR:
        assert "private detail" not in result.message
