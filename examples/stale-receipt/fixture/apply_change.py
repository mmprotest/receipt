"""Apply a valid external change before verification."""

from pathlib import Path

path = Path("src/state.py")
before = path.read_text(encoding="utf-8")
if before.strip() != 'READY = 1\nNOTE = "before"':
    raise SystemExit("unexpected fixture state")
path.write_text(
    "READY = 1\nNOTE = 'verified'\n",
    encoding="utf-8",
    newline="\n",
)
print("CHANGE: NOTE = 'verified'")
