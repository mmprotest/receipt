# Receipt Product Constitution

Status: accepted for v0.1
Date: 2026-07-28

## Purpose

Receipt is a tiny, local-first, agent-agnostic command-line tool that creates
state-bound evidence for software changes.

Its core promise is:

> Agents say done. Receipt shows what actually ran against the exact code they
> changed.

Receipt records narrower facts than a code review or correctness proof. It binds a
user-declared check and its output to concrete Git states, a canonical diff, and
transparent deterministic policies.

## Facts Receipt may establish

For v0.1, Receipt may establish only that:

1. one explicitly declared check produced the expected baseline result;
2. the same declared check produced the expected post-change result;
3. both executions and their evidence are associated with recorded repository
   states;
4. the verified state differs from the captured baseline state, or the receipt
   explicitly records that an unchanged verification was allowed;
5. the verified state includes the base commit plus staged, unstaged, and untracked
   changes;
6. the changed-file manifest complied, or did not comply, with declared
   deterministic boundaries; and
7. the current tree either matches the verified fingerprint or makes the receipt
   stale.

Receipt must use concrete language such as "the declared check passed" and must not
inflate that result into a broader claim.

## Product invariants

- The public v0.1 CLI has exactly four primary commands: `start`, `verify`, `show`,
  and `clean`.
- The person invoking Receipt chooses the check. Receipt never infers one from
  repository contents or configuration.
- One active check is supported. There is no multi-check scheduler.
- Receipt is independent of the editor, coding agent, script, or human that made the
  change.
- Source code and repository configuration are read-only to Receipt.
- Receipt may write only beneath the repository-local `.receipt/` directory.
- Receipt never edits `.gitignore`; it warns if `.receipt/` is not ignored.
- Evidence remains local unless the user deliberately copies it elsewhere.
- Required evidence that cannot be obtained is an error, never an implicit pass.
- User commands are preserved exactly. Receipt does not silently rewrite commands
  or suppress policy violations.
- Verification requires a baseline-to-verification fingerprint change by default.
  An intentional exception must be configured at `start` and recorded in the
  active session and final receipt.
- A final receipt must be written atomically and must never appear valid after a
  partial write.

## Verdict vocabulary

The only public verdicts are:

- `PASS`: all required evidence exists, the repository-change requirement or its
  explicit override is satisfied, and declared expectations and policies match.
- `FAIL`: captured evidence shows no required repository change or contradicts a
  declared expectation or policy.
- `STALE`: the current state no longer matches the state bound to a receipt.
- `ERROR`: required evidence is missing, invalid, unsafe to access, or could not be
  obtained.

The intended process exit codes are 0 for `PASS` or a successful non-verdict
operation, 1 for `FAIL`, 2 for `ERROR` or invalid usage, and 3 for `STALE`.

## Transparent policy boundary

v0.1 policy checks may use only deterministic, inspectable evidence for:

- allowed and forbidden paths;
- a maximum changed-file count;
- protected tests and CI configuration;
- deleted files;
- added dependencies when detection is reliable;
- new skip or xfail markers;
- removed assertion-like calls;
- increased timeout-like or retry-like values;
- a changed verification command; and
- a current state that differs from the receipt state.

These checks are deliberately conservative. They report matching text and paths;
they do not claim perfect semantic detection.

## Explicit v0.1 rejections

The core must not:

- write or modify source code;
- launch, manage, or orchestrate coding agents;
- integrate a particular agent into the core;
- use an LLM;
- perform generic code review or generate tests;
- decide that a chosen check is sufficient;
- manage multiple agents or worktrees;
- push, commit, open pull requests, or publish releases automatically;
- upload source code or require an account;
- provide a cloud service, web dashboard, HTTP API, or database;
- collect telemetry;
- implement plugins or a plugin system;
- implement a workflow language or DAG engine; or
- claim semantic correctness, security, completeness, or merge readiness.

Orchestration, LLM use, cloud services, dashboards, databases, plugins, and semantic
correctness claims are expressly outside v0.1, not merely deferred implementation
details.

## Milestone 0 boundary

Milestone 0 contains documentation, packaging, a versioned inert data contract, and
placeholder help for the four commands. It does not inspect Git, execute a command,
create `.receipt/`, evaluate policies, hash evidence, or emit verdicts.

Changes that cross this boundary require a later milestone and an explicit update to
the relevant architecture decision record. Convenience is not sufficient reason to
weaken an invariant.

## Milestone 2 boundary

Milestone 2 implements only controlled `start` baseline execution and active-session
storage on top of the Milestone 1 Git fingerprint. It does not verify post-change
state, evaluate policies, issue final receipt verdicts, detect staleness through the
public CLI, or delete data. The other three primary commands remain fail-closed
placeholders. None of the explicit v0.1 rejections above is relaxed.

## Milestone 3 boundary

Milestone 3 implements exact stored-command verification, immutable final receipts,
basic allowed/forbidden path, maximum-file, and configured deletion policies, plus
read-only freshness inspection. It does not implement advanced anti-greenwashing
heuristics or destructive cleanup. None of the explicit v0.1 rejections above is
relaxed.

## Milestone 4 boundary

Milestone 4 adds only deterministic, inspectable policy checks over the canonical
changed-file manifest and exact unified-diff lines. It classifies test, CI,
dependency-manifest, and lockfile paths with recorded configurable patterns. It can
block protected-file changes, dependency-file changes, deletions, new common
skip/xfail markers, and possible assertion removals. Numeric timeout-like and
retry-like increases are warnings by default and may be configured as blocking.

These rules do not use an LLM, infer intent, review code, or establish semantic
correctness. They report their evidence and limitations. Cleanup and every later
milestone remain excluded, and none of the explicit v0.1 rejections above is
relaxed.

## Milestone 5 boundary

Milestone 5 completes only the local four-command lifecycle: strict corruption and
evidence-manifest validation, interrupted-operation diagnostics, one
cross-platform repository mutation lock, configurable local limits/warnings, and
confirmed deletion of fixed-layout Receipt-owned data under `.receipt/`.

Cleanup never follows stored paths, symlinks, or junctions; never deletes
repository or unknown data; and never prunes automatically. Recovery markers are
diagnostic and cannot make partial state valid. Release publication, external
services, orchestration, LLM behavior, semantic review, and every explicit v0.1
rejection remain excluded.

## Milestone 6 boundary

Milestone 6 changes presentation and portability only: compact Rich human output,
quiet/verbose modes, one versioned machine envelope, typed actionable diagnostics,
cross-platform compatibility tests, and reproducible local performance measurement.

It adds no fifth command, daemon, web/API surface, network behavior, agent
integration, plugin, telemetry, workflow language, semantic analysis, or automatic
decision. The four-command evidence model and all explicit v0.1 rejections remain
unchanged.
