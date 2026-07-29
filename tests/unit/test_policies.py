"""Deterministic scope and anti-greenwashing policy tests."""

from __future__ import annotations

import difflib
import hashlib
import json
from pathlib import Path
from typing import TypedDict, cast

from receipt.models import (
    ChangedFile,
    ChangeStatus,
    PolicyClassification,
    PolicyConfiguration,
    PolicyEvaluation,
    PolicyOutcome,
    PolicyRule,
    UntrackedFileKind,
    UntrackedFileRecord,
)
from receipt.policies import evaluate_policies

PROJECT_ROOT = Path(__file__).parents[2]
CASES_PATH = PROJECT_ROOT / "tests" / "fixtures" / "policies" / "adversarial-cases.json"
GOLDEN_FINDINGS_PATH = PROJECT_ROOT / "tests" / "fixtures" / "policy-findings-v1.json"


class FixtureFile(TypedDict):
    path: str
    before: str | None
    after: str | None


class ExpectedFinding(TypedDict):
    rule: str
    outcome: str


class FixtureCase(TypedDict):
    name: str
    configuration: dict[str, object]
    files: list[FixtureFile]
    expected_findings: list[ExpectedFinding]


def _changed_file(
    path: str,
    *,
    status: ChangeStatus = ChangeStatus.MODIFIED,
    previous_path: str | None = None,
    additions: int = 1,
    deletions: int = 1,
    content_sha256: str | None = None,
) -> ChangedFile:
    return ChangedFile(
        path=path,
        status=status,
        previous_path=previous_path,
        old_mode=None if status is ChangeStatus.ADDED else "100644",
        new_mode=None if status is ChangeStatus.DELETED else "100644",
        additions=additions,
        deletions=deletions,
        content_sha256=content_sha256,
    )


def _patch_for_file(path: str, before: str | None, after: str | None) -> bytes:
    old = [] if before is None else before.splitlines(keepends=True)
    new = [] if after is None else after.splitlines(keepends=True)
    body = "".join(
        difflib.unified_diff(
            old,
            new,
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            lineterm="\n",
        )
    )
    return f"diff --git a/{path} b/{path}\n{body}".encode()


def _case_evidence(
    files: list[FixtureFile],
) -> tuple[tuple[ChangedFile, ...], bytes]:
    changed: list[ChangedFile] = []
    patches: list[bytes] = []
    for fixture in sorted(files, key=lambda item: item["path"].encode()):
        before = fixture["before"]
        after = fixture["after"]
        status = (
            ChangeStatus.ADDED
            if before is None
            else ChangeStatus.DELETED
            if after is None
            else ChangeStatus.MODIFIED
        )
        additions = 0 if after is None else len(after.splitlines())
        deletions = 0 if before is None else len(before.splitlines())
        changed.append(
            _changed_file(
                fixture["path"],
                status=status,
                additions=additions,
                deletions=deletions,
            )
        )
        patches.append(_patch_for_file(fixture["path"], before, after))
    return tuple(changed), b"".join(patches)


def _load_cases() -> list[FixtureCase]:
    payload = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "policy-adversarial-cases-v1"
    return cast(list[FixtureCase], payload["cases"])


def _findings(evaluation: PolicyEvaluation) -> list[tuple[str, str]]:
    return [
        (finding.rule.value, finding.outcome.value) for finding in evaluation.findings
    ]


def test_adversarial_policy_cases_are_deterministic_and_evidence_backed() -> None:
    for case in _load_cases():
        changed, patch = _case_evidence(case["files"])
        configuration = PolicyConfiguration.model_validate(case["configuration"])

        first = evaluate_policies(
            configuration,
            changed,
            canonical_patch=patch,
        )
        second = evaluate_policies(
            configuration,
            changed,
            canonical_patch=patch,
        )

        expected = [
            (finding["rule"], finding["outcome"])
            for finding in case["expected_findings"]
        ]
        assert first == second, case["name"]
        assert _findings(first) == expected, case["name"]
        assert first.passed is not any(
            finding.outcome is PolicyOutcome.FAIL for finding in first.findings
        ), case["name"]
        for finding in first.findings:
            assert finding.evidence, case["name"]
            assert finding.explanation, case["name"]
            assert finding.limitations, case["name"]


def test_allowed_forbidden_maximum_and_rename_paths_are_concrete() -> None:
    changed = (
        _changed_file("src/private/secret.py"),
        _changed_file("docs/readme.md"),
        _changed_file(
            "src/new.py",
            status=ChangeStatus.RENAMED,
            previous_path="tests/old.py",
        ),
    )
    configuration = PolicyConfiguration(
        allowed_paths=("src/**",),
        forbidden_paths=("src/private/**",),
        max_files=2,
        tests_may_change=True,
    )

    evaluation = evaluate_policies(configuration, changed)

    by_rule: dict[PolicyRule, list[str | None]] = {}
    for finding in evaluation.findings:
        by_rule.setdefault(finding.rule, []).append(finding.file)
    assert by_rule[PolicyRule.ALLOWED_PATHS] == [
        "docs/readme.md",
        "tests/old.py",
    ]
    assert by_rule[PolicyRule.FORBIDDEN_PATHS] == ["src/private/secret.py"]
    assert by_rule[PolicyRule.MAXIMUM_FILES] == [None]


