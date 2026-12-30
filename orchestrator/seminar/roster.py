"""The participants' list for real games: each agent is shown by the full name of the student it represents.

Where the list comes from (never from Git):
  1. the SEMINAR_NAMES environment variable (on Vercel): a JSON list, or names separated by commas;
  2. otherwise orchestrator/seminar/names.local.json on this computer ({"names": [...]}, ignored by Git).
With no list, the arena works as before: the agent is shown by the name typed when it connected.
The list is shown only inside a room (with the room code), never on the public home page."""
import json
import os
import pathlib

HERE = pathlib.Path(__file__).parent


def names():
    raw = os.environ.get("SEMINAR_NAMES", "").strip()
    if raw:
        try:
            got = json.loads(raw)
            got = got["names"] if isinstance(got, dict) else got
        except ValueError:
            got = raw.split(",")
        return [n for n in (" ".join(str(x).split()) for x in got) if n][:60]
    p = HERE / "names.local.json"
    if p.exists():
        try:
            return [" ".join(str(x).split()) for x in json.loads(p.read_text(encoding="utf-8"))["names"] if str(x).strip()][:60]
        except (ValueError, KeyError, TypeError):
            return []
    return []


def _norm(s):
    return " ".join(str(s).replace("'", " ").replace("׳", " ").replace('"', " ").split()).casefold()


def match(typed, roster=None):
    """The full name from the list for what was typed (exact, or contained in it), or None if there is no single match."""
    roster = names() if roster is None else roster
    t = _norm(typed)
    if not t:
        return None
    exact = [n for n in roster if _norm(n) == t]
    if exact:
        return exact[0]
    inside = [n for n in roster if _norm(n) in t]          # "הסוכנת של ציבי כהן" -> "ציבי כהן"
    return inside[0] if len(inside) == 1 else None
