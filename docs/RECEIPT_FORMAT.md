# Receipt Formats

Status: `active-v1`, `working-tree-v1`, and `receipt-v1` are implemented through
Milestone 5.

The typed contracts live in `src/receipt/models.py`. Generated public schemas are
checked in at `schemas/active-v1.schema.json` and
`schemas/receipt-v1.schema.json`; equality tests prevent model/schema drift.

## Active session

`active-v1` is published only when the baseline meets its declared expectation and
the repository fingerprint is unchanged across execution. It records the exact
claim, command/mode, before/after expectations, timeout, resolved
`allow_no_change` decision, policies and resource limits, baseline Git
state/fingerprint, command execution, and separate output evidence.

`active_sha256` hashes canonical JSON with that field omitted. Loading active state
validates the model, hash, exact run-scoped paths, and baseline output content before
verification can run. Storage additionally requires the exact two-file baseline
evidence manifest.

An active session created before `allow_no_change` existed may omit that field.
Receipt verifies its historical hash over the historical field set, loads
`allow_no_change = false` as the secure default, and does not rewrite the file.

An active session is mutable only through an explicit successful
`receipt start --replace`. `receipt verify` never edits it, so it remains the stable
source for reruns.

## Working-tree fingerprint

`working-tree-v1` binds:

1. the exact HEAD object ID;
2. canonical staged and unstaged patch hashes and sizes;
3. sorted porcelain-v2 status metadata;
4. untracked repository-relative paths, kinds, modes, sizes, and content hashes;
5. deletions, renames, copies, conflicts, and mode/type information exposed by Git.

It excludes absolute paths, branch display name, clock time, host/user identity,
and environment values. See [Git state and fingerprinting](GIT_STATE.md).

## Final receipt

`receipt-v1` is one immutable verification result with self-contained baseline,
change, verification, policies, evidence, verdict, and final hash. It records
`allow_no_change` and `repository_change_detected` so a consumer can distinguish a
real state transition from an explicitly allowed unchanged verification. Every
final verification gets a new run ID linked to its originating active `session_id`.

The stored verdict is `PASS`, `FAIL`, or `ERROR`. `STALE` is derived later and is
never written into the original receipt. See [Receipt v1 schema](RECEIPT_SCHEMA.md)
for every field, canonical hash rules, cross-field validation, and atomic
publication.

## Storage

```text
.receipt/
├── active.json
├── runs/
│   └── <run-id>.json
└── evidence/
    └── <run-id>/
        ├── baseline.stdout.txt
        ├── baseline.stderr.txt
        ├── verification.stdout.txt
        ├── verification.stderr.txt
        ├── diff.patch
        └── changed-files.json
```

Hidden `.staging/` and `start.lock` entries are internal publication/locking
details. Receipt writes nowhere else, never edits `.gitignore`, and validates
symlink/reparse containment and bounded file types before trusting storage.

Receipt-owned *untracked* `.receipt/` content is excluded from Git snapshots so
evidence publication cannot stale itself. If a user stages or commits `.receipt/`
despite the ignore warning, it becomes ordinary tracked Git evidence and is not
silently hidden.

## Configuration mapping

CLI flags override `.receipt.toml`, which overrides safe defaults. Exactly one
direct argument-vector check may be configured; shell mode requires the explicit
CLI flag.

```toml
claim = "Fix expired token refresh"

[[checks]]
name = "expired-token regression"
command = ["pytest", "tests/test_auth.py::test_expired_token"]
before = "fail"
after = "pass"
timeout_seconds = 120

[scope]
allowed = ["src/**", "tests/**"]
forbidden = [".github/**"]
max_files = 5

[integrity]
allow_no_change = false
tests_may_change = false
ci_may_change = false
dependencies_may_change = false
block_deleted_files = true
block_new_skips = true
block_removed_assertions = true
block_increased_timeouts = false
block_increased_retries = false

[classification]
test_files = ["tests/**", "**/tests/**"]
ci_files = [".github/workflows/**"]
dependency_manifests = ["pyproject.toml", "package.json", "**/package.json"]
dependency_lockfiles = ["uv.lock", "package-lock.json", "**/package-lock.json"]
```

M4 evaluates path lists, maximum file count, protected tests/CI/dependencies,
deletions, new skip/xfail markers, possible assertion removals, and timeout/retry
increases. Classifier lists replace the built-in generic defaults when supplied.
Timeout/retry increases are warnings unless configured as blocking. Full rule
semantics and limitations are documented in [Deterministic policies](POLICIES.md).

`allow_no_change = false` is the safe default. The CLI equivalents are
`--allow-no-change` and `--require-change`; an explicit CLI value overrides this
table.