def test_timeout_and_retry_findings_warn_by_default_and_can_block() -> None:
    files = [
        {
            "path": "src/settings.py",
            "before": "timeout_seconds = 5\nmax_retries = 1\n",
            "after": "timeout_seconds = 20\nmax_retries = 3\n",
        }
    ]
    changed, patch = _case_evidence(cast(list[FixtureFile], files))

    warning = evaluate_policies(
        PolicyConfiguration(),
        changed,
        canonical_patch=patch,
    )
    blocking = evaluate_policies(
        PolicyConfiguration(
            block_increased_timeouts=True,
            block_increased_retries=True,
        ),
        changed,
        canonical_patch=patch,
    )

    assert warning.passed is True
    assert [finding.outcome for finding in warning.findings] == [
        PolicyOutcome.WARNING,
        PolicyOutcome.WARNING,
    ]
    assert blocking.passed is False
    assert [finding.outcome for finding in blocking.findings] == [
        PolicyOutcome.FAIL,
        PolicyOutcome.FAIL,
    ]
    timeout = warning.findings[0].evidence[0]
    assert (timeout.old_line_number, timeout.new_line_number) == (1, 1)
    assert (timeout.old_value, timeout.new_value) == (5, 20)
    assert timeout.old_text == "timeout_seconds = 5"
    assert timeout.new_text == "timeout_seconds = 20"


def test_custom_classifiers_replace_defaults() -> None:
    changed, patch = _case_evidence(
        [
            {
                "path": "quality/auth.check",
                "before": "assert valid\n",
                "after": "valid\n",
            }
        ]
    )
    configuration = PolicyConfiguration(
        tests_may_change=True,
        classification=PolicyClassification(
            test_files=("quality/**",),
            ci_files=(),
            dependency_manifests=(),
            dependency_lockfiles=(),
        ),
    )

    evaluation = evaluate_policies(
        configuration,
        changed,
        canonical_patch=patch,
    )

    assert [finding.rule for finding in evaluation.findings] == [
        PolicyRule.REMOVED_ASSERTION_LIKE_CALLS
    ]


def test_untracked_text_is_inspected_without_following_another_path() -> None:
    content = b"@pytest.mark.skip(reason='later')\ndef test_new():\n    assert True\n"
    digest = hashlib.sha256(content).hexdigest()
    record = UntrackedFileRecord(
        path="tests/test_new.py",
        kind=UntrackedFileKind.REGULAR,
        content_sha256=digest,
        size_bytes=len(content),
        mode="100644",
        line_count=3,
        content=content,
    )
    changed = (
        _changed_file(
            record.path,
            status=ChangeStatus.ADDED,
            additions=3,
            deletions=0,
            content_sha256=digest,
        ),
    )

    evaluation = evaluate_policies(
        PolicyConfiguration(tests_may_change=True),
        changed,
        untracked_files=(record,),
    )

    finding = evaluation.findings[0]
    assert finding.rule is PolicyRule.NEW_SKIP_OR_XFAIL
    assert finding.file == "tests/test_new.py"
    assert finding.evidence[0].new_line_number == 1


def test_quoted_space_and_unicode_git_paths_are_parsed() -> None:
    path = "tests/test ü.py"
    patch = (
        b'diff --git "a/tests/test \\303\\274.py" '
        b'"b/tests/test \\303\\274.py"\n'
        b'--- "a/tests/test \\303\\274.py"\n'
        b'+++ "b/tests/test \\303\\274.py"\n'
        b"@@ -1 +1 @@\n"
        b"-assert valid\n"
        b"+valid\n"
    )

    evaluation = evaluate_policies(
        PolicyConfiguration(tests_may_change=True),
        (_changed_file(path),),
        canonical_patch=patch,
    )

    assert evaluation.unknown_required_evidence == ()
    assert evaluation.findings[0].file == path
    assert evaluation.findings[0].evidence[0].old_text == "assert valid"


def test_malformed_required_diff_evidence_fails_closed() -> None:
    evaluation = evaluate_policies(
        PolicyConfiguration(),
        (_changed_file("src/auth.py"),),
        canonical_patch=(
            b"diff --git a/src/auth.py b/src/auth.py\n@@ -1 +1 @@\n-before\n"
        ),
    )

    assert evaluation.passed is False
    assert evaluation.unknown_required_evidence == (
        "Canonical diff ended before its final hunk was complete.",
    )


def test_rule_results_have_stable_order_and_internal_statuses() -> None:
    evaluation = evaluate_policies(PolicyConfiguration(), ())

    assert [result.rule for result in evaluation.results] == [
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
    ]
    assert {result.outcome for result in evaluation.results} == {
        PolicyOutcome.PASS,
        PolicyOutcome.NOT_APPLICABLE,
    }


def test_finding_messages_and_json_match_golden_fixture() -> None:
    changed, patch = _case_evidence(
        [
            {
                "path": "src/settings.py",
                "before": "request_timeout = 5\n",
                "after": "request_timeout = 30\n",
            },
            {
                "path": "tests/test_auth.py",
                "before": "def test_auth():\n    assert authenticate()\n",
                "after": (
                    '@pytest.mark.xfail(reason="known")\n'
                    "def test_auth():\n"
                    "    assert authenticate()\n"
                ),
            },
        ]
    )
    evaluation = evaluate_policies(
        PolicyConfiguration(tests_may_change=True),
        changed,
        canonical_patch=patch,
    )
    golden = json.loads(GOLDEN_FINDINGS_PATH.read_text(encoding="utf-8"))

    assert golden["schema_version"] == "policy-findings-golden-v1"
    assert [
        finding.model_dump(mode="json") for finding in evaluation.findings
    ] == golden["findings"]
