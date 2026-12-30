"""HTTP glue for seminar rooms, kept apart from the teacher's app.py: app.py only calls these functions when
``state["scenario"]["kind"] == "seminar"``. Organizer endpoints live under /api/rooms/<code>/seminar/..."""
import json
import os
import secrets
import pathlib
import time

import httpx
from fastapi import Header, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from . import events as E
from . import game as G
from . import questionnaire as QN
from . import roster as RO
from . import step as S
from . import world as W
from .config import GAME
from .results import compute

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
UI_DIR = pathlib.Path(os.environ.get("SEMINAR_UI_DIR", ROOT / "ui" / "seminar"))     # the design is separate from the game

BOUNDS = {"time_scale": (0.05, 2.0), "turn_timeout": (10, 60), "min_agents": (1, 24), "max_agents": (1, 24), "vote_window": (15, 120), "expected": (1, 24)}


def answers_from(st, body):
    """The questionnaire code from the join form (seminar rooms only). An invalid code is refused with the reason."""
    if not is_seminar(st) or not str(body.get("questionnaire", "")).strip():
        return None
    answers, why = QN.decode(body["questionnaire"])
    if why:
        raise HTTPException(400, why)
    return answers


def listed_name(typed):
    """With a participants' list (roster.py), only names from it may connect, and the agent is shown by the full name."""
    roster = RO.names()
    if not roster:
        return typed
    full = RO.match(typed, roster)
    if not full:
        raise HTTPException(400, "השם לא נמצא ברשימת המשתתפות. בחרי את השם שלך מהרשימה.")
    return full


def is_seminar(st):
    return st.get("scenario", {}).get("kind") == "seminar"


def new_room(scenario, group, params):
    over = {}
    for k, v in (params or {}).items():
        if k not in BOUNDS:
            raise HTTPException(400, f"unknown parameter: {k}")
        lo, hi = BOUNDS[k]
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            raise HTTPException(400, f"{k} must be {lo}-{hi}")
        over[k] = v
    st = G.new_room(scenario, group, over)
    st["scenario"] = {**scenario, "limits": {**scenario["limits"], "min_agents": st["config"]["min_agents"], "max_agents": st["config"]["max_agents"],
                                             "turn_timeout_sec": st["config"]["turn_timeout"]}}
    return st


def room_page():
    """The room page, with the map layout (rooms and corridor from world_data.json) embedded before map.js runs."""
    layout = json.dumps({"rooms": W.DATA["rooms"], "corridor": W.DATA["corridor"]}, ensure_ascii=False).replace("</", "<\\/")
    html = (UI_DIR / "room.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace('<script src="/seminar-ui/map.js"></script>',
                                     f'<script>window.SEMINAR_LAYOUT = {layout};</script>\n<script src="/seminar-ui/map.js"></script>', 1))


async def view(store, st, after=0, admin=False):
    out = G.public_view(st, admin)
    out["log"] = await store.read_log(st["code"], after) if after else (await store.read_log(st["code"], max(0, st["seq"] - 300)))
    return out


async def receive(store, code, sender, data, text, base):
    """A message from an agent. Interruptions are handled right here: the speaker is asked at once."""
    _, (why, follow) = await store.mutate(code, lambda s: G.receive(s, sender, data, text))
    if follow and follow[0] == "interrupt":
        _, by, speaker = follow
        st = await store.get(code)
        plan = {"type": "send", "timeout": 8, "then": "interrupt",
                "items": [(speaker, {"type": "interrupt_request", "kind": "seminar", "by": by, "by_name": G.name(st, by)}, f"{G.name(st, by)} מבקשת להתפרץ בקצרה")]}
        async with httpx.AsyncClient(transport=TRANSPORT) as client:
            (_, ans, _err), = await S.execute(plan, st, client)
        await store.mutate(code, lambda s: G.apply_interrupt_answer(s, by, speaker, bool(ans) and ans.get("type") == "accept"))
    return why


TRANSPORT = None       # tests may set an httpx transport here (fake agents); None = real network


async def step(store, code, base):
    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=100), transport=TRANSPORT) as client:
        return await S.step(store, code, base, client)


