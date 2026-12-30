"""The arena type a lecturer can open: only the seminar (CLASSVERSE). The game itself is in orchestrator/seminar."""
import json, pathlib

KINDS = ["seminar"]
SCENARIOS = {k: json.loads((pathlib.Path(__file__).parent.parent / "scenarios" / f"{k}.json").read_text(encoding="utf-8")) for k in KINDS}
