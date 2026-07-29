# Receipt

Agents say done. Receipt shows what actually ran against the exact code they changed.

The first failure below comes from the shipped
[`examples/test-greenwashing`](examples/test-greenwashing/README.md) fixture. The
declared command became green (`EXIT 0`), but Receipt independently rejected the
change because a protected assertion was removed. These are the decisive lines
from Receipt's real terminal output; run-specific paths and hashes are omitted.

```console
Agent: Done. All tests pass.

$ receipt verify

RECEIPT: FAIL

Integrity
  Rules: 1 failed / 0 warning / 6 passed / 4 not applicable
  Findings:
    - FAIL [removed-assertion-like-calls] — tests/test_auth.py: Possible assertion removal detected in a classified test file.
      -10: assert response.status_code == 401
Verification
  Expected/result: pass / EXIT 0
```

Receipt does not prove semantic correctness or determine whether the selected
check is sufficient. Its anti-greenwashing heuristics have known false positives
and false negatives. Source code and evidence remain local under `.receipt/`;
Receipt uses no LLM and does not launch or run coding agents.

## Quick start

```console
$ receipt start \
    --claim "Fix expired token refresh" \
    --before fail \
    --after pass \
    -- pytest tests/test_auth.py::test_expired_token
BASELINE: CAPTURED

$ # an external tool or developer changes the code
$ receipt verify
RECEIPT: PASS

$ receipt show
RECEIPT: CURRENT

$ # a subsequent one-byte change invalidates the evidence
$ receipt show
RECEIPT: STALE
```

Receipt 0.1.0 is alpha software prepared for its first public release. It is not a
semantic correctness proof or a production-readiness claim. The distributions,
automation, examples, and documentation are release-ready; publication remains an
explicit maintainer action.

## The problem

An agent or human can say a change is finished, but that is not evidence that a
particular check ran against the exact changed tree. Test output can also outlive
the code that produced it.

Receipt is a tiny, local-first, agent-agnostic CLI. It binds one declared
before/after check, exact Git states, a canonical diff, and transparent scope and
integrity findings into an inspectable local record. It does not decide whether the
selected check is relevant or sufficient.

`--yes` skips confirmation but never suppresses the exact preview. Verification
always executes the command stored by `start`; it has no replacement-command
option.

## Installation

The PyPI distribution is named `receipt-evidence` because the unrelated
distribution name `receipt` is already occupied. The executable and import package
remain `receipt`.

After publication, run without a persistent installation:

```console
uvx --from receipt-evidence receipt --help
```

Or install as an isolated CLI:

```console
uv tool install receipt-evidence
# alternatively:
pipx install receipt-evidence
```

The release has not been published by this repository-preparation work. To install
the locally built wheel now:

```console
uv build
uv tool install ./dist/receipt_evidence-0.1.0-py3-none-any.whl
receipt --version
```

For development:

```console
git clone https://github.com/mmprotest/receipt.git
cd receipt
uv sync --locked --all-groups
uv run --no-sync receipt --help
```

Receipt requires Python 3.11 or newer and the Git CLI. See the complete
[installation and uninstall guide](docs/INSTALLATION.md).

## Four commands

- `receipt start` captures one expected baseline and creates `.receipt/active.json`.
- `receipt verify` runs the exact stored command and writes an immutable receipt.
- `receipt show` validates receipt/evidence hashes and checks freshness by default.
- `receipt clean` removes only the exact Receipt-owned data confirmed by the user.

These are the only four primary v0.1 commands. Git inspection remains an internal
Python API, not a fifth command.

### Start

Direct argument-vector mode is the default and never invokes a shell:

```console
receipt start \
  --claim "Fix auth" \
  --before fail \
  --after pass \
  -- pytest tests/test_auth.py
```

Expectations are `pass` (exit 0), `fail` (any non-zero exit), or `exit:<n>` (that
exact exit code). Timeout, cancellation, and launch errors do not count as expected
failures. Explicit shell syntax is accepted only through `--shell-check`; Receipt
labels and records that mode and does not infer it.

The earlier `--check <executable>` plus repeated `--check-arg <argument>` form
remains supported. In the recommended delimiter form, everything after `--` is
stored as the exact non-shell argument vector. Receipt options are still validated
normally before the delimiter.

When active state exists, `start` refuses replacement by default. `--replace`
requires confirmation unless `--yes` is supplied, and the prior active file remains
valid unless the replacement baseline succeeds.

### Verify

`receipt verify` validates the active-session integrity hash and baseline evidence,
captures current Git state, evaluates deterministic scope and integrity rules,
previews the stored command, obtains approval, and executes it at the repository
root.

The verification fingerprint must differ from the exact baseline fingerprint
captured by `receipt start`. An identical state produces `FAIL` even when the
command expectation passes. `receipt start --allow-no-change` is the explicit
exception for intentional unchanged-state verification; the stored active session,
final receipt, terminal output, and JSON output all disclose that choice.

