# Git State and Working-Tree Fingerprint v1

Status: implemented in Milestone 1

This document defines Receipt's read-only Git layer. It captures the exact Git
working state needed by later evidence milestones without running a declared check,
writing `.receipt/`, or issuing a receipt verdict.

## Public Python API

```python
from receipt.git_state import discover_repository, inspect_working_tree
from receipt.hashing import fingerprint_working_tree

identity = discover_repository("path/inside/repository")
snapshot = inspect_working_tree(identity.repository_root)
fingerprint = fingerprint_working_tree(snapshot)
```

`discover_repository` resolves a nested path to its containing worktree and returns
the local root, HEAD object ID, branch name, and detached-HEAD state.
`inspect_working_tree` returns typed status records, canonical staged and unstaged
patches, safe untracked-file records, a changed-file manifest, and line/file
statistics. `fingerprint_working_tree` produces the `working-tree-v1` canonical JSON
and SHA-256.

The absolute `repository_root` exists only in the runtime identity model. It is
excluded from canonical JSON and the fingerprint.

## Capture inputs

Each stable capture binds:

- the exact HEAD commit object ID;
- NUL-delimited porcelain-v2 records for staged, unstaged, unmerged, and untracked
  paths;
- explicit staged rename and copy detection;
- canonical staged and unstaged binary-capable patches;
- status, old path, object IDs, modes, rename/copy score, and submodule metadata;
- every non-ignored untracked regular file's exact byte SHA-256 and byte length;
- every untracked symlink's link-target bytes, without reading its target; and
- combined changed-file and line statistics against HEAD.

Receipt asks Git for stable machine formats, disables colour, fixes diff prefixes,
context, algorithm, rename/copy thresholds, and ordering, and uses NUL-delimited
paths. It never parses colourised human-facing status output.

One capture is immediately repeated. A difference in repository identity, Git
records, patch bytes, untracked bytes, statistics, or configured filter-driver names
raises `ConcurrentRepositoryChangeError`; a mixed-time snapshot is not returned.

## Canonical fingerprint

The canonical payload is compact UTF-8 JSON with sorted object keys, no
insignificant whitespace, and the following top-level shape:

```json
{
  "base_sha": "<HEAD object ID>",
  "schema_version": "working-tree-v1",
  "staged_diff": {
    "byte_count": 0,
    "sha256": "<exact patch SHA-256>"
  },
  "statuses": [],
  "unstaged_diff": {
    "byte_count": 0,
    "sha256": "<exact patch SHA-256>"
  },
  "untracked_files": []
}
```

Status entries bind the repository-relative path and previous path; staged and
worktree status; submodule state; HEAD, index, and worktree modes; HEAD and index
object IDs; rename/copy score; and unmerged stage metadata. Untracked entries bind
path, entry kind, mode, byte length, and exact content or link-target SHA-256.

Before hashing, Receipt validates the patch byte counts and digests, path safety,
record uniqueness, and the one-to-one relationship between untracked status entries
and content records. Unknown or inconsistent required evidence raises a typed error.

The payload deliberately excludes:

- absolute paths;
- branch names and detached-HEAD presentation;
- clocks and timestamps;
- hostnames and usernames;
- environment values;
- filesystem enumeration order; and
- derived display statistics.

The checked-in `tests/fixtures/fingerprint-v1.json` freezes canonical bytes and the
expected digest. Identical input state therefore produces identical output, while a
one-byte staged, unstaged, or untracked change changes a bound digest.

## Path and content safety

Git paths are normalised to repository-relative `/` form. Empty components,
absolute paths, drive-qualified paths, backslashes, `.` and `..` components, NULs,
and invalid UTF-8 fail closed.

Untracked content is opened from the resolved repository root. Receipt uses
`lstat` on every path component and rejects a symlink, Windows junction, or other
reparse point in an ancestor. A final symlink is represented by the bytes returned
by `readlink`; its target is never followed. A final junction, device, socket, FIFO,
or other unsupported entry is rejected. Regular files are checked before, during,
and after reading so replacement or concurrent mutation does not silently pass.

The default maximum is 16 MiB per untracked entry and 64 MiB in total. Callers may
set stricter non-negative limits. Oversized or unreadable evidence raises an
explicit error; Receipt never substitutes a path-only record or silently omits it.

Text line counts use LF as the logical separator, so LF and CRLF files report the
same number of lines while retaining different exact byte hashes. Files containing
a NUL in the bounded sniff window are reported as binary and do not invent line
counts.

## Git command safety

All Git calls use an exact argument vector with `shell=False`, closed stdin,
separate captured output, and a timeout. Optional Git locks, pagers, colour,
interactive prompts, replace objects, filesystem monitors, user-wide attributes,
and user-wide excludes are disabled for inspection. Inherited `GIT_DIR`,
`GIT_WORK_TREE`, alternate index/object paths, pathspec modes, and command-scoped
configuration are removed before invocation.

Repository configuration may declare clean, smudge, or long-running process
filters. Receipt first reads filter key names only, then overrides every named
driver with empty commands and `required=false` for all status and diff operations.
External diff drivers and text conversion are also disabled. A filter name that
cannot be represented safely fails closed. Inspection therefore does not execute
commands obtained from repository configuration and does not claim to sandbox Git.
Repositories that depend on filters such as Git LFS may consequently appear as raw,
unfiltered working-tree changes; M1 prefers explicit evidence or failure over
executing an unapproved repository command.

Dirty nested submodule files cannot be represented exactly by the parent
repository's status marker, so they raise `UnsupportedSubmoduleStateError`.
Submodule commit changes remain representable through the gitlink patch and object
metadata.

## Statistics

The changed-file manifest aggregates staged, unstaged, and untracked records by
normalised final path. A staged deletion followed by an untracked replacement at
the same path is represented as one modified path without dropping either side of
the evidence.

Text additions/deletions come from one combined binary-aware `git diff HEAD
--numstat`. Exact untracked text line counts are added to the totals. Binary files
are counted separately. The statistics also report staged, unstaged, untracked,
deleted, renamed, copied, and mode-changed file counts.

Ignored paths are outside Git's reported untracked set and are not fingerprinted.
Receipt also excludes its own *untracked* `.receipt/` status entries explicitly so
evidence storage cannot invalidate the state it is recording when the user has not
yet added an ignore rule. A tracked `.receipt/` path remains ordinary staged or
unstaged Git evidence and is never hidden.

## Typed failures

The Git layer distinguishes executable discovery, paths outside a repository,
unborn HEAD, Git process failure/timeout, malformed plumbing output, unsafe paths or
configuration, oversized/unreadable/unsupported untracked entries, dirty submodule
content, inconsistent fingerprint inputs, and concurrent repository mutation.

Unknown required evidence never produces a partial fingerprint.

## Base-to-working-tree change capture

Milestone 3 adds a second stable capture used only by verification. It compares the
stored baseline commit with the current working tree using canonical patch,
name-status, raw mode, and binary-aware numstat output. Two identical output sets
are bracketed by identical full snapshots; disagreement fails as a concurrent
repository change. Untracked content is appended as a canonical hash manifest.

This captures committed changes after `start` as well as staged, unstaged, and
untracked content. The baseline fingerprint separately binds any dirty state already
present at `start`; the base-to-tree manifest conservatively keeps those paths in
scope because M2 did not retain a complete baseline content copy.

## Milestone boundary

The Git layer remains internal and does not expose a fifth CLI command. Milestone 3
uses it for baseline capture, final change evidence, and live freshness. See
[controlled command execution](COMMAND_EXECUTION.md).
