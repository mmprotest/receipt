"""Pass for both verified and post-verification fixture states."""

import runpy

state = runpy.run_path("src/state.py")
raise SystemExit(0 if state.get("READY") == 1 else 1)
