# Deterministic Policies

Status: implemented in Milestone 4

Receipt evaluates policies from the canonical base-commit-to-working-tree diff,
the sorted changed-file manifest, and safely captured untracked text. Policy
evaluation never runs an LLM, executes repository configuration, or infers intent.

## Result contract

Every evaluation records one stable `PolicyRuleResult` for each implemented rule:

- stable rule ID;
- whether the rule is blocking;
- internal outcome: `PASS`, `FAIL`, `WARNING`, or `NOT_APPLICABLE`;
- concrete finding count;
- explanation; and
- explicit limitations.

Each `FAIL` or `WARNING` is also a `PolicyFinding` with a repository-relative file
when one exists and one or more typed evidence records. Evidence can identify a
changed file, exact added line, exact removed line, old/new value increase, or
changed-file count.

`PASS` requires no blocking findings and no unknown required evidence. Warnings are
recorded and displayed but do not change a passing command result to `FAIL`.
Missing or malformed required diff evidence fails closed.

## Implemented rules

| Stable ID | Default | Evidence |
| --- | --- | --- |
| `allowed-paths` | Not applicable without patterns; blocking when configured | Every affected path outside the allow list, including both sides of a rename |
| `forbidden-paths` | Not applicable without patterns; blocking when configured | Every affected path and the matching forbidden pattern |
| `maximum-files` | Not applicable without a maximum; blocking when configured | Observed and configured file counts |
| `protected-tests` | Blocking; tests may not change | Classified test path, status/modes, and bounded exact diff lines |
| `protected-ci` | Blocking; CI may not change | Classified CI path, status/modes, and bounded exact diff lines |
| `added-dependencies` | Blocking; dependency files may not change | Classified manifest/lockfile path and bounded exact diff lines |
| `deleted-files` | Blocking | Deleted path and Git status/modes |
| `new-skip-or-xfail` | Blocking | Exact added line in a classified test file |
| `removed-assertion-like-calls` | Blocking | Exact removed assertion-like line in a classified test file |
| `increased-timeout-like-values` | Warning | Exact removed/added assignment lines and numeric values |
| `increased-retry-like-values` | Warning | Exact removed/added assignment lines and numeric values |

The `added-dependencies` ID is stable, but v0.1 deliberately blocks any classified
manifest or lockfile change when dependencies are protected. It does not pretend to
distinguish every semantic dependency addition from metadata or formatting changes.

Protected test/CI/dependency findings retain up to 20 exact changed lines in the
receipt plus the changed-file record. If more lines changed, the finding says how
many remain in immutable `diff.patch`. Heuristic findings retain every matching
line.

## Configuration

CLI flags override `.receipt.toml`, which overrides these safe defaults:

```toml
[scope]
allowed = []
forbidden = []
# max_files has no default

[integrity]
allow_no_change = false
tests_may_change = false
ci_may_change = false
dependencies_may_change = false
block_deleted_files = true
block_new_skips = true
block_removed_assertions = true
block_increased_timeouts = false
block_increased_retries = false
```

Allowing test changes disables only `protected-tests`; skip/xfail and possible
assertion-removal rules remain independent. The same separation applies to path
allow/deny rules.

Corresponding `receipt start` flags are:

```text
--allow-change / --forbid-change / --max-files
--tests-may-change / --no-tests-may-change
--ci-may-change / --no-ci-may-change
--dependencies-may-change / --no-dependencies-may-change
--block-deleted-files / --no-block-deleted-files
--block-new-skips / --no-block-new-skips
--block-removed-assertions / --no-block-removed-assertions
--block-increased-timeouts / --no-block-increased-timeouts
--block-increased-retries / --no-block-increased-retries
```

The timeout/retry `block_*` flags choose severity. Detection still runs when they
are false and emits non-blocking warnings.

`allow_no_change` shares the `[integrity]` table but is a deterministic
baseline-to-verification fingerprint rule, not a text heuristic. It defaults to
false and is controlled by `--allow-no-change` / `--require-change`.

## File classification

Classification is recorded in active state and final receipts. Matching uses
case-sensitive `fnmatch`-style globs over normalised repository-relative `/` paths,
not Git pathspec syntax.

The repository-agnostic defaults cover common conventions:

- tests: `tests/`, `test/`, `spec/`, nested equivalents, Python `test_*`/`*_test`,
  and JavaScript/TypeScript `.test.*`/`.spec.*` names;
- CI: GitHub Actions, GitLab CI, CircleCI, Buildkite, Azure Pipelines, Jenkins,
  Bitbucket Pipelines, Travis CI, and AppVeyor conventional paths;
- manifests: common Python, Node, Rust, Go, Ruby, Maven, Gradle, Composer, and
  .NET manifest names; and
- lockfiles: common Python, Node, Rust, Go, Ruby, and Composer lockfile names.

Replace any category through `.receipt.toml`:

```toml
[classification]
test_files = ["quality/**", "**/*.check.py"]
ci_files = ["automation/**"]
dependency_manifests = ["deps/manifests/**"]
dependency_lockfiles = ["deps/locks/**"]
```

An explicit empty array disables that classifier. Repeated CLI flags
`--test-file`, `--ci-file`, `--dependency-manifest`, and
`--dependency-lockfile` replace their respective defaults.

## Presentation and JSON

`receipt verify` and `receipt show` include an Integrity section with failed,
warning, passed, and not-applicable rule counts. Concrete findings show their stable
ID, severity, file, and bounded neutralised evidence. `--verbose` expands all
summary limits while remaining bounded; `--json` preserves the complete
schema-valid typed records.

The immutable receipt hash binds the full policy configuration, classifiers,
results, findings, limitations, and evidence. Later freshness checks never mutate
those original records.

## Boundaries

These rules establish only that specific text/path patterns were or were not
observed in the recorded diff. They do not establish intent, quality, security, or
semantic correctness. See [Anti-greenwashing checks](ANTI_GREENWASHING.md) for
known catches and misses.
