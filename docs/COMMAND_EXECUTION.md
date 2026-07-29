# Controlled Command Execution

Status: implemented for `receipt start` and `receipt verify` through Milestone 5

Receipt executes one user-declared check at baseline and verification. It does not
discover a test command, launch an agent, or provide a sandbox. This document
defines the execution and publication rules implemented by `src/receipt/checks.py`,
`src/receipt/commands.py`, and `src/receipt/storage.py`.

## Declaration and precedence

One resolved `StartRequest` contains:

- the exact claim;
- one `CommandSpec`;
- `before` and `after` expectations; and
- the resolved `allow_no_change` decision; and
- the scope and integrity settings that later verification will evaluate.

Values are resolved in this order:

1. command-line flags;
2. `.receipt.toml`; and
3. safe defaults.

The safe defaults are `before = "fail"`, `after = "pass"`, a required repository
change (`allow_no_change = false`), a 120-second timeout, protected
tests/CI/dependency settings, deletion/skip/assertion blocking, and non-blocking
timeout/retry warnings. A claim and command are always required; Receipt never
infers either from repository contents. Configuration is strict, UTF-8, bounded to
256 KiB, and must be a regular file rather than a symlink, junction, or other
reparse point. Version 0.1 rejects more than one configured check.

## Exact preview and approval

Receipt displays the declaration before the first process starts, even when
`--yes` is used. Direct mode is rendered as a JSON argument array so argument
boundaries remain unambiguous. Explicit shell mode renders the exact shell text and
the resolved platform shell executable. Both previews include the repository-root
working directory, timeout, before/after expectations, and `Sandboxed: NO`.

Without `--yes`, execution requires an interactive confirmation. Declining records
no command result. `--yes` is explicit non-interactive approval; it does not hide or
rewrite the preview.

## Execution modes

Direct argument-vector mode is the default:

```console
receipt start \
  --claim "Fix auth" \
  --before fail \
  --after pass \
  -- pytest tests/test_auth.py
```

Typer's variadic command argument collects the tokens after `--` without manually
parsing `sys.argv`. Each token becomes exactly one element in `argv`, in the order
supplied. Receipt options before the delimiter retain normal strict parsing, so an
unknown option still fails. Direct mode invokes `subprocess.Popen` with
`shell=False`; shell metacharacters in an argument remain literal data.

The earlier interface remains compatible:

```console
receipt start \
  --claim "Fix auth" \
  --check pytest \
  --check-arg tests/test_auth.py \
  --before fail \
  --after pass
```

Each repeated `--check-arg` is one exact `argv` element. The delimiter form,
`--check`/`--check-arg`, and `--shell-check` cannot be combined. A CLI command
overrides `[[checks]].command` from `.receipt.toml`.

Shell syntax is accepted only through the mutually exclusive `--shell-check` flag:

```console
receipt start \
  --claim "Run explicit pipeline" \
  --shell-check "tool --list | matcher expected" \
  --before pass
```

That mode is labelled `explicit-shell`, stores the exact shell text, and invokes a
trusted platform shell resolved independently of repository content or `PATH`.
Receipt does not infer shell mode.

Configured commands use the direct argument-array form. An explicit shell command
must come from the CLI, where its shell semantics are visible at invocation time.

## Expectations

The portable expectation syntax is:

| Declaration | Required completed result |
| --- | --- |
| `pass` | exit code 0 |
| `fail` | any non-zero exit code |
| `exit:<n>` | exactly exit code `n` |

A timeout, cancellation, or launch failure never satisfies any expectation,
including `fail`. Those are typed execution outcomes rather than fabricated process
exit results.

## Process lifecycle

The check runs with the resolved Git repository root as its working directory and
closed stdin. Receipt inherits the invoking process environment so ordinary local
tools continue to work, but it does not enumerate, print, or serialise environment
values. A command can itself print sensitive values; exact output evidence is not
redacted.

The exact preview is mandatory even with `--quiet`, `--json`, or `--yes`. Quiet and
JSON modes send it to stderr so stdout remains minimal or one parseable output
envelope. `--verbose` renders bounded stdout/stderr previews after execution;
default and quiet output leave complete bytes in evidence without echoing them.

On Linux and macOS, Receipt starts a new process session and terminates its process
group on timeout or cancellation. On Windows, the process is created suspended,
assigned to a Job Object configured to kill members when closed, and then resumed.
This prevents a fast child from escaping between process creation and Job
assignment. If Job assignment is unavailable, Receipt falls back to the trusted
system `taskkill.exe` with tree termination. Normal completion also closes or
terminates remaining descendants so inherited output pipes cannot keep the run
alive.

