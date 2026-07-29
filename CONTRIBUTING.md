# Contributing to Receipt

Receipt is intentionally small. Contributions should strengthen state-bound
evidence without turning the project into an agent framework, cloud service,
generic reviewer, or workflow engine.

## Before proposing a change

Read:

- `docs/PRODUCT_CONSTITUTION.md`;
- the architecture decisions under `docs/adr/`;
- `docs/SECURITY_MODEL.md`; and
- `docs/RECEIPT_SCHEMA.md` when changing persisted data.

Open an issue before a large behavioral or schema change. A passing check is not
permission to broaden the product boundary.

## Development setup

Requirements are Python 3.11+, Git, and `uv`.

```console
git clone https://github.com/mmprotest/receipt.git
cd receipt
uv sync --locked --all-groups
```

Run release-relevant checks:

```console
uv run --no-sync python -m scripts.sync_schemas
uv run --no-sync python -m scripts.cli_help_snapshots
uv run --no-sync python -m scripts.check_secrets
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy src tests benchmarks scripts
uv run --no-sync pytest
uv build
uv run --no-sync python -m scripts.check_release_artifacts --dist dist
```

Use `scripts.sync_schemas --write` or `scripts.cli_help_snapshots --write` only
when the corresponding intentional public contract changed. Review generated
diffs.

## Testing expectations

- Prefer real temporary Git repositories over mocking Git.
- Cover dirty, staged, unstaged, untracked, Unicode, spaces, and Windows behavior
  when relevant.
- Never weaken, skip, or hide a failing test.
- Add golden data only from real deterministic execution.
- State which supported platforms were actually run locally; do not imply local
  Windows results prove Linux or macOS.

## Pull requests

Keep changes focused. Update user-facing documentation and the changelog when
public behavior changes. Explain security and compatibility implications.

Do not include generated `.receipt/` evidence, secrets, credentials, host paths,
or unrelated formatting churn.

By participating, you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).

