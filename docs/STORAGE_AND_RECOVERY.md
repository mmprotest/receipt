# Storage and recovery

Receipt stores local state only below the discovered repository's `.receipt/`
directory. It does not edit `.gitignore`, repository source, Git refs, or Git
configuration.

## Owned layout

```text
.receipt/
├── active.json
├── start.lock
├── clean.incomplete.json       # present only during/interrupted clean
├── runs/
│   └── <run-id>.json
├── evidence/
│   └── <run-id>/
│       ├── baseline.stdout.txt
│       ├── baseline.stderr.txt
│       ├── verification.stdout.txt
│       ├── verification.stderr.txt
│       ├── diff.patch
│       └── changed-files.json
└── .staging/
    └── <run-id>/
        └── incomplete.json
```

An active evidence directory contains exactly the two baseline streams. A final
receipt evidence directory contains exactly all six final files. Extra entries,
missing entries, redirects, or type changes make the corresponding state invalid.

Receipt recognises its bounded atomic-write temporary names and incomplete staging
directories for diagnostics and cleanup. It does not treat them as active sessions
or final receipts.

## Validation and corruption

Before `verify` uses active state, Receipt validates:

- strict `active-v1` JSON through the Pydantic model;
- the canonical active SHA-256;
- the locally represented repository root and run-scoped paths;
- an exact two-file evidence directory; and
- both baseline output sizes and SHA-256 hashes.

Before `show` accepts a final receipt, Receipt validates:

- strict `receipt-v1` JSON;
- filename/run ID agreement and all model invariants;
- the canonical receipt SHA-256, excluding only `receipt_sha256` itself;
- an exact six-file evidence directory; and
- every referenced evidence size and SHA-256.

Unknown required evidence fails closed. Immutable receipts are never rewritten or
silently repaired. A corrupt receipt can be removed only through a confirmed exact
`clean` scope.

## Atomic publication and incomplete state

Command output is written into `.receipt/.staging/<run-id>/` beside an
`incomplete.json` marker. Receipt requires the exact complete staging manifest,
removes the marker, and atomically renames the directory into `evidence/`.

`active.json` is written to a unique temporary regular file, flushed, and atomically
replaced only after the baseline expectation and evidence validation succeed.
Final receipt JSON is flushed to a unique temporary file and published without
overwriting an existing run. Evidence is always published before its referring
active/final JSON, so interruption cannot create an apparently complete reference
to missing evidence.

An abandoned staging directory, orphan evidence directory, recognised temporary
file, or `clean.incomplete.json` is reported as incomplete. `show`, `verify`, and
`clean` integrate these diagnostics; incomplete state is never selected as a valid
receipt.

## Mutation lock

`start`, `verify`, and `clean` use the same non-blocking OS lock at
`.receipt/start.lock`. POSIX uses `flock`; Windows uses a mandatory byte-range
lock. Lock metadata records:

- schema version;
- operation;
- process ID;
- UTC start time;
- held/released state; and
- UTC release time after normal completion.

The OS lock is authoritative. PID/time metadata is diagnostic and is never used to
kill a process. If metadata says `held` but the OS lock can be acquired, Receipt
reports stale metadata and safely replaces it. If the OS lock cannot be acquired,
the mutation fails immediately. There is no force-unlock option.

Read-only `show` does not take the mutation lock. It validates immutable state and
may report concurrent or incomplete storage diagnostics.

## Interrupted clean

Before deletion, clean atomically writes `clean.incomplete.json` with the rendered
scope and selected relative paths. Those paths are diagnostic only. Recovery always
rescans storage and builds a new safe plan; it never executes paths read from the
marker.

Deletion removes referring JSON before its evidence. Each target is repository-
relative, type-checked, identity-bound, and rechecked immediately before removal.
If a file is locked or an operation is interrupted, the marker remains and a later
confirmed clean can retry the remaining recognised data.

## Configurable limits

The resolved limits are stored in `active-v1`, copied into `receipt-v1`, and bound
by their canonical hashes:

```toml
[limits]
terminal_output_bytes = 8192
max_untracked_file_bytes = 16777216
max_untracked_total_bytes = 67108864
evidence_warning_bytes = 104857600
retained_run_warning = 100
```

`terminal_output_bytes` bounds each terminal preview, not the full local output
evidence. Untracked limits fail with an explicit error instead of omitting content.
Evidence and retained-run thresholds emit warnings only. Receipt never auto-deletes
by age, size, or run count.

## Platform notes

All storage components are inspected with no-follow metadata calls. Symlinks and
Windows reparse points/junctions are rejected. Atomic replacement is used for
mutable state and recovery markers. Windows locked-file errors leave an incomplete
clean marker and do not trigger broader deletion.

Filesystem durability after sudden power loss still depends on operating-system,
filesystem, and hardware guarantees. Directory flushes are attempted on POSIX;
Windows uses flushed file handles and atomic filesystem operations available to
Python.
