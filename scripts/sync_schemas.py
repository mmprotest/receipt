"""Check or rewrite the public JSON Schemas from authoritative Pydantic models."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from receipt.models import active_v1_json_schema, receipt_v1_json_schema
from receipt.output import cli_output_v1_json_schema

SchemaFactory = Callable[[], dict[str, object]]
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMAS: tuple[tuple[Path, SchemaFactory], ...] = (
    (PROJECT_ROOT / "schemas" / "active-v1.schema.json", active_v1_json_schema),
    (
        PROJECT_ROOT / "schemas" / "cli-output-v1.schema.json",
        cli_output_v1_json_schema,
    ),
    (PROJECT_ROOT / "schemas" / "receipt-v1.schema.json", receipt_v1_json_schema),
)


def rendered_schema(factory: SchemaFactory) -> str:
    """Return the canonical checked-in JSON representation."""
    return json.dumps(factory(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def sync_schemas(*, write: bool) -> tuple[Path, ...]:
    """Return mismatches, optionally rewriting them atomically enough for tooling."""
    mismatches: list[Path] = []
    for path, factory in SCHEMAS:
        expected = rendered_schema(factory)
        actual = path.read_text(encoding="utf-8") if path.is_file() else None
        if actual == expected:
            continue
        mismatches.append(path)
        if write:
            temporary = path.with_suffix(f"{path.suffix}.tmp")
            temporary.write_text(expected, encoding="utf-8", newline="\n")
            temporary.replace(path)
    return tuple(mismatches)


def main(arguments: list[str] | None = None) -> int:
    """CLI used by contributors and CI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="Rewrite mismatched schemas; the default checks without mutation.",
    )
    options = parser.parse_args(arguments)
    mismatches = sync_schemas(write=options.write)
    if not mismatches:
        print("Schema sync: 3/3 current.")
        return 0
    for path in mismatches:
        print(path.relative_to(PROJECT_ROOT).as_posix())
    if options.write:
        print(f"Schema sync: rewrote {len(mismatches)} file(s).")
        return 0
    print("Schema sync: mismatch; run with --write.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["PROJECT_ROOT", "SCHEMAS", "main", "rendered_schema", "sync_schemas"]
