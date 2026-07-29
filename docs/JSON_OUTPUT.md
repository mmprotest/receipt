# Stable JSON output

Every primary command supports `--json` and emits exactly one JSON document on
stdout. The public schema is
[`schemas/cli-output-v1.schema.json`](../schemas/cli-output-v1.schema.json), generated
from the strict Pydantic `CliOutputEnvelope` model.

## Envelope

```json
{
  "schema_version": "receipt-cli-output-v1",
  "tool_version": "0.1.0",
  "command": "show",
  "status": "CURRENT",
  "ok": true,
  "exit_code": 0,
  "data": {
    "kind": "show"
  },
  "diagnostics": [],
  "notices": []
}
```

The real `data` object contains the complete command payload:

- `start`: run ID, exact claim, baseline result and fingerprint,
  `allow_no_change`, active path, evidence directory, and next action;
- `verify`: run ID, verdict, observed result, receipt path/hash,
  `allow_no_change`, `repository_change_detected`, change counts, policy counts,
  and next action;
- `show`: freshness, state-check flag, stored verdict/hash, and the complete
  schema-valid `receipt-v1` object;
- `clean`: exact scope, selected run, deletion counts/bytes, and whether the scope
  was already empty.

`data.kind` is the discriminator. Error envelopes may have `data: null` when no
valid result exists. A non-zero `exit_code` always includes at least one diagnostic.
`ok` is true exactly when `exit_code` is zero.

Before Milestone 6, `show --json` emitted raw `receipt-v1`. It now emits the stable
CLI envelope; the receipt is at `data.receipt`.

## Stdout and stderr

JSON stdout has no previews, warnings, progress text, prompts, or ANSI sequences.
Mandatory pre-execution command previews and cleanup scopes use stderr. Interactive
confirmation prompts also use stderr. Notices that matter to automation are copied
into the envelope's `notices` array.

Callers should parse stdout even for process exit 1, 2, or 3:

```python
import json
import subprocess

completed = subprocess.run(
    ["receipt", "show", "--json"],
    check=False,
    capture_output=True,
    text=True,
)
payload = json.loads(completed.stdout)
if payload["exit_code"] == 3:
    print("Receipt is stale")
```

For non-interactive mutation, pass `--yes`; it suppresses only the confirmation
prompt, never the safety preview.

## Diagnostic IDs

| ID | Meaning |
| --- | --- |
| `not-a-repository` | Invocation is outside a usable Git working tree |
| `dirty-policy-conflict` | Repository state changed during a protected operation |
| `missing-command` | Git or the declared check executable is unavailable |
| `command-timeout` | The check exceeded its declared timeout |
| `cancellation` | The user cancelled or interrupted the operation |
| `baseline-mismatch` | Baseline execution missed `before` |
| `no-repository-change` | Verification state exactly matched the captured baseline and no override was stored |
| `after-mismatch` | Verification execution missed `after` |
| `policy-failure` | One or more blocking deterministic rules failed |
| `stale` | Current state differs from the verified fingerprint |
| `corrupt-state` | Active, receipt, evidence, or storage validation failed |
| `lock-conflict` | Another Receipt mutation holds the repository lock |
| `unsupported-state` | Required local state cannot be represented safely |
| `internal-error` | An unexpected implementation error was contained |
| `invalid-usage` | Runtime flags or configuration are inconsistent |
| `active-session-exists` | Start would replace active state without permission |
| `missing-active-session` | Verify has no active session |

Each diagnostic has `severity`, a safe message, an actionable `action`, and bounded
primitive `details`. Unexpected exception text is not exposed.

## Compatibility

Consumers must branch on `schema_version` before interpreting fields. Fields inside
`receipt-cli-output-v1` are frozen by strict golden tests and checked-in JSON Schema.
A future incompatible shape requires a new schema version; it will not silently
reuse `receipt-cli-output-v1`.

Machine JSON preserves evidence data as JSON, including user claims and paths.
Terminal control neutralisation applies to human renderings. Consumers must still
treat all repository-derived strings as untrusted data.
