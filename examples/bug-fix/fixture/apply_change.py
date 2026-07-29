"""Apply the example's external one-line fix."""

from pathlib import Path

path = Path("src/auth_state.txt")
before = path.read_text(encoding="utf-8")
if before.strip() != "refresh-expired":
    raise SystemExit("unexpected fixture state")
path.write_text("refresh-valid\n", encoding="utf-8", newline="\n")
print("CHANGE: refresh-expired -> refresh-valid")
