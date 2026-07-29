# Stale Receipts

Status: implemented in Milestone 3

A final receipt never changes after publication. Freshness is a fact about the
relationship between that immutable receipt and the repository now.

## Default check

`receipt show` loads the latest receipt, verifies its canonical receipt hash and all
required evidence, captures a new deterministic `working-tree-v1` fingerprint, and
compares it with `verification.fingerprint.sha256`.

The result is:

- `CURRENT` with exit 0 when the fingerprints are identical;
- `STALE` with exit 3 when they differ; or
- `ERROR` with exit 2 when the receipt, evidence, Git state, or required content
  cannot be validated.

The immutable stored verdict remains visible separately. A `FAIL` receipt can be
current, and a previously passing receipt can be stale.

## What changes freshness

The fingerprint binds the current HEAD commit, staged patch, unstaged patch,
untracked path/content hashes, deletions, renames, copies, modes, and normalised
paths. Consequently, freshness changes for:

- a one-byte tracked or untracked content edit;
- staging or unstaging content;
- adding, deleting, renaming, or copying a path;
- a supported executable/mode or type transition;
- changing commits or detached-HEAD state through the bound HEAD SHA; or
- any other represented Git-state difference.

Absolute repository path, clock time, hostname, username, environment values, and
branch display name are not fingerprint inputs.

If every bound byte and Git-state fact is restored exactly, the original receipt
becomes `CURRENT` again. Receipt does not mutate the JSON to record either state.

## Selecting and rendering

`receipt show --run <run-id>` checks a specific immutable run. Without `--run`, the
validated receipt with the latest completion timestamp is selected, with run ID as
a deterministic tie-breaker.

Compact text is the default. `--quiet` prints only freshness. `--verbose` adds
changed paths, command display, fingerprint, and evidence references. `--markdown`
emits a control-neutralised summary. `--json` emits one
`receipt-cli-output-v1` envelope containing the schema-valid receipt at
`data.receipt`; its process exit code still reports freshness.

## Dangerous opt-out

`--no-state-check` skips only the live fingerprint comparison. It prints a
`DANGEROUS` warning and reports `NOT CHECKED`; it does not call a stale receipt
current and does not bypass receipt/evidence integrity validation.

This option can be useful for inspecting an archived receipt when its repository
state is intentionally unavailable, but its output is not freshness evidence.

## Rerunning verification

The active session remains unchanged after every final receipt. Restore or update
the intended code and run:

```console
receipt verify
```

Verification again previews and executes the exact stored command, creates a new
run/evidence directory, and leaves earlier receipts byte-for-byte unchanged.
Confirmed `receipt clean` is available, but verification performs no automatic
deletion.
