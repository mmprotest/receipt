# Release process

This document prepares v0.1 publication; it does not authorize or perform it.

## Distribution identity

- Repository/product: `receipt`
- Import package: `receipt`
- Console command: `receipt`
- PyPI distribution: `receipt-evidence`
- Single-source version: `src/receipt/__init__.py`

PyPI's authoritative JSON endpoint returned an existing unrelated
`receipt` 0.4.0 project on 2026-07-29. The alternatives `receipt-evidence`,
`state-bound-receipt`, and `receipt-cli` returned 404. The clearest available name,
`receipt-evidence`, was selected. A 404 is not a reservation; recheck immediately
before the first publish.

## Preflight

From a clean checkout:

```console
uv sync --locked --all-groups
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

Run a clean install in a separate environment and execute the complete lifecycle:

```console
uv run --no-sync python -m scripts.clean_install_smoke \
  --dist dist \
  --workspace .release-smoke/local \
  --uv uv \
  --python 3.11
```

That installs the wheel, confirms all three schemas, runs start/fix/verify/current/
one-byte-stale/clean, uninstalls `receipt-evidence`, and confirms `import receipt`
fails afterwards.

## Version and tag

Update only `src/receipt/__init__.py`, then regenerate the lock and check metadata.
For v0.1.0, the only valid release tag is `v0.1.0`:

```console
uv run --no-sync python -m scripts.check_release_tag --tag v0.1.0
```

Tags are immutable. Do not move or reuse a published version.

## GitHub automation

Pushing `v0.1.0` triggers a release build only. It verifies tag/version agreement,
schemas, snapshots, archive contents, metadata, hashes, and packaged schemas, then
uploads a workflow artefact. It does not publish to PyPI or create a GitHub release.

Publishing requires all of:

1. configure a PyPI pending trusted publisher for distribution
   `receipt-evidence`, repository `mmprotest/receipt`, workflow
   `release.yml`, and environment `pypi`;
2. protect the GitHub `pypi` environment with reviewer approval;
3. select the exact `v0.1.0` tag in the manual workflow-dispatch UI;
4. set `publish=true`; and
5. approve the protected environment.

The publish job receives only `id-token: write` and uses PyPI OpenID Connect. No
password or API token belongs in repository settings or files.

If `receipt-evidence` becomes unavailable before publication, stop. Choose and
document a new clear distribution name, regenerate the lock and artefacts, and
rerun every release check. Never publish as the unrelated `receipt`.

## After publication

- Verify the project page, metadata, licence, files, hashes, and Python requirement.
- Test `uvx --from receipt-evidence receipt --version`.
- Test `pipx install receipt-evidence` in a clean environment where available.
- Create GitHub release notes from `docs/releases/V0.1.0.md` only after package
  verification.
- If a serious problem is found, do not overwrite the version; yank it with a
  concrete reason and prepare a new patch release.

Package signing and provenance signing are intentionally outside v0.1.

