"""Tests for synchronised active-session and final-receipt schemas."""

import json
from pathlib import Path

from receipt.models import (
    ACTIVE_SCHEMA_VERSION,
    SCHEMA_VERSION,
    ActiveSession,
    ReceiptV1,
    active_v1_json_schema,
    receipt_v1_json_schema,
)

PROJECT_ROOT = Path(__file__).parents[2]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "receipt-v1.schema.json"
ACTIVE_SCHEMA_PATH = PROJECT_ROOT / "schemas" / "active-v1.schema.json"


def test_schema_version_is_explicit() -> None:
    schema = ReceiptV1.model_json_schema()

    version_schema = schema["properties"]["schema_version"]
    assert version_schema["const"] == SCHEMA_VERSION
    assert schema["additionalProperties"] is False
    assert schema["properties"]["verdict"]["enum"] == ["PASS", "FAIL", "ERROR"]
    assert "allow_no_change" in schema["properties"]
    assert "repository_change_detected" in schema["properties"]


def test_checked_in_schema_matches_pydantic_model() -> None:
    checked_in_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert checked_in_schema == receipt_v1_json_schema()


def test_active_schema_version_is_explicit() -> None:
    schema = ActiveSession.model_json_schema()

    version_schema = schema["properties"]["schema_version"]
    assert version_schema["const"] == ACTIVE_SCHEMA_VERSION
    assert schema["additionalProperties"] is False
    request = schema["$defs"]["StartRequest"]
    assert request["properties"]["allow_no_change"]["default"] is False


def test_checked_in_active_schema_matches_pydantic_model() -> None:
    checked_in_schema = json.loads(ACTIVE_SCHEMA_PATH.read_text(encoding="utf-8"))

    assert checked_in_schema == active_v1_json_schema()