Each attempt that reaches final publication gets a new run ID. Its complete evidence
directory is committed first; its immutable `.receipt/runs/<run-id>.json` is written
last. `PASS` requires the repository-change rule (or its stored override), the
stored `after` expectation, and all implemented policies. A mismatch produces
`FAIL`; missing, corrupted, or unknown required evidence fails closed as `ERROR`.

The active session remains unchanged so verification can be rerun until it is
removed with `receipt clean --active-only` or a broader confirmed clean.

### Show

`receipt show` selects the latest final receipt, verifies its canonical hash and all
six evidence files, then recomputes the current `working-tree-v1` fingerprint:

- `CURRENT` exits 0;
- `STALE` exits 3;
- invalid receipt, corrupted evidence, or unreadable state reports `ERROR` and
  exits 2.

Use `--run <run-id>` for an exact immutable run, `--json` for a
`receipt-cli-output-v1` envelope containing the schema-valid receipt under
`data.receipt`, `--markdown` for a Markdown summary, and `--verbose` for local
evidence details. `--no-state-check` is explicitly labelled dangerous and reports
`NOT CHECKED`; it never changes the stored receipt.

### Clean

`receipt clean` defaults to all recognised Receipt data. It first reports active,
final, corrupt, incomplete, and unknown counts, prints the exact deletion scope,
and asks for confirmation. `--yes` skips only the prompt.

Use `--active-only` for the active session and its validated baseline evidence,
`--run <run-id>` for one exact final receipt and its evidence, or `--all` to state
the default scope explicitly. Selectors are mutually exclusive. Clean refuses
path traversal, symlinks, junctions, changed targets, and unknown entries within
the selected scope. It never deletes repository files or silently removes unknown
`.receipt/` content.

Cleanup retains the empty Receipt directory structure and `.receipt/start.lock`
for safe cross-process coordination. An interrupted clean leaves
`.receipt/clean.incomplete.json`; rerunning clean recomputes a fresh safe plan
rather than trusting paths in that marker.

## Terminal and machine output

Human output uses Rich headings and status styling when stdout/stderr are interactive.
`NO_COLOR`, `CI`, a `dumb` terminal, and non-TTY streams receive plain text with no
ANSI control sequences.

`start`, `verify`, `show`, and `clean` support `--json`. Stdout then contains exactly
one versioned `receipt-cli-output-v1` document, including typed diagnostics for
non-zero outcomes. Mandatory command and deletion previews still appear before the
operation and use stderr in JSON mode, so stdout remains parseable. Prompts also use
stderr. `--quiet` keeps stdout to the final status while retaining those safety
previews on stderr; `--verbose` adds bounded command output and evidence details.
`show --markdown` remains a separate human-readable format.

See the [CLI reference](docs/CLI_REFERENCE.md), [JSON contract](docs/JSON_OUTPUT.md),
and [troubleshooting guide](docs/TROUBLESHOOTING.md).

## Configuration

CLI flags override `.receipt.toml`, which overrides safe defaults. Receipt supports
one active check and never infers a command from repository files.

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
test_files = ["tests/**", "**/tests/**", "test_*.py", "**/*_test.py"]
ci_files = [".github/workflows/**", ".gitlab-ci.yml"]
dependency_manifests = ["pyproject.toml", "package.json", "**/package.json"]
dependency_lockfiles = ["uv.lock", "package-lock.json", "**/package-lock.json"]

