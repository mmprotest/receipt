"""Deterministic, evidence-backed v0.1 policy checks."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Literal

from receipt.models import (
    ChangedFile,
    ChangeStatus,
    PolicyConfiguration,
    PolicyEvaluation,
    PolicyEvidence,
    PolicyEvidenceKind,
    PolicyFinding,
    PolicyOutcome,
    PolicyRule,
    PolicyRuleResult,
    UntrackedFileKind,
    UntrackedFileRecord,
)

_UNTRACKED_MANIFEST_MARKER = b"# receipt untracked content manifest v1\n"
_HUNK_HEADER = re.compile(
    rb"^@@ -(?P<old>[0-9]+)(?:,(?P<old_count>[0-9]+))? "
    rb"\+(?P<new>[0-9]+)(?:,(?P<new_count>[0-9]+))? @@"
)
_SKIP_OR_XFAIL = re.compile(
    r"""
    (?:
        ^\s*@?pytest\.mark\.(?:skip|skipif|xfail)\b
      | ^\s*pytest\.(?:skip|xfail)\s*\(
      | \bmarks\s*=\s*(?:\[[^\]]*)?pytest\.mark\.(?:skip|skipif|xfail)\b
      | ^\s*@(?:unittest\.)?(?:skip|skipIf|skipUnless)\b
      | ^\s*(?:it|test|describe)\.skip\s*\(
      | ^\s*(?:xit|xdescribe)\s*\(
      | ^\s*\#\s*\[\s*ignore\s*\]
      | ^\s*@(?:Ignore|Disabled)\b
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)
_ASSERTION_LIKE = re.compile(
    r"""
    ^\s*(?:
        assert\b
      | (?:self|cls)\.assert[A-Z_a-z0-9]*\s*\(
      | assert[A-Z][A-Za-z0-9_]*\s*\(
      | (?:debug_)?assert(?:_eq|_ne)?!\s*\(
      | expect\s*\(
      | (?:assert|require)\.[A-Za-z_][A-Za-z0-9_]*\s*\(
    )
    """,
    re.VERBOSE,
)
_NUMERIC_ASSIGNMENT = re.compile(
    r"""
    ^\s*
    (?:(?:export\s+)?(?:const|let|var)\s+)?
    ["']?(?P<name>[A-Za-z_][A-Za-z0-9_.-]*)["']?
    \s*(?::\s*[A-Za-z_][A-Za-z0-9_\[\]. |]*)?
    \s*(?:=|:)\s*
    (?P<value>[0-9]+(?:\.[0-9]+)?)
    (?:\s|[,;#]|//|$)
    """,
    re.IGNORECASE | re.VERBOSE,
)
_LIMIT_PATH_CLASSIFICATION = (
    "Classification uses configured, case-sensitive glob patterns and can miss "
    "unusual repository conventions."
)
_LIMIT_TEXT_HEURISTICS = (
    "This is a line-oriented heuristic; generated, binary, computed, or unusually "
    "formatted code may not be recognised."
)
_LIMIT_ASSERTION_HEURISTIC = (
    "Assertion-like syntax is language-agnostic and conservative; equivalent "
    "validation written in another form may not be recognised."
)
_LIMIT_VALUE_HEURISTIC = (
    "Only numeric literal assignments on comparable removed and added lines are "
    "compared; units and runtime meaning are not inferred."
)
_STRUCTURAL_EVIDENCE_LIMIT = 20


@dataclass(frozen=True)
class _DiffLine:
    path: str
    kind: Literal["added", "removed"]
    old_line_number: int | None
    new_line_number: int | None
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="backslashreplace")

    @property
    def comparable_text(self) -> str:
        return self.text.rstrip("\r")


@dataclass(frozen=True)
class _DiffEvidence:
    lines_by_path: dict[str, tuple[_DiffLine, ...]]
    tracked_paths: frozenset[str]
    errors: tuple[str, ...]


def _normalise_pattern(pattern: str) -> str:
    return pattern.replace("\\", "/")


def _affected_paths(changed: ChangedFile) -> tuple[str, ...]:
    paths = [changed.path]
    if changed.previous_path is not None:
        paths.insert(0, changed.previous_path)
    return tuple(dict.fromkeys(paths))


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatchcase(path, _normalise_pattern(pattern)) for pattern in patterns)


def _is_classified(changed: ChangedFile, patterns: tuple[str, ...]) -> bool:
    return any(_matches(path, patterns) for path in _affected_paths(changed))


def _path_sort(value: str) -> bytes:
    return value.encode("utf-8")


def _parse_git_quoted_token(value: bytes, offset: int) -> tuple[bytes, int]:
    output = bytearray()
    position = offset + 1
    simple_escapes = {
        ord("a"): 7,
        ord("b"): 8,
        ord("t"): 9,
        ord("n"): 10,
        ord("v"): 11,
        ord("f"): 12,
        ord("r"): 13,
        ord('"'): ord('"'),
        ord("\\"): ord("\\"),
    }
    while position < len(value):
        current = value[position]
        if current == ord('"'):
            return bytes(output), position + 1
        if current != ord("\\"):
            output.append(current)
            position += 1
            continue
        position += 1
        if position >= len(value):
            raise ValueError("unterminated Git path escape")
        escaped = value[position]
        if escaped in simple_escapes:
            output.append(simple_escapes[escaped])
            position += 1
            continue
        if ord("0") <= escaped <= ord("7"):
            digits = bytearray()
            for _ in range(3):
                if position >= len(value):
                    break
                digit = value[position]
                if not ord("0") <= digit <= ord("7"):
                    break
                digits.append(digit)
                position += 1
            output.append(int(bytes(digits), 8))
            continue
        raise ValueError("unsupported Git path escape")
    raise ValueError("unterminated quoted Git path")


def _parse_git_token(value: bytes, offset: int) -> tuple[bytes, int]:
    while offset < len(value) and value[offset] == ord(" "):
        offset += 1
    if offset >= len(value):
        raise ValueError("missing Git path")
    if value[offset] == ord('"'):
        return _parse_git_quoted_token(value, offset)
    end = value.find(b" ", offset)
    if end < 0:
        end = len(value)
    return value[offset:end], end


def _parse_diff_destination(header: bytes) -> str:
    prefix = b"diff --git "
    if not header.startswith(prefix):
        raise ValueError("invalid diff section header")
    _, position = _parse_git_token(header, len(prefix))
    destination, position = _parse_git_token(header, position)
    if header[position:].strip():
        raise ValueError("unexpected data in diff section header")
    if not destination.startswith(b"b/"):
        raise ValueError("diff destination does not use the canonical b/ prefix")
    return destination[2:].decode("utf-8", errors="strict")


def _tracked_patch(canonical_patch: bytes) -> bytes:
    marker_at = canonical_patch.find(_UNTRACKED_MANIFEST_MARKER)
    if marker_at < 0:
        return canonical_patch
    return canonical_patch[:marker_at]


def _parse_diff(canonical_patch: bytes) -> _DiffEvidence:
    lines_by_path: dict[str, list[_DiffLine]] = defaultdict(list)
    tracked_paths: set[str] = set()
    errors: list[str] = []
    current_path: str | None = None
    old_line = 0
    new_line = 0
    old_remaining = 0
    new_remaining = 0
    in_hunk = False

    patch_lines = _tracked_patch(canonical_patch).split(b"\n")
    for index, raw_line in enumerate(patch_lines):
        if raw_line.startswith(b"diff --git "):
            in_hunk = False
            try:
                current_path = _parse_diff_destination(raw_line)
            except (UnicodeDecodeError, ValueError) as error:
                errors.append(f"Canonical diff path could not be parsed: {error}.")
                current_path = None
            else:
                tracked_paths.add(current_path)
            continue
        match = _HUNK_HEADER.match(raw_line)
        if match is not None:
            if current_path is None:
                errors.append("Canonical diff hunk has no parseable file path.")
                in_hunk = False
                continue
            old_line = int(match.group("old"))
            new_line = int(match.group("new"))
            old_remaining = int(match.group("old_count") or b"1")
            new_remaining = int(match.group("new_count") or b"1")
            in_hunk = True
            continue
        if not in_hunk or current_path is None:
            continue
        if old_remaining == 0 and new_remaining == 0:
            in_hunk = False
            continue
        if raw_line.startswith(b"+"):
            if new_remaining <= 0:
                errors.append(
                    f"Canonical diff hunk is inconsistent for {current_path}."
                )
                in_hunk = False
                continue
            lines_by_path[current_path].append(
                _DiffLine(
                    path=current_path,
                    kind="added",
                    old_line_number=None,
                    new_line_number=new_line,
                    content=raw_line[1:],
                )
            )
            new_line += 1
            new_remaining -= 1
        elif raw_line.startswith(b"-"):
            if old_remaining <= 0:
                errors.append(
                    f"Canonical diff hunk is inconsistent for {current_path}."
                )
                in_hunk = False
                continue
            lines_by_path[current_path].append(
                _DiffLine(
                    path=current_path,
                    kind="removed",
                    old_line_number=old_line,
                    new_line_number=None,
                    content=raw_line[1:],
                )
            )
            old_line += 1
            old_remaining -= 1
        elif raw_line.startswith(b" "):
            if old_remaining <= 0 or new_remaining <= 0:
                errors.append(
                    f"Canonical diff hunk is inconsistent for {current_path}."
                )
                in_hunk = False
                continue
            old_line += 1
            new_line += 1
            old_remaining -= 1
            new_remaining -= 1
        elif raw_line == b"\\ No newline at end of file":
            continue
        elif raw_line == b"" and index == len(patch_lines) - 1:
            break
        else:
            errors.append(f"Canonical diff hunk is malformed for {current_path}.")
            in_hunk = False

    if in_hunk and (old_remaining or new_remaining):
        errors.append("Canonical diff ended before its final hunk was complete.")
    return _DiffEvidence(
        lines_by_path={
            path: tuple(lines)
            for path, lines in sorted(
                lines_by_path.items(),
                key=lambda item: _path_sort(item[0]),
            )
        },
        tracked_paths=frozenset(tracked_paths),
        errors=tuple(dict.fromkeys(errors)),
    )


def _with_untracked_lines(
    diff: _DiffEvidence,
    untracked_files: tuple[UntrackedFileRecord, ...],
) -> _DiffEvidence:
    lines_by_path = {path: list(lines) for path, lines in diff.lines_by_path.items()}
    errors = list(diff.errors)
    for record in untracked_files:
        if record.kind is not UntrackedFileKind.REGULAR or record.line_count is None:
            continue
        if record.path in lines_by_path:
            errors.append(
                f"Path {record.path!r} has both tracked and untracked line evidence."
            )
            continue
        source_lines = record.content.splitlines(keepends=True)
        if record.content and not source_lines:
            source_lines = [record.content]
        emitted: list[_DiffLine] = []
        for number, line in enumerate(source_lines, start=1):
            content = line[:-1] if line.endswith(b"\n") else line
            emitted.append(
                _DiffLine(
                    path=record.path,
                    kind="added",
                    old_line_number=None,
                    new_line_number=number,
                    content=content,
                )
            )
        lines_by_path[record.path] = emitted
    return _DiffEvidence(
        lines_by_path={
            path: tuple(lines)
            for path, lines in sorted(
                lines_by_path.items(),
                key=lambda item: _path_sort(item[0]),
            )
        },
        tracked_paths=diff.tracked_paths,
        errors=tuple(dict.fromkeys(errors)),
    )


def _line_evidence(line: _DiffLine) -> PolicyEvidence:
    if line.kind == "added":
        return PolicyEvidence(
            kind=PolicyEvidenceKind.ADDED_LINE,
            new_line_number=line.new_line_number,
            new_text=line.text,
            detail=f"Exact added line {line.new_line_number}.",
        )
    return PolicyEvidence(
        kind=PolicyEvidenceKind.REMOVED_LINE,
        old_line_number=line.old_line_number,
        old_text=line.text,
        detail=f"Exact removed line {line.old_line_number}.",
    )


def _changed_file_evidence(changed: ChangedFile) -> PolicyEvidence:
    previous = (
        f"; previous path {changed.previous_path!r}"
        if changed.previous_path is not None
        else ""
    )
    return PolicyEvidence(
        kind=PolicyEvidenceKind.CHANGED_FILE,
        detail=(
            f"Status {changed.status.value}; old mode {changed.old_mode or 'none'}; "
            f"new mode {changed.new_mode or 'none'}{previous}."
        ),
    )


def _structural_evidence(
    changed: ChangedFile,
    diff: _DiffEvidence,
) -> tuple[PolicyEvidence, ...]:
    lines = diff.lines_by_path.get(changed.path, ())
    selected = tuple(
        _line_evidence(line) for line in lines[:_STRUCTURAL_EVIDENCE_LIMIT]
    )
    base = _changed_file_evidence(changed)
    if len(lines) <= _STRUCTURAL_EVIDENCE_LIMIT:
        return (base, *selected)
    truncated = PolicyEvidence(
        kind=PolicyEvidenceKind.CHANGED_FILE,
        detail=(
            f"{len(lines) - _STRUCTURAL_EVIDENCE_LIMIT} additional exact changed "
            "lines remain in diff.patch."
        ),
    )
    return (base, *selected, truncated)


def _finding(
    *,
    rule: PolicyRule,
    blocking: bool,
    file: str | None,
    evidence: tuple[PolicyEvidence, ...],
    explanation: str,
    limitations: tuple[str, ...],
) -> PolicyFinding:
    return PolicyFinding(
        rule=rule,
        blocking=blocking,
        outcome=PolicyOutcome.FAIL if blocking else PolicyOutcome.WARNING,
        file=file,
        evidence=evidence,
        explanation=explanation,
        limitations=limitations,
    )


def _result(
    *,
    rule: PolicyRule,
    blocking: bool,
    applicable: bool,
    findings: tuple[PolicyFinding, ...],
    explanation: str,
    limitations: tuple[str, ...],
) -> PolicyRuleResult:
    if findings:
        outcome = PolicyOutcome.FAIL if blocking else PolicyOutcome.WARNING
    elif applicable:
        outcome = PolicyOutcome.PASS
    else:
        outcome = PolicyOutcome.NOT_APPLICABLE
    return PolicyRuleResult(
        rule=rule,
        blocking=blocking,
        outcome=outcome,
        finding_count=len(findings),
        explanation=explanation,
        limitations=limitations,
    )


def _non_comment_text(line: _DiffLine) -> str | None:
    text = line.comparable_text
    stripped = text.lstrip()
    if not stripped:
        return None
    if stripped.startswith(("//", "/*", "*", "<!--")):
        return None
    if stripped.startswith("#") and not re.match(
        r"^\#\s*\[\s*ignore\s*\]",
        stripped,
        re.IGNORECASE,
    ):
        return None
    return text


def _assertion_key(line: _DiffLine) -> str | None:
    text = _non_comment_text(line)
    if text is None or _ASSERTION_LIKE.search(text) is None:
        return None
    return " ".join(text.split())


def _numeric_assignment(
    line: _DiffLine,
    *,
    kind: Literal["timeout", "retry"],
) -> tuple[str, float] | None:
    text = _non_comment_text(line)
    if text is None:
        return None
    match = _NUMERIC_ASSIGNMENT.search(text)
    if match is None:
        return None
    name = match.group("name").lower().replace("-", "_").replace(".", "_")
    if kind == "timeout":
        recognised = "timeout" in name or name in {
            "deadline",
            "time_limit",
            "wait_limit",
        }
    else:
        excluded = ("delay", "backoff", "interval", "timeout")
        recognised = any(
            token in name for token in ("retries", "retry_count", "attempt")
        ) and not any(token in name for token in excluded)
    if not recognised:
        return None
    return name, float(match.group("value"))


def _line_rule_findings(
    *,
    rule: PolicyRule,
    blocking: bool,
    matching_lines: dict[str, list[_DiffLine]],
    explanation: str,
    limitations: tuple[str, ...],
) -> tuple[PolicyFinding, ...]:
    findings: list[PolicyFinding] = []
    for path in sorted(matching_lines, key=_path_sort):
        lines = matching_lines[path]
        findings.append(
            _finding(
                rule=rule,
                blocking=blocking,
                file=path,
                evidence=tuple(_line_evidence(line) for line in lines),
                explanation=explanation,
                limitations=limitations,
            )
        )
    return tuple(findings)


def _value_increase_findings(
    *,
    diff: _DiffEvidence,
    rule: PolicyRule,
    kind: Literal["timeout", "retry"],
    blocking: bool,
    explanation: str,
) -> tuple[PolicyFinding, ...]:
    findings: list[PolicyFinding] = []
    for path in sorted(diff.lines_by_path, key=_path_sort):
        removed: dict[str, list[tuple[_DiffLine, float]]] = defaultdict(list)
        added: dict[str, list[tuple[_DiffLine, float]]] = defaultdict(list)
        for line in diff.lines_by_path[path]:
            parsed = _numeric_assignment(line, kind=kind)
            if parsed is None:
                continue
            name, value = parsed
            target = added if line.kind == "added" else removed
            target[name].append((line, value))
        evidence: list[PolicyEvidence] = []
        for name in sorted(set(removed) & set(added)):
            old_values = removed[name]
            new_values = added[name]
            for (old_line, old_value), (new_line, new_value) in zip(
                old_values,
                new_values,
                strict=False,
            ):
                if new_value <= old_value:
                    continue
                evidence.append(
                    PolicyEvidence(
                        kind=PolicyEvidenceKind.VALUE_INCREASE,
                        old_line_number=old_line.old_line_number,
                        new_line_number=new_line.new_line_number,
                        old_text=old_line.text,
                        new_text=new_line.text,
                        old_value=old_value,
                        new_value=new_value,
                        detail=(
                            f"{kind}-like key {name!r} increased from "
                            f"{old_value:g} to {new_value:g}."
                        ),
                    )
                )
        if evidence:
            findings.append(
                _finding(
                    rule=rule,
                    blocking=blocking,
                    file=path,
                    evidence=tuple(evidence),
                    explanation=explanation,
                    limitations=(_LIMIT_VALUE_HEURISTIC,),
                )
            )
    return tuple(findings)


def evaluate_policies(
    configuration: PolicyConfiguration,
    files: tuple[ChangedFile, ...],
    *,
    canonical_patch: bytes = b"",
    untracked_files: tuple[UntrackedFileRecord, ...] = (),
) -> PolicyEvaluation:
    """Evaluate transparent rules over a canonical diff and changed-file manifest."""
    parsed_diff = _with_untracked_lines(
        _parse_diff(canonical_patch),
        untracked_files,
    )
    unknown_evidence = list(parsed_diff.errors)
    tracked_manifest_paths = {
        changed.path for changed in files if changed.content_sha256 is None
    }
    missing_sections = tracked_manifest_paths - set(parsed_diff.tracked_paths)
    if missing_sections:
        unknown_evidence.append(
            "Canonical diff is missing tracked section(s) for: "
            + ", ".join(sorted(missing_sections, key=_path_sort))
            + "."
        )

    all_findings: list[PolicyFinding] = []
    results: list[PolicyRuleResult] = []

    allowed_findings: list[PolicyFinding] = []
    if configuration.allowed_paths:
        for changed in files:
            for path in _affected_paths(changed):
                if _matches(path, configuration.allowed_paths):
                    continue
                allowed_findings.append(
                    _finding(
                        rule=PolicyRule.ALLOWED_PATHS,
                        blocking=True,
                        file=path,
                        evidence=(_changed_file_evidence(changed),),
                        explanation=(
                            "Changed path falls outside the configured allow list."
                        ),
                        limitations=(
                            "Allow-list matching is case-sensitive and uses glob "
                            "patterns, not Git pathspec semantics.",
                        ),
                    )
                )
    allowed_tuple = tuple(allowed_findings)
    all_findings.extend(allowed_tuple)
    results.append(
        _result(
            rule=PolicyRule.ALLOWED_PATHS,
            blocking=True,
            applicable=bool(configuration.allowed_paths),
            findings=allowed_tuple,
            explanation="All affected paths must match a configured allowed pattern.",
            limitations=(
                "Renames are evaluated at both their previous and current paths.",
            ),
        )
    )

    forbidden_findings: list[PolicyFinding] = []
    if configuration.forbidden_paths:
        for changed in files:
            for path in _affected_paths(changed):
                matching = tuple(
                    pattern
                    for pattern in configuration.forbidden_paths
                    if _matches(path, (pattern,))
                )
                if not matching:
                    continue
                forbidden_findings.append(
                    _finding(
                        rule=PolicyRule.FORBIDDEN_PATHS,
                        blocking=True,
                        file=path,
                        evidence=(
                            PolicyEvidence(
                                kind=PolicyEvidenceKind.CHANGED_FILE,
                                detail=(
                                    f"Status {changed.status.value}; matched forbidden "
                                    f"pattern(s): {', '.join(matching)}."
                                ),
                            ),
                        ),
                        explanation=(
                            "Changed path matches a configured forbidden pattern."
                        ),
                        limitations=(
                            "Deny-list matching is case-sensitive and uses glob "
                            "patterns, not Git pathspec semantics.",
                        ),
                    )
                )
    forbidden_tuple = tuple(forbidden_findings)
    all_findings.extend(forbidden_tuple)
    results.append(
        _result(
            rule=PolicyRule.FORBIDDEN_PATHS,
            blocking=True,
            applicable=bool(configuration.forbidden_paths),
            findings=forbidden_tuple,
            explanation="No affected path may match a configured forbidden pattern.",
            limitations=(
                "Renames are evaluated at both their previous and current paths.",
            ),
        )
    )

    max_findings: tuple[PolicyFinding, ...] = ()
    if configuration.max_files is not None and len(files) > configuration.max_files:
        max_findings = (
            _finding(
                rule=PolicyRule.MAXIMUM_FILES,
                blocking=True,
                file=None,
                evidence=(
                    PolicyEvidence(
                        kind=PolicyEvidenceKind.FILE_COUNT,
                        detail=(
                            f"Observed {len(files)} changed files; configured maximum "
                            f"is {configuration.max_files}."
                        ),
                    ),
                ),
                explanation=(
                    f"{len(files)} changed files exceed the configured maximum "
                    f"of {configuration.max_files}."
                ),
                limitations=(
                    "A rename or copy is represented as one changed-file "
                    "manifest entry.",
                ),
            ),
        )
    all_findings.extend(max_findings)
    results.append(
        _result(
            rule=PolicyRule.MAXIMUM_FILES,
            blocking=True,
            applicable=configuration.max_files is not None,
            findings=max_findings,
            explanation="Changed-file count must not exceed the configured maximum.",
            limitations=("Line count and change size do not affect this rule.",),
        )
    )

    test_files = tuple(
        changed
        for changed in files
        if _is_classified(changed, configuration.classification.test_files)
    )
    protected_test_findings = (
        tuple(
            _finding(
                rule=PolicyRule.PROTECTED_TESTS,
                blocking=True,
                file=changed.path,
                evidence=_structural_evidence(changed, parsed_diff),
                explanation="A classified test file changed while tests are protected.",
                limitations=(_LIMIT_PATH_CLASSIFICATION,),
            )
            for changed in test_files
        )
        if not configuration.tests_may_change
        else ()
    )
    all_findings.extend(protected_test_findings)
    results.append(
        _result(
            rule=PolicyRule.PROTECTED_TESTS,
            blocking=True,
            applicable=not configuration.tests_may_change,
            findings=protected_test_findings,
            explanation=(
                "Classified test files may not change unless explicitly allowed."
            ),
            limitations=(_LIMIT_PATH_CLASSIFICATION,),
        )
    )

    ci_files = tuple(
        changed
        for changed in files
        if _is_classified(changed, configuration.classification.ci_files)
    )
    protected_ci_findings = (
        tuple(
            _finding(
                rule=PolicyRule.PROTECTED_CI,
                blocking=True,
                file=changed.path,
                evidence=_structural_evidence(changed, parsed_diff),
                explanation="A classified CI file changed while CI is protected.",
                limitations=(_LIMIT_PATH_CLASSIFICATION,),
            )
            for changed in ci_files
        )
        if not configuration.ci_may_change
        else ()
    )
    all_findings.extend(protected_ci_findings)
    results.append(
        _result(
            rule=PolicyRule.PROTECTED_CI,
            blocking=True,
            applicable=not configuration.ci_may_change,
            findings=protected_ci_findings,
            explanation="Classified CI files may not change unless explicitly allowed.",
            limitations=(_LIMIT_PATH_CLASSIFICATION,),
        )
    )

    dependency_patterns = (
        *configuration.classification.dependency_manifests,
        *configuration.classification.dependency_lockfiles,
    )
    dependency_files = tuple(
        changed for changed in files if _is_classified(changed, dependency_patterns)
    )
    dependency_findings = (
        tuple(
            _finding(
                rule=PolicyRule.ADDED_DEPENDENCIES,
                blocking=True,
                file=changed.path,
                evidence=_structural_evidence(changed, parsed_diff),
                explanation=(
                    "A classified dependency manifest or lockfile changed while "
                    "dependency changes are protected."
                ),
                limitations=(
                    _LIMIT_PATH_CLASSIFICATION,
                    "This rule reports any classified manifest or lockfile change; "
                    "it does not infer whether a dependency was semantically added.",
                ),
            )
            for changed in dependency_files
        )
        if not configuration.dependencies_may_change
        else ()
    )
    all_findings.extend(dependency_findings)
    results.append(
        _result(
            rule=PolicyRule.ADDED_DEPENDENCIES,
            blocking=True,
            applicable=not configuration.dependencies_may_change,
            findings=dependency_findings,
            explanation=(
                "Classified dependency manifests and lockfiles may not change unless "
                "explicitly allowed."
            ),
            limitations=(
                "The rule conservatively treats any classified file change as a "
                "dependency-integrity event.",
            ),
        )
    )

    deleted_files = tuple(
        changed for changed in files if changed.status is ChangeStatus.DELETED
    )
    deletion_findings = (
        tuple(
            _finding(
                rule=PolicyRule.DELETED_FILES,
                blocking=True,
                file=changed.path,
                evidence=(_changed_file_evidence(changed),),
                explanation="Deleted file is blocked by configuration.",
                limitations=(
                    "The rule records deletion only; it does not infer why the file "
                    "was removed.",
                ),
            )
            for changed in deleted_files
        )
        if configuration.block_deleted_files
        else ()
    )
    all_findings.extend(deletion_findings)
    results.append(
        _result(
            rule=PolicyRule.DELETED_FILES,
            blocking=True,
            applicable=configuration.block_deleted_files,
            findings=deletion_findings,
            explanation="File deletions are blocked when configured.",
            limitations=("Renames detected by Git are not treated as deletions.",),
        )
    )

    test_paths = {changed.path for changed in test_files}
    skip_lines: dict[str, list[_DiffLine]] = defaultdict(list)
    for path in sorted(test_paths, key=_path_sort):
        for line in parsed_diff.lines_by_path.get(path, ()):
            if line.kind != "added":
                continue
            text = _non_comment_text(line)
            if text is not None and _SKIP_OR_XFAIL.search(text) is not None:
                skip_lines[path].append(line)
    skip_findings = (
        _line_rule_findings(
            rule=PolicyRule.NEW_SKIP_OR_XFAIL,
            blocking=True,
            matching_lines=skip_lines,
            explanation="New skip or xfail marker detected in a classified test file.",
            limitations=(_LIMIT_TEXT_HEURISTICS, _LIMIT_PATH_CLASSIFICATION),
        )
        if configuration.block_new_skips
        else ()
    )
    all_findings.extend(skip_findings)
    test_line_evidence_exists = any(
        parsed_diff.lines_by_path.get(path) for path in test_paths
    )
    results.append(
        _result(
            rule=PolicyRule.NEW_SKIP_OR_XFAIL,
            blocking=True,
            applicable=configuration.block_new_skips and test_line_evidence_exists,
            findings=skip_findings,
            explanation=(
                "Added lines in classified tests are checked for common skip and "
                "xfail syntax."
            ),
            limitations=(_LIMIT_TEXT_HEURISTICS, _LIMIT_PATH_CLASSIFICATION),
        )
    )

    assertion_lines: dict[str, list[_DiffLine]] = defaultdict(list)
    for changed in test_files:
        if changed.status is ChangeStatus.DELETED:
            continue
        lines = parsed_diff.lines_by_path.get(changed.path, ())
        added_assertions = Counter(
            key
            for line in lines
            if line.kind == "added"
            for key in [_assertion_key(line)]
            if key is not None
        )
        unmatched_removed: list[_DiffLine] = []
        for line in lines:
            if line.kind != "removed":
                continue
            key = _assertion_key(line)
            if key is None:
                continue
            if added_assertions[key]:
                added_assertions[key] -= 1
                continue
            unmatched_removed.append(line)
        replacement_count = sum(added_assertions.values())
        detected = unmatched_removed[replacement_count:]
        if detected:
            assertion_lines[changed.path].extend(detected)
    assertion_findings = (
        _line_rule_findings(
            rule=PolicyRule.REMOVED_ASSERTION_LIKE_CALLS,
            blocking=True,
            matching_lines=assertion_lines,
            explanation=(
                "Possible assertion removal detected in a classified test file."
            ),
            limitations=(_LIMIT_ASSERTION_HEURISTIC, _LIMIT_PATH_CLASSIFICATION),
        )
        if configuration.block_removed_assertions
        else ()
    )
    all_findings.extend(assertion_findings)
    results.append(
        _result(
            rule=PolicyRule.REMOVED_ASSERTION_LIKE_CALLS,
            blocking=True,
            applicable=(
                configuration.block_removed_assertions and test_line_evidence_exists
            ),
            findings=assertion_findings,
            explanation=(
                "Removed lines in classified tests are checked for assertion-like "
                "syntax."
            ),
            limitations=(_LIMIT_ASSERTION_HEURISTIC, _LIMIT_PATH_CLASSIFICATION),
        )
    )

    timeout_findings = _value_increase_findings(
        diff=parsed_diff,
        rule=PolicyRule.INCREASED_TIMEOUT_LIKE_VALUES,
        kind="timeout",
        blocking=configuration.block_increased_timeouts,
        explanation="Timeout-like value increased.",
    )
    all_findings.extend(timeout_findings)
    any_line_evidence = any(parsed_diff.lines_by_path.values())
    results.append(
        _result(
            rule=PolicyRule.INCREASED_TIMEOUT_LIKE_VALUES,
            blocking=configuration.block_increased_timeouts,
            applicable=any_line_evidence,
            findings=timeout_findings,
            explanation=(
                "Comparable numeric timeout-like assignments are checked for increases."
            ),
            limitations=(_LIMIT_VALUE_HEURISTIC,),
        )
    )

    retry_findings = _value_increase_findings(
        diff=parsed_diff,
        rule=PolicyRule.INCREASED_RETRY_LIKE_VALUES,
        kind="retry",
        blocking=configuration.block_increased_retries,
        explanation="Retry-like value increased.",
    )
    all_findings.extend(retry_findings)
    results.append(
        _result(
            rule=PolicyRule.INCREASED_RETRY_LIKE_VALUES,
            blocking=configuration.block_increased_retries,
            applicable=any_line_evidence,
            findings=retry_findings,
            explanation=(
                "Comparable numeric retry-like assignments are checked for increases."
            ),
            limitations=(_LIMIT_VALUE_HEURISTIC,),
        )
    )

    unknown = tuple(dict.fromkeys(unknown_evidence))
    findings_tuple = tuple(all_findings)
    return PolicyEvaluation(
        configuration=configuration,
        passed=(
            not any(finding.blocking for finding in findings_tuple) and not unknown
        ),
        results=tuple(results),
        findings=findings_tuple,
        unknown_required_evidence=unknown,
    )


__all__ = ["evaluate_policies"]
