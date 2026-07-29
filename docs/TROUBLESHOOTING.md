# Troubleshooting

Receipt fails closed when it cannot bind or validate required evidence. The
diagnostic ID is the quickest way to identify the next action.

## Installed the wrong project

The distribution name is `receipt-evidence`, while the command and import package
are `receipt`. The PyPI distribution named exactly `receipt` is unrelated.

```console
uv tool uninstall receipt
uv tool install receipt-evidence
receipt --version
```

Before the first public release, install the local wheel as documented in
[Installation](INSTALLATION.md); the release-preparation repository does not imply
that PyPI publication already occurred.

## Repository and Git

`not-a-repository` means the current path is not inside a Git working tree. Run from
the repository or any nested directory. Linked Git worktrees are supported as the
user's repository; Receipt writes that worktree's `.receipt/` and does not manage
worktrees itself.

`unsupported-state` can indicate an unborn HEAD, dirty submodule content, an unsafe
path type, unreadable untracked content, or a configured hashing limit. Commit the
initial revision, make the submodule state representable, remove the unsafe entry,
or adjust the explicit untracked limits.

No upstream branch is required. Detached HEAD is supported and recorded.

## Check launch and quoting

Prefer direct argv mode:

```powershell
receipt start `
  --claim "Fix auth" `
  --before fail `
  --after pass `
  -- pytest "tests/test_auth.py::test_expired token"
```

Everything after `--` is preserved as exact non-shell arguments. The delimiter is
especially useful for values beginning with `-`:

```powershell
receipt start --claim "Check" --before pass -- `
  python -c "raise SystemExit(0)"
```

The compatible `--check` plus repeated `--check-arg=<value>` form remains
available. Do not combine either direct form with `--shell-check`.

`--shell-check` is explicit and dangerous. On Windows it uses trusted `cmd.exe`,
not the parent PowerShell process; on Linux/macOS it uses `/bin/sh`. To execute
PowerShell syntax without shell inference, declare PowerShell itself in direct argv
mode with exact arguments.

`missing-command` means the executable could not be found. Receipt never searches
repository configuration for a replacement.

## Timeout and cancellation

`command-timeout` records the timeout and terminates the full process tree.
`cancellation` records Ctrl+C or a declined confirmation. Timeout and cancellation
never satisfy `fail`.

Full stdout and stderr evidence remains local when capture completed far enough to
publish it. Inspect the diagnostic's evidence directory before retrying. On Windows,
Receipt uses a Job Object with a trusted `taskkill.exe` fallback; on POSIX it uses a
separate process group.

## FAIL versus ERROR

`baseline-mismatch`, `no-repository-change`, `after-mismatch`, and
`policy-failure` are evidence-backed expected failures. They normally exit 1.
Timeout, cancellation, corruption, unsupported state, and internal failure exit 2.

`no-repository-change` means the verification fingerprint exactly matched the
baseline captured by `receipt start`. Make the intended repository change, or
replace the active session with `receipt start --replace --allow-no-change ...`
only when unchanged verification is intentional.

A passing check can still produce `policy-failure`. Review the exact integrity
finding; Receipt does not silently ignore it and does not claim semantic
correctness.

## STALE

`stale` exits 3 because at least one bound Git-state byte or fact changed after
verification. Restore the exact verified state or run `receipt verify` again. The
immutable earlier receipt is never edited.

## Corruption and locks

`corrupt-state` means a schema, canonical hash, evidence hash/size, path, manifest,
or completeness check failed. Receipt never repairs an immutable receipt. Use
`receipt show --run <id>` for a focused diagnostic and `receipt clean` to inspect a
safe removal plan.

`lock-conflict` means another `start`, `verify`, or `clean` owns the OS lock. Wait
for it. Receipt does not force-unlock or kill the recorded PID. Stale metadata is
recovered only when the OS lock is actually available.

## JSON parsing

With `--json`, parse stdout only. Safety previews and prompts are on stderr. A
non-zero process result still has a valid envelope when command handling began:

```powershell
$json = receipt show --json | ConvertFrom-Json
$json.status
$json.diagnostics
```

Typer syntax errors, such as an unknown option, occur before the command handler and
retain Typer's usage output rather than a Receipt JSON envelope.

## ANSI, binary, and large output

Human previews decode invalid UTF-8 with replacement characters and neutralise ANSI
CSI/OSC, control, and bidirectional-format characters. Evidence files keep exact
bytes. The terminal preview is bounded by `terminal_output_bytes`; truncation never
truncates evidence.

Set `NO_COLOR` to disable color explicitly. Non-TTY and CI output is plain
automatically.

## Performance

Run the threshold-free local harness:

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python -m tests.performance.measure_m6 --iterations 3 --untracked-files 500 `
  --workspace .pytest-tmp
```

It measures real Git repositories for a clean fingerprint, modest diff, many
untracked files, and exact 10 MiB output capture. Results vary with Git,
antivirus/indexing, filesystem, disk cache, and sync software; Receipt enforces no
performance threshold.