The timeout is measured with a monotonic clock. Ctrl+C during the wait is recorded
as `cancelled`; timeout is recorded as `timed-out`. In both cases, Receipt terminates
the process tree before finalising output evidence.

## Output evidence

stdout and stderr are read concurrently and written to separate binary files:

```text
.receipt/evidence/<run-id>/baseline.stdout.txt
.receipt/evidence/<run-id>/baseline.stderr.txt
```

The files preserve exact bytes. Each `OutputEvidence` record contains its
repository-relative path, byte count, SHA-256, and whether the terminal view was
truncated. By default only the first 8 KiB of each stream is retained for terminal
rendering; `--output-bytes` or `[limits].terminal_output_bytes` changes that bounded
preview limit. The full files remain local. ANSI CSI/OSC sequences, terminal
controls, and Unicode format controls are neutralised in the terminal view without
altering evidence.

Before active state is published, Receipt reopens both committed files and verifies
their sizes and hashes. Verification reuses the same runner for the exact stored
command and writes separate `verification.stdout.txt` and
`verification.stderr.txt` files. Final runs copy baseline output so each receipt
has a self-contained six-file evidence directory.

## Repository-state binding

`start` captures a complete `working-tree-v1` snapshot before preview and captures
it again immediately before execution. Any change while the user considers the
prompt fails closed.

After process termination and evidence publication, Receipt captures the tree a
third time. A persistent staged, unstaged, or untracked change made during the check
prevents active-session publication. Receipt-owned untracked `.receipt/` paths are
excluded from the Git snapshot so writing evidence does not invalidate its own
baseline. Tracked `.receipt/` content remains ordinary Git evidence.

This bracketing detects persistent repository changes; it is not a sandbox or a
filesystem event recorder and cannot prove that a command never made and reverted a
transient change.

## Atomic local publication

Receipt's own writes stay below `.receipt/`. Internal `.staging/` and `start.lock`
paths support atomicity and cross-process exclusion.

For one attempted run:

1. output is written with exclusive creation into a run-specific staging directory;
2. complete staging evidence is atomically renamed to
   `.receipt/evidence/<run-id>/`;
3. evidence size and SHA-256 are recomputed;
4. the baseline expectation and repository-state checks must succeed; and
5. a fully validated `active-v1` payload is flushed and atomically moved to
   `.receipt/active.json` as the last step.

A serialised active payload larger than 2 MiB fails before replacement, preserving
any existing active session.

A launch failure, timeout, cancellation, expectation mismatch, or repository change
does not create a new active session. When a process was attempted successfully
enough to produce output files, those full files remain under the run evidence
directory for diagnosis.

Concurrent `start`, `verify`, or `clean` mutations fail through one non-blocking
repository-local OS lock. PID/time metadata is diagnostic; lock availability is
authoritative and stale metadata is recovered only after acquiring the OS lock.
Existing active state is never replaced by default. With `--replace`, the user sees
the existing run and confirms replacement unless `--yes` was supplied; the previous
active JSON stays in place unless the new baseline succeeds.

Receipt warns when `.receipt/active.json` is not covered by Git ignore rules. It
does not edit `.gitignore`.

## Verification through Milestone 5

`receipt verify` validates active state and its evidence before previewing the exact
stored command. There is no verification command override. Without `--yes`, it
requires a fresh confirmation even when `start` was previously approved.

Git state and the canonical change manifest are captured before execution and
captured again afterward. A persistent state change caused by the check retains
diagnostic evidence but prevents final receipt publication. Stable executions
compare the pre-execution verification fingerprint with the baseline fingerprint
captured by `start`. Equality produces `FAIL` unless the active session records
`allow_no_change = true`. The command still runs and all configured expectations
and policies still apply, so the final receipt records the complete result.

`PASS` requires a detected repository change or stored no-change override, the
stored `after` expectation, and all implemented policies. Mismatches produce
`FAIL`, while timeout, cancellation, launch failure, or invalid evidence produces
`ERROR`.

Milestone 4 evaluates the canonical patch and changed-file manifest before command
execution and binds all results into the final receipt. A check still runs even
when a deterministic policy finding already exists, so the receipt records both
the exact command result and the policy evidence. Blocking findings produce
`FAIL`; warning-only findings permit `PASS`. Malformed required diff evidence
fails closed.

Cleanup does not execute commands. `receipt start` itself still emits only baseline
status, not a final receipt verdict.
