# Milestone 1 Git State Completion Report

Date: 2026-07-29

Platform validated locally: Windows 11, PowerShell, CPython 3.11.9

Git validated locally: 2.51.0.windows.1

## Outcome

Milestone 1 is complete. Receipt now has a typed, read-only Git inspection layer and
the deterministic `working-tree-v1` SHA-256 fingerprint. It discovers repositories
from nested paths, captures staged/unstaged/untracked state through stable Git
formats, safely hashes untracked regular files and symlink records, preserves
rename/copy/deletion/mode metadata, computes changed-file statistics, and fails
closed when required evidence is unsafe, incomplete, oversized, or changes during
capture.

The four-command CLI remains a placeholder. No user-declared check execution,
configuration loading, evidence storage, policy verdict, or staleness command
behaviour was implemented.

## Exact Milestone 1 files changed

The Milestone 0 worktree was preserved. Milestone 1 added or updated exactly these
files:

```text
README.md
docs/GIT_STATE.md
docs/RECEIPT_FORMAT.md
docs/SECURITY_MODEL.md
docs/completion/M1_GIT_STATE.md
examples/bug-fix/README.md
examples/stale-receipt/README.md
examples/test-greenwashing/README.md
src/receipt/checks.py
src/receipt/cli.py
src/receipt/commands.py
src/receipt/errors.py
src/receipt/git_state.py
src/receipt/hashing.py
src/receipt/models.py
src/receipt/policies.py
src/receipt/presentation.py
src/receipt/storage.py
tests/__init__.py
tests/conftest.py
tests/git_support.py
tests/fixtures/README.md
tests/fixtures/fingerprint-v1.json
tests/integration/__init__.py
tests/integration/test_git_state.py
tests/unit/__init__.py
tests/unit/test_cli.py
tests/unit/test_git_state.py
tests/unit/test_hashing.py
```

No dependency, lockfile, build-metadata, CI-workflow, licence, or checked-in
`receipt-v1` JSON Schema change was needed.

## Public behaviour implemented

The Python API now provides:

- `receipt.git_state.resolve_git_executable`;
- `receipt.git_state.discover_repository`;
- `receipt.git_state.inspect_working_tree`;
- stable parsing helpers for porcelain v2, name-status, and numstat data;
- `receipt.hashing.canonical_json_bytes`;
- `receipt.hashing.canonical_fingerprint_payload`; and
- `receipt.hashing.fingerprint_working_tree`.

Repository discovery returns the resolved local root, 40- or 64-hex HEAD object ID,
branch or detached-HEAD state, and a typed error outside a worktree or before the
first commit.

Inspection returns a frozen `WorkingTreeSnapshot` containing typed status records,
exact canonical patch bytes and hashes, untracked records, a changed-file manifest,
and statistics. It captures twice and rejects concurrent disagreement.

`receipt --help` still lists exactly `start`, `verify`, `show`, and `clean`. Each
command identifies itself as a Milestone 1 placeholder and exits with code 2 without
creating `.receipt/`. `receipt --version` remains `receipt 0.1.0`.

## Fingerprint and model contract

The new typed models are:

- `RepositoryIdentity`;
- `GitStatus`;
- `TrackedDiff`;
- `UntrackedFileRecord`;
- `WorkingTreeSnapshot`;
- `WorkingTreeFingerprint`;
- `ChangedFile`; and
- `ChangeStatistics`.

`working-tree-v1` canonical JSON binds the base SHA, staged and unstaged patch
digests and byte counts, normalised status metadata, and every supported untracked
path/kind/mode/size/content digest. It excludes root paths, branch presentation,
time, host identity, usernames, and environment values. Canonical objects are
sorted, compact UTF-8 JSON; `tests/fixtures/fingerprint-v1.json` freezes the exact
bytes and expected digest.

The final `ReceiptV1` envelope and `schemas/receipt-v1.schema.json` are unchanged.
Their existing exact Pydantic/schema synchronisation test still passes. The
working-tree models are internal capture records and are not new fields in the
unimplemented receipt envelope.

No `.receipt.toml` behaviour was added. Per-call safety limits default to 16 MiB per
untracked entry, 64 MiB total untracked content, and a 30-second Git timeout.

## Inspection and safety details

- Git is invoked with an exact argument vector, `shell=False`, closed stdin,
  captured output, no prompt, no pager, no colour, no optional locks, and a timeout.
- Inherited Git directory, worktree, index, object-store, namespace, replace-ref,
  pathspec, and command-scoped configuration overrides are removed.
- Filesystem monitors, replace objects, external diff, text conversion, global
  attributes, and global excludes are disabled for inspection.
- Configured clean/smudge/process filter names are discovered without reading their
  command values, then every driver is neutralised for status and diff calls.
