# Greenwashing-failure example

This working fixture demonstrates why a green command result is not enough. The
external change removes the only `assert` from a failing test. Python then exits
successfully, but Receipt produces a blocking, evidence-backed failure.

Run the automated real-Git reproduction:

```console
uv run --no-sync python -m scripts.run_examples --scenario test-greenwashing
```

The exact lifecycle is:

```console
receipt start \
  --claim "Fix behavior without weakening its test" \
  --check python \
  --check-arg=tests/test_behavior.py \
  --before fail \
  --after pass \
  --tests-may-change \
  --yes

python -B apply_change.py
receipt verify --yes
receipt show
receipt clean --all --yes
```

`--tests-may-change` disables the broader protected-test rule so this fixture
isolates `removed-assertion-like-calls`. Verification exits 1 with `FAIL` even
though the stored command exits 0.

[`expected-output.txt`](expected-output.txt) was captured from a real execution and
contains the exact stable finding ID and repository-relative test path. Receipt
uses a conservative text heuristic; it does not claim to understand intent or
catch every possible test weakening.