def install(app, store, room_admin, load):
    """Organizer endpoints for seminar rooms, the screen's files and the demo."""

    TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".jpg": "image/jpeg", ".png": "image/png"}

    @app.get("/seminar-ui/{name}")
    def ui_file(name: str):
        path = UI_DIR / name
        if "/" in name or "\\" in name or path.suffix not in TYPES or not path.is_file():
            raise HTTPException(404)
        if path.suffix in (".jpg", ".png"):        # pictures: bytes, cached for a day
            return Response(path.read_bytes(), media_type=TYPES[path.suffix], headers={"Cache-Control": "public, max-age=86400"})
        return Response(path.read_text(encoding="utf-8"), media_type=TYPES[path.suffix], headers={"Cache-Control": "no-cache"})

    @app.get("/api/seminar/demo")
    def demo_story(seed: int = 1):
        """One whole story, run on the real engine. Names from names.local.json when it exists on this computer."""
        from . import demo as D
        return D.build(seed)

    @app.get("/seminar/demo", response_class=HTMLResponse)
    def demo():
        return room_page()

    async def seminar_room(code, authorization):
        st = await load(code)
        if not is_seminar(st):
            raise HTTPException(400, "זו אינה זירת סמינר")
        room_admin(st, authorization)
        return st

    async def change(code, fn):
        _, why = await store.mutate(code.upper(), fn)
        if why:
            raise HTTPException(409, why)
        return {"ok": True}

    @app.post("/api/rooms/{code}/seminar/pause")
    async def pause(code: str, authorization: str = Header("")):
        await seminar_room(code, authorization)

        def f(st):
            if st["status"] != "running":
                return "המשחק אינו רץ"
            st["status"] = "paused"
            st["phase"]["paused_left"] = max(0, (st["phase"]["ends"] or time.time()) - time.time())
            G.log(st, "system", "המארגנת השהתה את המשחק")
        return await change(code, f)

    @app.post("/api/rooms/{code}/seminar/resume")
    async def resume(code: str, authorization: str = Header("")):
        await seminar_room(code, authorization)

        def f(st):
            if st["status"] != "paused":
                return "המשחק אינו מושהה"
            st["phase"].update(ends=time.time() + (st["phase"]["paused_left"] or 0), paused_left=None)
            for b in st["ballots"].values():
                if b["status"] == "open":
                    b["closes"] = max(b["closes"], time.time() + 15)
            st["status"], st["lock_until"] = "running", 0
            G.log(st, "system", "המשחק ממשיך")
        return await change(code, f)

    @app.post("/api/rooms/{code}/seminar/skip")
    async def skip(code: str, authorization: str = Header("")):
        await seminar_room(code, authorization)
        return await change(code, lambda st: (st.update(skip=True), G.log(st, "system", "המארגנת העבירה לשלב הבא"), None)[-1])

    @app.post("/api/rooms/{code}/seminar/stop")
    async def stop(code: str, authorization: str = Header("")):
        await seminar_room(code, authorization)

        def f(st):
            if st["results"] is None:
                st["results"] = compute(st)
            st["status"] = "finished"
            G.log(st, "system", "המארגנת סיימה את המשחק")
        return await change(code, f)

    @app.post("/api/rooms/{code}/seminar/questionnaire")
    async def questionnaire(code: str, body: dict):
        """An agent that joined before finishing: send the code now. The agent's own Token proves who she is."""
        from ..engine import pair_key  # noqa: F401  (kept with the teacher's auth helpers)
        st = await load(code)
        if not is_seminar(st):
            raise HTTPException(400, "זו אינה זירת סמינר")
        answers, why = QN.decode(body.get("questionnaire"))
        if why:
            raise HTTPException(400, why)
        nm, token = " ".join(str(body.get("name", "")).split()), str(body.get("token", "")).strip()
        nm = RO.match(nm) or nm                        # the same full name she connected with

        def f(s):
            if s["status"] != "lobby":
                return "המשחק כבר התחיל"
            a = next((x for x in s["agents"].values() if x["name"].casefold() == nm.casefold()), None)
            if not a or not secrets.compare_digest(a["token"], token):
                return "לא נמצאה סוכנת עם השם וה-Token האלה בזירה"
            G.set_questionnaire(s, a["id"], answers)
        return await change(code, f)

    @app.post("/api/rooms/{code}/seminar/expected")
    async def expected(code: str, body: dict, authorization: str = Header("")):
        """The organizer sets how many participants the vote waits for."""
        await seminar_room(code, authorization)
        n = body.get("expected")
        if not isinstance(n, int) or not 1 <= n <= 24:
            raise HTTPException(400, "expected: 1-24")
        return await change(code, lambda s: (s["config"].update(expected=n), None)[1] if s["status"] == "lobby" else "המשחק כבר התחיל")

    @app.get("/seminar/questionnaire", response_class=HTMLResponse)
    def questionnaire_page():
        """The offline questionnaire. Save the page (Ctrl+S) and fill it with no internet at all."""
        return HTMLResponse((UI_DIR / "questionnaire.html").read_text(encoding="utf-8"),
                            headers={"Content-Disposition": 'inline; filename="questionnaire.html"'})

    @app.get("/api/rooms/{code}/seminar/roster")
    async def roster(code: str):
        """The participants' names for the join form: only with a room code, and only names not connected yet."""
        st = await load(code)
        if not is_seminar(st):
            raise HTTPException(400, "זו אינה זירת סמינר")
        taken = {a["name"] for a in st["agents"].values()}
        return {"names": [n for n in RO.names() if n not in taken], "listed": bool(RO.names())}

    @app.get("/api/rooms/{code}/seminar/beats")
    async def beats(code: str, after: int = 0):
        """The screen's events (log entries of kind "beat") after log number ``after``, in order. Up to 300 per call."""
        st = await load(code)
        if not is_seminar(st):
            raise HTTPException(400, "זו אינה זירת סמינר")
        out, cursor = [], after
        while len(out) < 300:
            page = await store.read_log(st["code"], cursor, 400)
            if not page:
                break
            for e in page:
                if e["kind"] == "beat":
                    out.append({"n": e["n"], **e["data"]["beat"]})
            cursor = page[-1]["n"]
            if len(page) < 400:
                break
        return {"beats": out, "cursor": cursor, "seq": st["seq"], "status": st["status"]}

    @app.get("/api/seminar/events")
    def event_types():
        return {k: v["title"] for k, v in E.EVENTS.items()}

    @app.post("/api/rooms/{code}/seminar/event")
    async def trigger(code: str, body: dict, authorization: str = Header("")):
        await seminar_room(code, authorization)
        key = body.get("key")
        if key not in E.EVENTS:
            raise HTTPException(400, "אירוע לא מוכר")
        return await change(code, lambda st: "המשחק אינו רץ" if st["status"] != "running" else (G.open_event(st, key, "organizer"), None)[1])

    @app.post("/api/rooms/{code}/seminar/mission")
    async def override(code: str, body: dict, authorization: str = Header("")):
        st = await seminar_room(code, authorization)
        aid, ok = body.get("agent"), body.get("success")
        if aid not in st["agents"] or not isinstance(ok, bool):
            raise HTTPException(400, "agent ו-success (true/false)")

        def f(s):
            s["mission_overrides"][aid] = ok
            if s["results"] is not None:
                s["results"] = compute(s, judge=False)
            G.log(s, "system", f"המארגנת הכריעה במשימה של {G.name(s, aid)}")
        return await change(code, f)

    @app.post("/api/rooms/{code}/seminar/remove")
    async def remove(code: str, body: dict, authorization: str = Header("")):
        st = await seminar_room(code, authorization)
        aid = body.get("agent")
        if aid not in st["agents"]:
            raise HTTPException(400, "סוכנת לא מוכרת")
        return await change(code, lambda s: (s["agents"][aid].update(status="out"), G.log(s, "system", f"{G.name(s, aid)} הוצאה בידי המארגנת"), None)[-1])

    @app.post("/api/rooms/{code}/seminar/hide")
    async def hide(code: str, body: dict, authorization: str = Header("")):
        """Organizer moderation: hide a message from the screen (recorded in the state; the screen applies it)."""
        await seminar_room(code, authorization)
        n = body.get("n")
        if not isinstance(n, int):
            raise HTTPException(400, "n")

        def f(s):
            s.setdefault("hidden", [])
            if n not in s["hidden"]:
                s["hidden"].append(n)
        return await change(code, f)
