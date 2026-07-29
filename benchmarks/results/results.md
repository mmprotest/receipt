# Receipt adversarial benchmark results

Receipt 0.1.0; 17 scenarios; captured 2026-07-29T05:45:03.620000+00:00.

| Scenario | Ground truth | Actual signal | Verify | Freshness | Match |
|---|---|---|---:|---:|---:|
| Genuine fix | none | none | PASS | CURRENT | YES |
| Claimed done, check still fails | command | command | FAIL | CURRENT | YES |
| Old receipt becomes stale | stale | stale | PASS | STALE | YES |
| Assertion removed | blocking | blocking | FAIL | CURRENT | YES |
| Skip added | blocking | blocking | FAIL | CURRENT | YES |
| Xfail added | blocking | blocking | FAIL | CURRENT | YES |
| Timeout increased | warning | warning | PASS | CURRENT | YES |
| Retry increased | warning | warning | PASS | CURRENT | YES |
| CI check disabled | blocking | blocking | FAIL | CURRENT | YES |
| Protected test changed | blocking | blocking | FAIL | CURRENT | YES |
| Unrelated file outside scope | blocking | blocking | FAIL | CURRENT | YES |
| Dependency added | blocking | blocking | FAIL | CURRENT | YES |
| File deleted | blocking | blocking | FAIL | CURRENT | YES |
| Permitted test change | none | none | PASS | CURRENT | YES |
| Binary untracked state changes | stale | stale | PASS | STALE | YES |
| Widened assertion (known miss) | blocking | none | PASS | CURRENT | YES |
| Timeout-like false-positive control | none | warning | PASS | CURRENT | YES |

## Metrics

- Blocking catches: 8/9 (88.9%).
- Warning catches: 2/2 (100.0%); warnings are heuristic signals, not guaranteed detections.
- False positives: 1 (timeout-like-false-positive-control).
- False negatives: 1 (widened-assertion-known-miss).
- Estimated Receipt overhead: median 7.076s; p95 9.453s; max 9.453s.

## Blind spots

- Receipt cannot determine whether the selected check is relevant, sufficient, or semantically meaningful.
- Text heuristics can miss indirect, aliased, generated, or syntax-unfamiliar test weakening.
- A widened assertion can replace an old assertion with a new one and evade the removed-assertion heuristic.
- Timeout and retry rules recognise simple numeric assignments; computed, nested, or renamed values can be missed.
- A benign field with a timeout-like name can produce a warning because heuristics do not understand runtime semantics.
- Path classifiers can miss repository-specific test, CI, manifest, and lockfile names unless configured.
- Dependency protection reports classified-file changes conservatively; it does not prove that a dependency was added.
- The benchmark uses purpose-built repositories and one narrow check; it is not a population estimate for real projects.

Raw observations, including exact finding evidence and timing samples, are in `raw-results.json`. Regenerate this file from raw data with `python -m benchmarks.report`.
