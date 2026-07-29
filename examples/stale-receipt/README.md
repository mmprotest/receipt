# Stale-receipt example

This working fixture creates a valid `PASS` receipt, checks that it is `CURRENT`,
changes one byte, and confirms `STALE` with exit code 3.

Run the automated real-Git reproduction:

```console
uv run --no-sync python -m scripts.run_examples --scenario stale-receipt
```

The exact lifecycle is:

```console
receipt start \
  --claim "Record a valid state change" \
  --check python \
  --check-arg=check.py \
  --before pass \
  --after pass \
  --yes

python -B apply_change.py
receipt verify --yes
receipt show
python -B alter_one_byte.py
receipt show
receipt clean --all --yes
```

`apply_change.py` creates the state that is verified. `alter_one_byte.py` changes
`verified` to `verifieD` afterwards. The immutable receipt is not edited; freshness
is recalculated from the current Git tree.

[`expected-output.txt`](expected-output.txt) was captured from a real execution and
is compared byte-for-byte by integration tests.

