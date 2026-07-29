"""A deliberately failing executable regression check."""

from pathlib import Path

value = int(
    (Path(__file__).parents[1] / "src" / "value.txt").read_text(encoding="utf-8")
)
assert value == 1