[limits]
terminal_output_bytes = 8192
max_untracked_file_bytes = 16777216
max_untracked_total_bytes = 67108864
evidence_warning_bytes = 104857600
retained_run_warning = 100
```

The classifier lists replace Receipt's repository-agnostic defaults when supplied.
Matching is deterministic, case-sensitive glob matching over normalised `/` paths.
Timeout-like and retry-like increases are warnings by default; their `block_*`
flags turn the same evidence into blocking failures. See
[policies](docs/POLICIES.md) for every default and rule.

The corresponding concise CLI overrides are `--output-bytes`,
`--untracked-file`, `--untracked-sum`, `--evidence-limit`, and `--run-warning`.
Terminal output remains bounded while full stdout/stderr evidence stays local.
Large evidence and retained-run thresholds warn only; Receipt never deletes data
based on retention. Untracked limits fail closed instead of silently omitting
content.

## What a receipt proves

A valid, current `PASS` receipt establishes the narrower facts that:

- the declared check produced its expected baseline result;
- the exact same stored check produced its expected verification result;
- the verified working-tree fingerprint differs from the captured baseline
  fingerprint, unless the receipt explicitly records `allow_no_change = true`;
- the baseline and verification are bound to deterministic Git working-tree
  fingerprints, including dirty and untracked state;
- the receipt binds a canonical base-commit-to-verified-tree diff, changed-file
  manifest, modes, renames, deletions, and line statistics;
- every configured blocking scope and integrity rule passed; and
- the current tree still matches the verified fingerprint.

The base-commit diff deliberately includes any dirty files already present at
`start`. This is conservative: pre-existing dirty changes can cause a scope failure
instead of being silently omitted.

## What it does not prove

A receipt does not prove that:

- the change is semantically correct, secure, complete, or ready to merge;
- the selected check is relevant or sufficient;
- all possible tests passed;
- a passing check was not weak or misleading; or
- an agent or human made a good engineering decision.

Receipt records state-bound evidence. It does not turn a narrow check into a
correctness claim.

## Local and private by design

Receipt uses the local Git CLI and writes only under `.receipt/`. It does not upload
source, require an account, use telemetry, or call a cloud service. It never edits
`.gitignore`; it warns when `.receipt/` is not ignored.

The approved check is not sandboxed. It runs with the user's normal permissions and
can modify files, access the network, or print secrets. Receipt brackets execution
with Git snapshots and refuses final publication when persistent repository state
changes, but that is not a security boundary or filesystem event recorder.

Complete output evidence preserves exact bytes and may contain secrets. Terminal
views are bounded and control-neutralised. Treat `.receipt/` as sensitive before
sharing it.

Receipt validates active/final JSON, canonical hashes, evidence hashes and sizes,
exact evidence manifests, and run/path consistency before use. Corrupt immutable
receipts are never repaired. Start, verify, and clean share a non-blocking OS lock;
its PID/time metadata is diagnostic, while the OS lock remains authoritative.

## Non-goals for v0.1

Receipt will not:

- write or modify source code itself;
- launch, manage, or orchestrate coding agents;
- use an LLM or perform generic code review;
- generate tests or decide whether a test is sufficient;
- manage multiple agents or worktrees;
- open pull requests, push, or auto-commit;
- run a cloud service, web dashboard, HTTP API, or database;
- provide telemetry or a plugin system;
- implement a workflow language or DAG engine; or
- claim semantic correctness.

See [the product constitution](docs/PRODUCT_CONSTITUTION.md) for the frozen v0.1
boundary.

## Adversarial benchmark

The external, manifest-driven benchmark runs the real CLI in temporary Git
repositories without agents or fixture-specific production branches. The
checked-in 17-scenario run reproduced all documented behavior while openly
recording 8/9 blocking catches, 2/2 warning catches, one widened-assertion false
negative, and one benign timeout-like warning false positive.

See the [benchmark method and limitations](docs/BENCHMARK.md), the
[reproduction guide](benchmarks/README.md), and the
[raw-derived result](benchmarks/results/results.md). These small-fixture numbers
are evidence, not a claim of semantic correctness or general detection rates.

## Working examples

Three shipped fixture repositories reproduce the main launch behavior without
network access or agents:

- [genuine bug fix](examples/bug-fix/README.md): failing baseline to
  `PASS/CURRENT`;
- [greenwashing failure](examples/test-greenwashing/README.md): a green check
  blocked by exact assertion-removal evidence; and
- [stale receipt](examples/stale-receipt/README.md): a verified receipt becomes
  `STALE` after one byte changes.

Their expected-output files are captured from real executions and rechecked in the
test suite.

## Status

Milestone 8 prepares the `receipt-evidence` source distribution, wheel, console
entry point, packaged schemas, cross-platform clean-install tests, tag builds, and
manual trusted-publishing workflow. It does not publish automatically. Milestone
7 provides the reproducible external adversarial benchmark. Milestones 0–6 provide
the constitution, Git fingerprint, controlled runner, immutable receipts,
freshness, policies, storage lifecycle, and portable terminal/machine output.

See [Git state](docs/GIT_STATE.md),
[command execution](docs/COMMAND_EXECUTION.md),
[receipt schema](docs/RECEIPT_SCHEMA.md),
[stale receipts](docs/STALE_RECEIPTS.md),
[policies](docs/POLICIES.md),
[anti-greenwashing limits](docs/ANTI_GREENWASHING.md),
[storage and recovery](docs/STORAGE_AND_RECOVERY.md), and
[clean](docs/CLEAN.md), plus the
[CLI reference](docs/CLI_REFERENCE.md),
[JSON output contract](docs/JSON_OUTPUT.md), and
[troubleshooting guide](docs/TROUBLESHOOTING.md), plus the
[adversarial benchmark](docs/BENCHMARK.md),
[installation guide](docs/INSTALLATION.md), and
[release process](docs/RELEASE_PROCESS.md).

All four v0.1 commands are implemented. Receipt still makes no semantic
correctness claim.

## Contributing

Bug reports and focused pull requests are welcome. Read
[CONTRIBUTING.md](CONTRIBUTING.md), the
[Code of Conduct](CODE_OF_CONDUCT.md), and the product constitution before
changing behavior. Security reports follow [SECURITY.md](SECURITY.md).

Release history is recorded in [CHANGELOG.md](CHANGELOG.md); v0.1 details are in
the [release notes](docs/releases/V0.1.0.md).

## Licence

Licensed under the [Apache License 2.0](LICENSE).
