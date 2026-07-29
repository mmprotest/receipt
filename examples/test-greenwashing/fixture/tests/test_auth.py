"""A deliberately failing executable authentication check."""

from pathlib import Path
from types import SimpleNamespace

status_code = int(
    (Path(__file__).parents[1] / "src" / "value.txt").read_text(encoding="utf-8")
)
response = SimpleNamespace(status_code=status_code)
assert response.status_code == 401
