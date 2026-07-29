# Changelog

All notable Receipt changes are documented here. Receipt follows semantic
versioning after the initial `0.1.0` release; while the major version is zero,
minor releases may contain compatibility changes documented in advance.

## [Unreleased]

No changes yet.

## [0.1.0] - 2026-07-29

### Added

- Four-command local CLI: `start`, `verify`, `show`, and `clean`.
- Safe direct-argv checks, explicit shell mode, confirmation, timeout,
  cancellation, bounded presentation, and full local evidence.
- Deterministic dirty-working-tree fingerprints covering staged, unstaged,
  untracked, deletion, rename, copy, and mode state.
- Immutable, schema-valid receipts with canonical SHA-256 hashes and freshness
  checks.
- Transparent scope and integrity policies with exact evidence and documented
  heuristic limitations.
- Corruption detection, atomic storage, cross-platform locks, recovery markers,
  and conservative cleanup.
- Stable `receipt-cli-output-v1` JSON envelopes and actionable diagnostic IDs.
- Windows, Linux, and macOS CI matrices for Python 3.11–3.14.
- External 17-scenario adversarial benchmark exposing catches, costs, one false
  positive, and one false negative.
- Working bug-fix, greenwashing-failure, and stale-receipt examples.
- `receipt-evidence` wheel/source packaging with bundled public schemas and the
  `receipt` console command.

### Security

- No account, telemetry, upload, cloud service, LLM, agent orchestration, plugin
  system, or automatic publication.
- Release actions are commit-pinned. Tag pushes build but do not publish.
- Manual PyPI trusted publishing requires an exact version tag, protected
  environment approval, and explicit `publish=true`.

### Known limitations

- A receipt proves narrow recorded facts, not semantic correctness or check
  sufficiency.
- Approved checks are not sandboxed and run with the user's permissions.
- Text-based policy heuristics have known misses and false positives.
- The checked-in benchmark result is based on small purpose-built repositories.

[Unreleased]: https://github.com/mmprotest/receipt/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/mmprotest/receipt/releases/tag/v0.1.0

