# Bug-fix example

This working fixture demonstrates a failing regression becoming `PASS` against the
exact changed tree.

Run the automated real-Git reproduction:

```console
uv run --no-sync python -m scripts.run_examples --scenario bug-fix
```

The runner copies `fixture/` to a temporary repository, commits the baseline, and
executes these commands:

```console
receipt start \
  --claim "Fix expired token refresh" \
  --check python \
  --check-arg=check.py \
  --before fail \
  --after pass \
  --yes

python -B apply_change.py
receipt verify --yes
receipt show
receipt clean --all --yes
```

The check fails while `src/auth_state.txt` contains `refresh-expired`. The external
change replaces it with `refresh-valid`; verification then passes and `show`
reports `CURRENT`.

[`expected-output.txt`](expected-output.txt) was captured from a real execution and
is compared byte-for-byte by integration tests. This narrow check is an example,
not a semantic correctness proof.

