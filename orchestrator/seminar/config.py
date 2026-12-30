"""Loads settings.json - every number of the game lives there."""
import json
import pathlib

SETTINGS = json.loads((pathlib.Path(__file__).parent / "settings.json").read_text(encoding="utf-8"))
GAME = SETTINGS["game"]
PHASES = SETTINGS["phases"]
BUDGET = SETTINGS["budget"]
FUNDING = SETTINGS["funding"]
STEP = SETTINGS["step"]
ELECTIONS = SETTINGS["elections"]


def room_config(overrides=None):
    """Per-room game settings: defaults from settings.json, overridable only for keys that exist in ``game``."""
    return {**GAME, **{k: v for k, v in (overrides or {}).items() if k in GAME}}
