# Receipt v1 Schema

Status: implemented through Milestone 5

`ReceiptV1` in `src/receipt/models.py` is the authoritative typed model.
`schemas/receipt-v1.schema.json` is generated from that Pydantic v2 model and tests
require exact schema equality.

## Envelope

A final receipt contains:

- `schema_version = "receipt-v1"` and the tool version;
- a final `run_id` and the originating active `session_id`;
- the exact claim and repository root represented locally as `.`;
- timezone-aware session start and receipt completion times;
- `allow_no_change`, the resolved baseline decision, and
  `repository_change_detected`, the exact baseline-to-verification fingerprint
  comparison;
- baseline Git state, `working-tree-v1` fingerprint, command execution, expectation,
  and copied output evidence;
- the canonical base-commit-to-verified-tree diff and changed-file manifest;
- verification Git state, fingerprint, exact stored-command execution, expectation,
  and output evidence;
- resolved policy configuration/classifiers, one result per implemented rule,
  concrete typed findings, limitations, and required-evidence gaps;
- persisted terminal, untracked hashing, evidence-warning, and retained-run
  thresholds;
- immutable `PASS`, `FAIL`, or `ERROR`; and
- `receipt_sha256`.

`STALE` is never written into a final receipt. It is derived by comparing the
current tree with the immutable verified fingerprint.

## Evidence references

Every final receipt is self-contained under one run ID:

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

References use repository-relative `/` paths on every platform. Receipt models
require each reference to name the exact evidence filename beneath the receipt's
own run. Loading a receipt requires exactly those six regular files, with no
additional entries, and recomputes all six SHA-256 values and byte counts.

Baseline output is copied from active-session evidence into the final run. This
makes each immutable receipt independent of later active-session replacement.

## Canonical receipt hash

The receipt hash is:

```text
SHA-256(canonical JSON of every receipt field except receipt_sha256)
```

Canonical JSON is UTF-8 with sorted object keys, no insignificant whitespace,
JSON-native booleans/null, and no non-finite numbers. The pretty on-disk JSON is not
hashed directly.

Omitting only the hash field avoids self-reference while binding the claim,
commands, expectations, executions, fingerprints, no-change configuration and
finding, diff, manifest, policies, findings, limits, verdict, and evidence
references. A checked-in golden fixture freezes the current v1 calculation.

Immutable receipts created before these two fields existed remain readable without
rewriting their JSON. When both fields are absent, the loader validates the
historical canonical hash over the historical field set and exposes both values as
`null` in the in-memory compatibility model. It preserves the original verdict
rather than retroactively applying the new launch rule. New receipts must record
both booleans and use the current hash payload.

## Policy records

`PolicyEvaluation` stores:

- the exact resolved scope, integrity, and classification configuration;
- ordered `PolicyRuleResult` records with stable ID, blocking status,
  `PASS`/`FAIL`/`WARNING`/`NOT_APPLICABLE`, finding count, explanation, and
  limitations;
- `PolicyFinding` records for every failure or warning, each with a
  repository-relative file when applicable and typed concrete evidence; and
- fail-closed `unknown_required_evidence`.

Warnings do not make `policies.passed` false. A blocking finding or unknown
required evidence does. Exact line evidence records old/new line numbers and text;
value-increase records additionally bind the compared numeric values.

`active-v1` uses the same rule with `active_sha256` omitted. This detects command,
expectation, claim, policy, limit, or baseline metadata tampering before
verification can execute.

## Diff and changed-file manifest

`diff.patch` uses deterministic Git diff flags and compares the active baseline
commit with the verified working tree. A canonical JSON section binds every
untracked path, kind, mode, size, and content hash. `changed-files.json` is separate
canonical JSON containing sorted `ChangedFile` entries and full
`ChangeStatistics`.

The baseline `working-tree-v1` fingerprint separately binds the exact dirty state at
`start`. Because Milestone 2 did not retain a complete baseline patch/content copy,
the change diff is conservatively based on the baseline commit. Dirty files
already present at `start` therefore remain visible to scope rules rather than being
silently omitted.

## Cross-field validation

The Pydantic model rejects a receipt unless:

- baseline and verification state hashes agree with their fingerprints;
- the exact verification command equals the baseline command;
- the baseline met its declared expectation;
- the change base equals the baseline commit;
- every evidence path is scoped to the final run;
- all persisted resource limits are bounded and total untracked capacity is not
  smaller than the per-file capacity;
- changed-file count and canonical ordering agree with the manifest;
- `repository_change_detected` agrees exactly with inequality of the baseline and
  verification fingerprints;
- a new stored `PASS` has a detected repository change or
  `allow_no_change = true`, a met verification expectation, passing policies, and
  no unknown required evidence;
- a new stored `FAIL` has a repository-change, expectation, or policy mismatch;
  and
- no stored verdict is `STALE`.

Storage then verifies the canonical receipt hash and evidence content. Model
validity alone is not evidence validity.

## Publication order

Verification writes to an exclusive `.receipt/.staging/<run-id>/` directory. It
flushes complete evidence, confirms repository state did not change while the check
ran, and atomically renames the evidence directory. Only then does it publish the
final run JSON with non-overwriting semantics.

A crash may leave marked staging, orphan evidence, or an atomic temporary file,
but never a final JSON file that appears valid without all required evidence.
These entries are inspectable recovery diagnostics and are never selected as
valid runs. An existing run ID is immutable.

## Public JSON

`receipt show --json` places the validated `receipt-v1` document at
`data.receipt` in the CLI envelope. It performs the normal evidence and state
checks first; freshness is communicated through exit 0 (`CURRENT`) or exit 3
(`STALE`) so the JSON remains valid against the public schema.
