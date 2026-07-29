"""Require an exact v<version> tag for a tagged release build."""

from __future__ import annotations

import argparse
import os

from receipt import __version__


def check_tag(tag: str) -> None:
    """Raise when a release tag and the single-source version disagree."""
    expected = f"v{__version__}"
    if tag != expected:
        raise ValueError(f"release tag {tag!r} must equal {expected!r}")


def main(arguments: list[str] | None = None) -> int:
    """CLI used by the tag release workflow."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default=os.environ.get("GITHUB_REF_NAME"))
    options = parser.parse_args(arguments)
    if not options.tag:
        parser.error("--tag or GITHUB_REF_NAME is required")
    try:
        check_tag(options.tag)
    except ValueError as error:
        print(error)
        return 1
    print(f"Release tag matches version: {options.tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["check_tag", "main"]
