# Security Model

Status: implemented through v0.1 controlled execution, immutable receipts,
transparent integrity policies, freshness, storage recovery, locking, cleanup,
and release-package integrity checks.

## Assets

Receipt protects:

- the repository outside `.receipt/` from Receipt's own filesystem writes;
- the integrity and provenance of local evidence;
- repository contents from unintended disclosure;
- the user's process tree from abandoned timed-out checks; and
- terminal users from untrusted control sequences and unbounded output.

The repository, its Git metadata, `.receipt.toml`, symlinks, junctions, file names,
diffs, and check output are all untrusted input.

## Trust boundaries

The user explicitly authorises one check. That command is potentially destructive
and is not sandboxed by Receipt. Git is an external executable whose output must be
parsed defensively. The filesystem can change concurrently. Terminal output can
contain ANSI escapes and arbitrary Unicode. Receipt files may be edited or replaced
outside the tool.

Receipt does not claim to protect against a malicious operating system, compromised
Git executable, or a command the user knowingly approves.

## Command execution requirements

Before the first execution, Receipt displays an unambiguous rendering of the
exact command and requires confirmation unless `--yes` was supplied.

- Direct execution uses an exact argument vector and never `shell=True`.
- Shell execution is available only through an explicit shell mode and records the
  exact shell input.
- The command runs from the recorded repository root.
- stdout and stderr are captured separately to full local evidence files.
- Terminal summaries are size-bounded and have ANSI/control sequences neutralised.
- Timeouts and Ctrl+C terminate the complete child process tree, including on
  Windows, and record timeout/cancellation rather than inventing a result.
- Environment values are not copied into a receipt or diagnostic output.
- Receipt makes no sandboxing claim.

On Windows, command processes start suspended, enter a kill-on-close Job Object, and
only then resume. This prevents a fast descendant from escaping the job-assignment
window. Tree-aware `taskkill.exe` is the fail-closed cleanup fallback when job
assignment is unavailable. POSIX systems use a new process session and process-group
termination.

Milestone 3 verifies the active canonical integrity hash and always executes the
exact stored command. There is no command replacement flag. Manual command,
expectation, claim, or policy tampering fails before execution.

Milestone 4 parses only Receipt's own canonical Git patch representation. Malformed
or missing required tracked sections fail closed. Untracked regular-file bytes are
already bounded and read without following symlinks/junctions; those captured bytes
are reused for line checks rather than reopening paths later. Policy evidence is
treated as untrusted text and neutralised for terminal/Markdown presentation.

## Filesystem requirements

Receipt resolves the Git repository root before accessing evidence and rejects path
traversal. Repository-relative paths are normalised without following a target
outside the root. Symlink content is not followed. Windows junctions and reparse
points receive the same containment treatment.

Only `.receipt/` may be written by Receipt itself. Baseline output first enters an
exclusive, explicitly incomplete run-scoped staging directory and the exact
complete directory is atomically renamed. `active.json` is flushed and atomically
replaced only after the expectation, repository-state checks, and evidence hashes
pass. Receipt never edits `.gitignore`; it warns when `.receipt/` is not ignored.

`clean` inventories and renders an identity-bound deletion plan before confirmation,
rescans under the shared mutation lock, and removes only fixed-layout Receipt
targets. It refuses traversal, symlinks, junctions, changed targets, and unknown
entries in scope. Repository files and unknown `.receipt/` data are never silently
removed. Interrupted deletion leaves a marker; recovery recomputes state instead
of trusting paths in that marker.

Evidence path components and run IDs are validated before joining. A receipt that
references an absolute path, `..`, an unexpected evidence location, or missing
content fails closed.

## Evidence integrity

SHA-256 binds stdout, stderr, canonical diffs, untracked contents, working-tree
fingerprints, and the canonical final receipt. Verification recomputes rather than
trusting stored labels. A commit hash alone is insufficient because dirty and
untracked state is central to the product.

Receipt brackets both baseline and verification execution with repeated complete
Git snapshots. Persistent repository mutation during preview or execution prevents
active or final receipt publication. This does not detect a transient edit that is
fully reverted while a check is still running. Unknown status codes, unreadable
content, and unsupported path types are required-evidence failures.

Milestone 1 additionally disables Git filesystem monitors, external diff commands,
text conversion, pagers, and configured clean/smudge/process filter commands.
Inherited Git directory/index/object overrides are removed. Filter driver names are
read without their command values and then neutralised for status and diff capture;
an unsafe name or dirty nested submodule fails closed. See
[Git state and fingerprinting](GIT_STATE.md).

## Privacy

No account, telemetry, network service, upload, dashboard, API, or database is used.
Receipt does not intentionally collect hostnames, usernames, absolute
repository/working paths, or environment values. Explicit shell mode records the
resolved trusted system-shell path so that invocation evidence is inspectable.
Check output and diffs can nevertheless contain secrets from the repository or
command; `.receipt/` should be treated as sensitive and reviewed before sharing.

## Release supply chain

The public distribution is `receipt-evidence`; it installs the `receipt` command
and import package. The unrelated PyPI distribution `receipt` must never be used
as a substitute.

CI checks source-generated schemas, fixed help snapshots, high-confidence secret
signatures, lint, formatting, strict types, tests, archive paths, package metadata,
wheel `RECORD` hashes, entry points, licence files, and byte-identical packaged
schemas. Clean-install jobs exercise install, the full Receipt lifecycle,
one-byte staleness, cleanup, uninstall, and failed import after uninstall on
Windows, Linux, and macOS.

All third-party GitHub Actions are pinned to immutable commits. Tag pushes build
but do not publish. Publication requires a manual dispatch from an exact version
tag, explicit confirmation, a protected `pypi` environment, and OpenID Connect
trusted publishing. No PyPI token is stored. Package or provenance signing is
outside v0.1.

## Residual risks

- An approved check has the user's normal permissions and may alter files or contact
  the network.
- SHA-256 establishes content identity, not truth, quality, or semantic correctness.
- Deterministic line/path heuristics can miss semantically equivalent policy
  evasions and can flag benign matching edits. Every finding records limitations.
- Local malware or an attacker with write access can delete evidence; tampering is
  detected only when evidence or hashes are subsequently checked.
- Platform-specific process and filesystem behaviour is exercised in CI on Windows,
  Linux, and macOS. Milestone 2 was validated locally on Windows; the other platform
  results depend on CI.
- A process with repository write access can race local storage operations. Receipt
  narrows this with an OS lock, no-follow checks, target identities, and single-file
  deletion, but it is not an adversarial kernel/filesystem sandbox.
