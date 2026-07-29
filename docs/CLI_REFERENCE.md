# Receipt CLI reference

Receipt has exactly four primary commands: `start`, `verify`, `show`, and `clean`.
`receipt --version` and help flags are supporting options, not additional product
commands.

## Output modes

| Mode | Commands | Stdout | Stderr |
| --- | --- | --- | --- |
| Default | all | Compact human result | Warnings and prompts |
| `--quiet` | all | Final status only | Required safety preview and prompts |
| `--verbose` | all | Bounded output and extra evidence detail | Warnings and prompts |
| `--json` | all | One `receipt-cli-output-v1` document | Required safety preview and prompts |
| `--markdown` | `show` | Markdown receipt summary | Warnings |

`--quiet` and `--verbose` are mutually exclusive. `show --json` and
`show --markdown` are mutually exclusive. `show --quiet --markdown` is rejected.
JSON already includes complete structured data, so `--verbose` does not change its
shape.

Safety does not disappear in compact modes. `start` and `verify` display the exact
command before execution. `clean` displays the exact deletion scope. In quiet and
JSON modes those previews move to stderr so stdout stays minimal or parseable.

Rich styling is used only on a compatible interactive terminal. Output is plain
when `NO_COLOR` is present, `CI` is present, `TERM=dumb`, or the stream is not a
TTY.

## `receipt start`

Starts one active session after its baseline check meets the declared expectation.
It writes only below `.receipt/`.

Required from CLI or `.receipt.toml`:

- `--claim <text>`;
- one exact direct command after `--`, one direct `--check <executable>` with
  repeated `--check-arg <argument>`, one explicit `--shell-check <text>`, or one
  configured command.

The recommended direct form is:

```console
receipt start \
  --claim "Fix auth" \
  --before fail \
  --after pass \
  -- pytest tests/test_auth.py
```

Everything after `--` is one exact argument vector. Arguments beginning with `-`,
paths containing spaces, Unicode, and shell metacharacters remain ordinary
arguments. This form, `--check`/`--check-arg`, and `--shell-check` are mutually
exclusive as CLI sources. Either CLI direct form overrides a configured command;
conflicting CLI forms are usage errors.

Check controls:

- `--before pass|fail|exit:<n>`;
- `--after pass|fail|exit:<n>`;
- `--timeout <seconds>`;
- `--allow-no-change` / `--require-change`;
- `--yes`;
- `--replace`.

Scope and integrity controls:

- repeated `--allow-change <glob>` and `--forbid-change <glob>`;
- `--max-files <count>`;
- `--tests-may-change` / `--no-tests-may-change`;
- `--ci-may-change` / `--no-ci-may-change`;
- `--dependencies-may-change` / `--no-dependencies-may-change`;
- each supported `--block-*` / `--no-block-*` integrity toggle;
- repeated test, CI, dependency-manifest, and dependency-lockfile classifier flags.

Resource controls:

- `--output-bytes`;
- `--untracked-file`;
- `--untracked-sum`;
- `--evidence-limit`;
- `--run-warning`.

Presentation controls are `--quiet`, `--verbose`, and `--json`.

Direct mode never invokes a shell. Explicit shell mode uses the trusted platform
shell: `cmd.exe` on Windows and `/bin/sh` on POSIX. Receipt records the exact mode
and shell executable. It does not claim sandboxing.

`--allow-no-change` stores an exception to the default repository-change
requirement. `--require-change` explicitly restores the safe default and is useful
when `.receipt.toml` allows no-change verification.

## `receipt verify`

Validates the active session, evaluates the current Git change and policies, then
executes the exact stored command. It has no command replacement option.

By default, the verification `working-tree-v1` fingerprint must differ from the
fingerprint captured by `start`. Equality produces `FAIL` and exit 1 even when the
stored command passes. A session created with `--allow-no-change` may proceed when
the fingerprints are equal; terminal and JSON output disclose the override and do
not claim a repository change occurred.

Options:

- `--yes`;
- `--quiet`;
- `--verbose`;
- `--json`.

Every publishable attempt gets a new immutable run. The active session remains for
reruns until confirmed cleanup.

## `receipt show`

Validates the latest immutable receipt and all evidence, then checks the current
working-tree fingerprint by default.

Options:

- `--run <run-id>`;
- `--json`;
- `--markdown`;
- `--quiet`;
- `--verbose` / `--compact`;
- `--no-state-check`.

`--no-state-check` is explicitly dangerous. It reports `NOT CHECKED`; it never calls
the receipt current and does not bypass hash or evidence validation.

## `receipt clean`

Plans and confirms deletion of Receipt-owned `.receipt/` data only.

Selectors:

- `--active-only`;
- `--run <run-id>`;
- `--all` (the explicit form of the default).

The selectors are mutually exclusive. Additional options are `--yes`, `--quiet`,
`--verbose`, and `--json`. Verbose mode lists every selected Receipt-owned path.
Unknown entries, redirects, changed targets, and unsafe paths fail closed.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | PASS, CURRENT, successful start/clean, or another successful non-verdict result |
| 1 | No repository change, declared expectation, or blocking policy produced FAIL |
| 2 | ERROR, cancellation, corruption, invalid usage, unsupported state, or lock conflict |
| 3 | STALE |

Typer handles syntax errors detected before a command handler runs. Runtime JSON
errors use the stable diagnostic envelope documented in
[JSON output](JSON_OUTPUT.md).