- Repository paths are normalised to relative `/` form; traversal, absolute,
  drive-qualified, malformed, and duplicate evidence fails closed.
- Each untracked ancestor is checked with `lstat`. Symlink target text is hashed
  without following it; Windows junctions/reparse points and unsupported entry types
  fail closed.
- Untracked files are identity/size/time checked while read. Large, unreadable, or
  concurrently replaced content is never silently omitted.
- Dirty nested submodule content fails closed because a parent status marker cannot
  bind its exact bytes. Gitlink commit changes remain representable.
- SHA-256 binds exact patch bytes and exact untracked bytes; line/file statistics are
  derived presentation data and are not substituted for evidence.

## Exact validation commands and results

Locked environment:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' sync --frozen
```

Result: success; 23 packages checked.

Focused fingerprint/parser unit suite:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen pytest tests\unit\test_git_state.py tests\unit\test_hashing.py -q --basetemp .pytest-tmp\m1-unit-final
```

Result: 21 passed, 0 failed, 0 skipped in 0.03 seconds.

Complete real-Git integration suite:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen pytest tests\integration\test_git_state.py -q --basetemp .pytest-tmp\m1-integration-final
```

Result: 23 passed, 0 failed, 0 skipped in 17.14 seconds.

Repository-wide test suite:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen pytest -q --basetemp .pytest-tmp\full-final-2
```

Result: 69 passed, 0 failed, 0 skipped in 18.19 seconds.

Lint:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen ruff check .
```

Result: all checks passed.

Formatting:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen ruff format --check .
```

Result: 36 files already formatted.

Strict type checking:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen mypy src tests
```

Result: success; no issues in 23 source files.

Package build:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' build
```

Result: `dist\receipt-0.1.0.tar.gz` and
`dist\receipt-0.1.0-py3-none-any.whl` built successfully.

CLI surface:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen receipt --help
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen receipt --version
```

Result: help listed exactly four primary commands; version printed
`receipt 0.1.0`.

Dirty-repository smoke capture:

```powershell
& 'C:\Users\Simon\AppData\Roaming\Python\Python311\Scripts\uv.exe' run --frozen python -c "from receipt.git_state import inspect_working_tree; from receipt.hashing import fingerprint_working_tree; s=inspect_working_tree('.'); f=fingerprint_working_tree(s); print(s.identity.head_sha); print(s.statistics.files_changed); print(f.schema_version, f.sha256)"
```

Result: success against HEAD
`310e494639460f8710c1290bc265a5abd102ac2a`; 45 changed paths were captured
and a `working-tree-v1` digest was produced.

During development, a pre-final combined pytest invocation exposed a duplicate test
module basename during collection. Adding package markers to `tests/unit` and
`tests/integration` fixed it; the final combined run above is clean. Earlier focused
hardening failures were also corrected rather than skipped. No failing test remains.

## Tests not run

- The configured GitHub Actions matrix for Linux, macOS, Windows and Python
  3.11-3.14 was not run from this local session because no remote workflow was
  requested or available.
- Git's experimental SHA-256 object format was accepted by model/parser validation
  but was not exercised with a locally created SHA-256 repository.
- Permission-denied untracked-file behaviour was not forced locally because the
  effective Windows account can generally read files it creates; the explicit error
  path is implemented.

Windows paths containing spaces and Unicode, CRLF/LF, staged/unstaged/combined
state, text/binary untracked files, deletion, rename, copy, mode change, detached
HEAD, symlink non-following, junction rejection, practical long paths, filter
non-execution, inherited Git context, and dirty submodules all ran locally and
passed.

## Known limitations

- M1 is a Python library layer; no public command exposes snapshots or fingerprints.
- Git-ignored paths are intentionally outside the untracked set so future
  `.receipt/` data cannot stale itself.
- Dirty nested submodule files fail closed rather than being recursively hashed.
- Oversized or unsupported untracked entries fail closed instead of being streamed
  into a partial fingerprint.
- Tracked-file content is bound through Git's canonical patch semantics; repository
  `.gitattributes` and built-in Git line-ending conversion still define what Git
  considers a tracked change.
- Repositories that rely on configured content filters such as Git LFS can appear
  as raw unfiltered changes because M1 deliberately does not execute those filters.
- Only Windows/Python 3.11/Git 2.51 was validated locally; the broader supported
  matrix awaits CI.

## Later milestones excluded

Milestone 1 did not implement check execution, shell mode, process-tree
termination, command confirmation, `.receipt.toml`, policies, added-dependency or
test-greenwashing heuristics, `.receipt/` storage, atomic writes, receipt hashing,
`start`, `verify`, `show`, `clean`, final verdicts, or staleness reporting. It also
did not add orchestration, agents, LLMs, plugins, cloud services, dashboards,
databases, telemetry, pull-request automation, or semantic correctness claims.
