# `receipt clean`

`receipt clean` is the only operation that deletes Receipt data. It never deletes
repository content and never follows a symlink, junction, reparse point, or stored
path.

## Default

With no selector, clean means all recognised Receipt-owned active, final, evidence,
staging, and atomic-temporary data:

```console
$ receipt clean
Receipt cleanup
  Active session: valid
  Final receipts: 2 (2 valid, 0 corrupt)
  Incomplete artifacts: 0
  Unknown entries: 0
Deletion scope
  all recognized Receipt active, run, evidence, staging, and temporary data
Delete exactly this Receipt-owned data? [y/N]:
```

`--all` selects the same scope explicitly. `--yes` skips the prompt only after the
same scope summary is printed.

`--quiet` keeps stdout to the final cleanup status while the mandatory scope uses
stderr. `--verbose` lists every selected Receipt-owned path. `--json` emits one
`receipt-cli-output-v1` result on stdout and keeps the exact scope on stderr.

The empty `.receipt/`, `runs/`, `evidence/`, and `.staging/` directories plus
`.receipt/start.lock` remain as the operational shell. Repository files are never
selected.

## Exact selectors

Selectors are mutually exclusive:

- `--active-only` selects `active.json` and its evidence directory only when the
  active session validates enough to bind that directory. A corrupt active file
  can still be removed, but unassociated evidence is retained as an inspectable
  orphan until an all-data clean.
- `--run <run-id>` selects only `.receipt/runs/<run-id>.json` and
  `.receipt/evidence/<run-id>/`. The strict run-ID grammar prevents traversal.
- `--all` explicitly selects the default all-recognised-data scope.

An exact run clean can remove a corrupt receipt because target selection comes from
the validated CLI run ID and fixed layout, not paths in the corrupt JSON.

## Confirmation and race handling

Clean performs a read-only inventory and renders a complete plan before asking.
After confirmation it acquires the repository mutation lock, rescans, and requires
the plan to be unchanged. Each file/directory is then rechecked for path, type, and
filesystem identity immediately before removal.

Cancellation exits 2 and writes no clean marker. An empty selected scope exits 0.
A completed clean exits 0. Unsafe storage, invalid usage, concurrency, changed
targets, or deletion errors exit 2.

## Unknown and unsafe entries

All-data clean refuses before deletion when its scope contains an unknown name or
type. Targeted clean may proceed while clearly reporting an unknown entry elsewhere,
because that entry is outside the printed target and is left untouched.

Unknown files are never silently deleted. A symlink or junction anywhere that must
be inspected for the selected scope causes an error. Clean uses explicit single-file
and empty-directory operations; it does not recursively follow a tree.

## Recovery

Clean writes `.receipt/clean.incomplete.json` before its first deletion. It deletes
active/final JSON before associated evidence so interruption cannot leave an
apparently valid record referring to partially removed evidence.

If deletion is interrupted, including by a Windows locked file, the marker remains.
Run clean again after resolving the lock:

```console
receipt clean --all
```

The retry reports the incomplete marker and recomputes the current deletion plan.
It does not trust or replay paths stored in the marker.

## What clean does not do

Clean does not:

- edit `.gitignore`;
- remove repository files;
- repair or rewrite receipts;
- prune automatically by retention, age, or size;
- force-unlock another Receipt process; or
- delete unknown local data.
