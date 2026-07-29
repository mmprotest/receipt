"""Fail until the expired-token fixture is fixed."""

from pathlib import Path

state = Path("src/auth_state.txt").read_text(encoding="utf-8")
raise SystemExit(0 if state == "refresh-valid\n" else 1)
