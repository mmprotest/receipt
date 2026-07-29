#!/usr/bin/env sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$root"
uv run --frozen --no-sync python -m benchmarks.demo assertion-removed
