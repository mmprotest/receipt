# Transparent Anti-Greenwashing Checks

Status: implemented in Milestone 4

Receipt detects a small set of inspectable ways a change can make a declared check
look green without addressing the claimed problem. It reports evidence, not intent.
There is no LLM, generic review, semantic analysis, or claim of perfect detection.

## What is detected

### Protected files

Test and CI paths are classified using the exact patterns stored at `start`.
Dependency manifests and lockfiles use separate configurable classifiers. When a
category is protected, any classified changed file is blocking. The finding
includes path, status, modes, rename source where applicable, and exact changed
lines when textual patch evidence exists.

This catches a disabled CI step or a modified regression test without needing to
guess why the edit was made.

### Deleted files

Git-reported deletions are blocking by default. Git-detected renames are not treated
as deletions. Receipt does not infer whether a deletion is harmless or necessary.

### New skip and xfail markers

Added lines in classified tests are checked for common, code-shaped syntax:

- pytest `skip`, `skipif`, and `xfail` decorators/calls/parameter marks;
- unittest skip decorators;
- JavaScript/TypeScript `.skip`, `xit`, and `xdescribe`;
- Rust `#[ignore]`; and
- common `@Ignore`/`@Disabled` annotations.

Comments are ignored. The exact added line and new line number are recorded.

### Possible assertion removal

Removed lines in classified tests are checked for conservative assertion-like
syntax, including Python `assert` and unittest-style calls, Rust assertion macros,
JavaScript/TypeScript `expect`, and common `assert.*`/`require.*` calls.

Receipt says `possible assertion removal`. It does not say an assertion was
semantically weakened. Identical moved assertions and one-for-one replacements
with another assertion-like line are paired to reduce routine-edit false positives.
Deleted files are handled by the deletion rule instead of duplicating every removed
assertion.

### Timeout-like and retry-like increases

Removed and added lines are paired by a normalised assignment key. Receipt compares
only direct numeric literals. Recognised timeout-like keys contain `timeout` or use
conservative names such as `deadline`/`time_limit`; retry-like keys use retry-count
or attempt names while excluding delay/backoff/interval names.

An increase reports both exact lines, both line numbers, and old/new numeric values.
These findings are warnings by default. Configuration can make either category
blocking without changing the detector or evidence.

## What is deliberately not inferred

Receipt does not parse arbitrary programming languages or evaluate expressions. It
can miss:

- custom test decorators or project-specific skip wrappers;
- assertions expressed through domain helpers;
- an assertion weakened while remaining assertion-like;
- computed, environment-derived, unit-suffixed, or structurally moved timeout and
  retry values;
- dependency edits in a file not covered by the configured classifiers;
- semantically disabled CI expressed outside a classified CI file; and
- evasions split across files or generated code.

It can also flag benign changes:

- a manifest formatting or metadata change while dependencies are protected;
- an intentional removal of redundant assertion-like code;
- a justified timeout/retry increase; or
- an unusual path that happens to match a configured classifier.

That is why every finding contains a limitation and concrete evidence. The user can
adjust explicit policy configuration; Receipt does not silently waive a match.

## False-positive controls

The checked-in adversarial fixture covers:

- a genuine source fix with no finding;
- assertion removal;
- new skip and xfail markers;
- timeout and retry increases;
- disabled CI;
- forbidden test modification;
- dependency addition;
- deletion;
- an explicitly allowed ordinary test change; and
- controls for moved/replaced assertions, documentation text containing a skip
  phrase, and decreased timeout/retry values.

See
[`tests/fixtures/policies/adversarial-cases.json`](../tests/fixtures/policies/adversarial-cases.json)
and the golden public finding records in
[`tests/fixtures/policy-findings-v1.json`](../tests/fixtures/policy-findings-v1.json).

## Interpreting a PASS

A current `PASS` receipt means the declared check met its expectation and no
configured blocking rule matched the exact recorded state. It does not mean the
change is correct, the chosen check is sufficient, or every greenwashing strategy
was excluded.
