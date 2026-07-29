# ADR 0001: State-Bound Evidence

- Status: Accepted
- Date: 2026-07-28

## Context

A test result is not durable evidence if it is associated only with a branch name or
commit. Software work routinely includes staged, unstaged, and untracked content,
and any of those bytes can change after a check runs. A receipt that hashes only
`HEAD` could remain apparently valid while the verified working tree has changed.

## Decision

Receipt evidence is bound to a deterministic fingerprint of the complete relevant
Git state:

- base commit;
- staged and unstaged canonical diffs;
- untracked relative paths and content hashes;
- deletion, rename, copy, type, and mode information where available; and
- normalised repository-relative paths.

The fingerprint excludes timestamps, absolute paths, hostnames, usernames,
environment values, and enumeration order. The post-change receipt also binds the
canonical diff and evidence-file hashes. `show` recomputes the current fingerprint;
any mismatch reports `STALE`.

Unknown required evidence reports `ERROR`. A commit-only fallback is forbidden.

## Consequences

- Receipts detect changes that do not create a commit.
- Staging or unstaging content may change the state binding even when file bytes are
  unchanged, because the recorded Git state changed.
- Cross-platform canonicalisation and path containment require careful integration
  tests.
- Receipt can establish content identity and executed-check facts, but not semantic
  correctness.

