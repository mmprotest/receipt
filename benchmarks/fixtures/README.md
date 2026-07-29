# Benchmark fixtures

The fixture repositories are generated from
[`../manifest.json`](../manifest.json) into isolated temporary directories.
Each receives a copy of the project’s Apache-2.0 `LICENSE`, a deterministic
initial Git commit, one narrow pytest check, and only the files needed by the
selected scenario.

Keeping fixture mutations declarative makes the adversarial intent reviewable.
The runner refuses absolute paths, traversal, and symbolic-link targets. Nothing
under this directory is imported by `receipt`; the benchmark drives the public
four-command CLI as an external process.

