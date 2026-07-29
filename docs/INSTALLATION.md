# Installation

Receipt requires Python 3.11 or newer and the Git CLI. Windows 11, current Linux,
and current macOS runners are supported.

## Distribution name

Install the PyPI distribution `receipt-evidence`. It provides:

- the `receipt` console command; and
- the `receipt` Python import package.

The exact distribution name `receipt` is owned by an unrelated PyPI project. On
2026-07-29, PyPI returned 404 for `receipt-evidence`; availability is not a
reservation and must be checked again immediately before first publication.

## Run without installing

After publication:

```console
uvx --from receipt-evidence receipt --version
```

`uvx` creates an isolated cached environment and invokes the declared `receipt`
entry point.

## Install as an isolated tool

With uv:

```console
uv tool install receipt-evidence
receipt --version
uv tool uninstall receipt-evidence
```

With pipx:

```console
pipx install receipt-evidence
receipt --version
pipx uninstall receipt-evidence
```

## Install with pip

Use an isolated virtual environment:

```console
python -m venv .venv
# Windows: .venv\Scripts\activate
# POSIX:   . .venv/bin/activate
python -m pip install receipt-evidence
receipt --version
```

Do not install unrelated `receipt`; that is a different project.

## Install an unpublished local build

From this repository:

```console
uv sync --locked --all-groups
uv build
uv tool install ./dist/receipt_evidence-0.1.0-py3-none-any.whl
receipt --version
```

Or invoke the wheel once:

```console
uvx --from ./dist/receipt_evidence-0.1.0-py3-none-any.whl receipt --help
```

The package-integrity check verifies metadata, bounded dependencies, the console
entry point, wheel `RECORD` hashes, licence files, typed-package marker, source
contents, and byte-identical packaged schemas:

```console
uv run --no-sync python -m scripts.check_release_artifacts --dist dist
```

## Local data and privacy

Receipt writes only `.receipt/` inside the repository being checked. It never
edits `.gitignore`; add `.receipt/` yourself. No install mode adds telemetry,
network upload, an account, an LLM, or agent orchestration.

Approved checks are separate: they are not sandboxed and may use the network or
write files with your permissions.

