# ADR 0002: No Agent Integration in Core

- Status: Accepted
- Date: 2026-07-28

## Context

Software changes may come from Claude Code, Codex, Cursor, Copilot, Aider, OpenCode,
scripts, editors, or humans. Integrating their orchestration protocols would expand
Receipt into an agent runner, couple evidence to vendor-specific lifecycles, and
blur the distinction between producing a change and independently recording narrow
facts about it.

## Decision

Receipt's core has no coding-agent integration. It does not launch, supervise,
message, select, or configure an agent. The workflow boundary is deliberately
manual:

1. `receipt start`;
2. any external actor changes the working tree;
3. `receipt verify`; and
4. `receipt show` or `receipt clean`.

There is no plugin interface or hidden agent adapter in v0.1. An external tool may
invoke the public CLI as an ordinary process, but Receipt neither knows nor records
which actor made the change.

## Consequences

- Evidence has the same meaning regardless of who or what edited the code.
- Receipt remains small, local, and auditable.
- Agent orchestration features, progress reporting, worktree management, and
  vendor-specific metadata are unavailable.
- Future integrations, if ever considered, must stay outside the core and may not
  weaken state binding, local privacy, or the four-command v0.1 surface.

