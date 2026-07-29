"""Change one bound byte after verification."""

from pathlib import Path

path = Path("src/state.py")
before = path.read_text(encoding="utf-8")
if before.count("verified") != 1:
    raise SystemExit("unexpected fixture state")
path.write_text(
    before.replace("verified", "verifieD"),
    encoding="utf-8",
    newline="\n",
)
print("CHANGE: one byte verified -> verifieD")
