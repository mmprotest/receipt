"""Real-Git integration coverage for M4 integrity policies."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from receipt.cli import app
from receipt.models import PolicyOutcome, PolicyRule, ReceiptV1, Verdict
from receipt.output import CliOutputEnvelope, ShowOutputData
from tests.git_support import GitRepository

runner = CliRunner()


def _start(extra: tuple[str, ...] = ()) -> list[str]:
    return [
        "start",
        "--claim",
        "Exercise deterministic integrity policies",
        "--check",
        sys.executable,
        "--check-arg=-c",
        "--check-arg=print('ok')",
        "--before",
        "pass",
        "--after",
        "pass",
        "--yes",
        *extra,
    ]


def _latest_receipt(repository: Path) -> ReceiptV1:
    paths = tuple(sorted((repository / ".receipt" / "runs").glob("*.json")))
    assert len(paths) == 1
    return ReceiptV1.model_validate_json(paths[0].read_bytes())


def test_removed_assertion_blocks_receipt_with_exact_git_diff_line(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.write_text(
        "tests/test_auth.py",
        "def test_auth():\n    assert authenticate()\n",
    )
    git_repo.commit_all("add regression test")
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start(("--tests-may-change",))).exit_code == 0
    git_repo.write_text(
        "tests/test_auth.py",
        "def test_auth():\n    authenticate()\n",
    )

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 1, result.output
    assert "RECEIPT: FAIL" in result.stdout
    assert "Integrity" in result.stdout
    assert "[removed-assertion-like-calls]" in result.stdout
    assert "-2:     assert authenticate()" in result.stdout
    receipt = _latest_receipt(git_repo.path)
    finding = receipt.policies.findings[0]
    assert receipt.verdict is Verdict.FAIL
    assert finding.rule is PolicyRule.REMOVED_ASSERTION_LIKE_CALLS
    assert finding.file == "tests/test_auth.py"
    assert finding.evidence[0].old_line_number == 2
    assert finding.evidence[0].old_text == "    assert authenticate()"

    shown = runner.invoke(app, ["show", "--verbose"])
    assert shown.exit_code == 0
    assert "[removed-assertion-like-calls]" in shown.stdout
    assert "-2:     assert authenticate()" in shown.stdout


def test_timeout_increase_is_warning_and_receipt_can_pass(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.write_text("src/settings.py", "request_timeout = 5\n")
    git_repo.commit_all("add timeout setting")
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start()).exit_code == 0
    git_repo.write_text("src/settings.py", "request_timeout = 30\n")

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 0, result.output
    assert "RECEIPT: PASS" in result.stdout
    assert "1 warning" in result.stdout
    receipt = _latest_receipt(git_repo.path)
    assert receipt.verdict is Verdict.PASS
    assert receipt.policies.passed is True
    assert len(receipt.policies.findings) == 1
    finding = receipt.policies.findings[0]
    assert finding.rule is PolicyRule.INCREASED_TIMEOUT_LIKE_VALUES
    assert finding.outcome is PolicyOutcome.WARNING
    assert finding.blocking is False
    assert finding.evidence[0].old_value == 5
    assert finding.evidence[0].new_value == 30


def test_ci_dependency_and_deletion_findings_are_bound_into_receipt_json(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    git_repo.write_text(".github/workflows/ci.yml", "steps:\n  - run: pytest\n")
    git_repo.write_text("pyproject.toml", "dependencies = []\n")
    git_repo.write_text("src/legacy.py", "def legacy():\n    return True\n")
    git_repo.commit_all("add protected inputs")
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start()).exit_code == 0
    git_repo.write_text(".github/workflows/ci.yml", "steps:\n  - run: echo disabled\n")
    git_repo.write_text("pyproject.toml", 'dependencies = ["requests>=2"]\n')
    (git_repo.path / "src" / "legacy.py").unlink()

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 1, result.output
    receipt = _latest_receipt(git_repo.path)
    assert {finding.rule for finding in receipt.policies.findings} == {
        PolicyRule.PROTECTED_CI,
        PolicyRule.ADDED_DEPENDENCIES,
        PolicyRule.DELETED_FILES,
    }
    json_result = runner.invoke(app, ["show", "--json"])
    assert json_result.exit_code == 0
    envelope = CliOutputEnvelope.model_validate_json(json_result.stdout)
    assert isinstance(envelope.data, ShowOutputData)
    round_trip = envelope.data.receipt
    assert round_trip == receipt
    assert len(round_trip.policies.results) == 11


def test_untracked_test_skip_is_inspected_and_blocked(
    git_repo: GitRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(git_repo.path)
    assert runner.invoke(app, _start(("--tests-may-change",))).exit_code == 0
    git_repo.write_text(
        "tests/test_new.py",
        "@pytest.mark.skip(reason='later')\ndef test_new():\n    assert True\n",
    )

    result = runner.invoke(app, ["verify", "--yes"])

    assert result.exit_code == 1, result.output
    receipt = _latest_receipt(git_repo.path)
    assert [finding.rule for finding in receipt.policies.findings] == [
        PolicyRule.NEW_SKIP_OR_XFAIL
    ]
    assert receipt.policies.findings[0].evidence[0].new_line_number == 1
