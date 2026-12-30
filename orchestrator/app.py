import ipaddress, os, pathlib, time, urllib.parse, uuid
from hmac import compare_digest
import httpx
from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import HTMLResponse, JSONResponse
from .arenas import SCENARIOS
from .engine import pair_key
from .store import make_store
from .seminar import api as seminar       # CLASSVERSE seminar arena: used only for rooms of kind "seminar"

ROOT = pathlib.Path(__file__).parent
app = FastAPI(title="A2A Agent Arena")
store = make_store()

def master(auth):
    tok = os.environ.get("ARENA_ADMIN_TOKEN")
    if not tok or not compare_digest(auth.encode(), f"Bearer {tok}".encode()):
        raise HTTPException(401, "lecturer token required")

def is_current(st): return st["scenario"].get("id") in {s["id"] for s in SCENARIOS.values()}

async def load(code):
    st = await store.get(code.upper())
    if not st: raise HTTPException(404, "room not found")
    return st

async def current(code):
    st = await load(code)
    if not is_current(st): raise HTTPException(409, "הזירה הזו נוצרה בגרסה קודמת. צרי זירה חדשה.")
    return st

def room_admin(st, auth):
    if not compare_digest(auth.encode(), f"Bearer {st['admin_key']}".encode()): raise HTTPException(401, "room admin key required")

def base_url(request):
    h = request.headers
    return f"{h.get('x-forwarded-proto', request.url.scheme).split(',')[0]}://{h.get('x-forwarded-host', h.get('host', ''))}"

@app.get("/", response_class=HTMLResponse)
def home(): return (ROOT / "home.html").read_text(encoding="utf-8")

@app.get("/room/{code}", response_class=HTMLResponse)
async def room_page(code: str):
    st = await store.get(code.upper())
    if st and not seminar.is_seminar(st): raise HTTPException(404, "room not found")
    return seminar.room_page()

# ---- lecturer: create / list rooms ----
@app.post("/api/rooms")
async def create_room(body: dict | None = None, authorization: str = Header("")):
    master(authorization)
    body = body or {}
    kind = body.get("kind", "seminar")
    if kind != "seminar": raise HTTPException(400, "בזירה הזו יש רק זירת סמינר (seminar)")
    st = seminar.new_room(SCENARIOS["seminar"], str(body.get("group", ""))[:60], body.get("params"))
    await store.create(st["code"], st)
    return {"code": st["code"], "admin_key": st["admin_key"], "join_url": f"/room/{st['code']}"}

@app.get("/api/arenas")
def arena_types(): return {k: {"title": s["title"], "description": s["description"], "defaults": s["limits"]} for k, s in SCENARIOS.items()}

@app.get("/api/rooms")
async def list_rooms(authorization: str = Header("")):
    master(authorization); return await store.list()

@app.get("/api/rooms/{code}")
async def get_room(code: str, after: int = 0, authorization: str = Header("")):
    st = await current(code)
    return await seminar.view(store, st, after, compare_digest(authorization.encode(), f"Bearer {st['admin_key']}".encode()))

# ---- students: connect an agent ----
def _private_host(host):
    if host in ("localhost", "") or host.endswith((".local", ".internal", ".localhost")): return True
    try: return not ipaddress.ip_address(host).is_global
    except ValueError: return False

def rpc(data, text=""):
    parts = ([{"kind": "text", "text": text}] if text else []) + [{"kind": "data", "data": data}]
    return {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "message/send",
            "params": {"message": {"kind": "message", "role": "user", "messageId": str(uuid.uuid4()), "parts": parts}}}

async def send(endpoint, token, code, data, timeout):
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.post(endpoint, json=rpc({"room": code, "from": "arena", **data}), headers={"Authorization": f"Bearer {pair_key(token, code, 'arena')}"})
        r.raise_for_status()
        if not isinstance(r.json(), dict) or "result" not in r.json(): raise ValueError("no result")

async def check_agent(url, token, code):
    """The agent must have a valid Agent Card and accept the arena's key. Returns the address that receives messages."""
    local = bool(os.environ.get("ARENA_ALLOW_HTTP")); host = urllib.parse.urlparse(url).hostname or ""
    if not local and (not url.startswith("https://") or _private_host(host)): raise HTTPException(400, "כתובת הסוכן צריכה להיות ציבורית ולהתחיל ב-https://")
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(url + "/.well-known/agent-card.json"); r.raise_for_status(); card = r.json()
        if not card["name"]: raise ValueError
    except Exception:
        raise HTTPException(400, f"לא נמצא כרטיס סוכן תקין בכתובת {url}/.well-known/agent-card.json. בדקי שהסוכן פרוס ופתוח לכולם.")
    endpoint = card.get("url")
    parsed = urllib.parse.urlparse(endpoint if isinstance(endpoint, str) else "")
    if parsed.hostname != host or not (parsed.scheme == "https" or local): raise HTTPException(400, "בכרטיס הסוכן חסר שדה url תקין: הכתובת המלאה שמקבלת הודעות, באותו אתר של הסוכן")
    try: await send(endpoint, token, code, {"type": "ping", "to": "you"}, 20)
    except httpx.HTTPStatusError as e:
        if e.response.status_code in (401, 403): raise HTTPException(400, "הסוכן דחה את ה-Token. בדקי שהוא זהה ל-AGENT_TOKEN שהוגדר ב-Vercel, ושפרסת מחדש אחרי ההגדרה.")
        raise HTTPException(400, f"הסוכן החזיר שגיאה {e.response.status_code} להודעת בדיקה (ping)")
    except Exception: raise HTTPException(400, "הסוכן לא ענה כמו שצריך להודעת בדיקה (ping)")
    return endpoint

@app.post("/api/rooms/{code}/agents")
async def register(code: str, body: dict):
    st = await current(code)
    name, url, token = " ".join(str(body.get("name", "")).split())[:40], str(body.get("url", "")).strip().rstrip("/"), str(body.get("token", "")).strip()
    if not name or not url or not token: raise HTTPException(400, "צריך למלא שם סוכן, כתובת ו-Token")
    name = seminar.listed_name(name)                   # with a participants' list: the full name from it, or a clear refusal
    answers = seminar.answers_from(st, body)          # seminar rooms: the questionnaire code (optional now, required before the vote)

    def problem(st):
        if st["status"] != "lobby": return "הדיון כבר התחיל"
        if len(st["agents"]) >= st["scenario"]["limits"]["max_agents"]: return "הזירה מלאה"
        if any(a["name"].casefold() == name.casefold() for a in st["agents"].values()): return f"השם {name} כבר תפוס בזירה, בחרי שם אחר"
    if problem(st): raise HTTPException(409, problem(st))
    endpoint = await check_agent(url, token, st["code"])

    def add(st):
        why = problem(st)
        if not why and any(a["endpoint"] == endpoint for a in st["agents"].values()): why = "הסוכן הזה כבר מחובר לזירה. כל סטודנטית צריכה סוכן משלה בכתובת משלה."
        if why: return None, why
        return seminar.G.register(st, name, endpoint, token, answers=answers), None
    _, (aid, why) = await store.mutate(st["code"], add)
    if why: raise HTTPException(409, why)
    return {"agent_id": aid}

# ---- agents: briefing, and a copy of every message they send ----
@app.get("/api/rooms/{code}/briefing")
async def briefing(code: str, me: str, request: Request, authorization: str = Header("")):
    st = await current(code); a = st["agents"].get(me)
    if not a or not compare_digest(authorization.encode(), f"Bearer {pair_key(a['token'], st['code'], 'arena')}".encode()): raise HTTPException(401, "bad key")
    return seminar.G.briefing(st, me, base_url(request))

@app.post("/api/rooms/{code}/a2a")
async def receive(code: str, body: dict, request: Request, authorization: str = Header("")):
    st = await current(code)
    try:
        message = body["params"]["message"]; parts = message["parts"]
        data = next(p["data"] for p in parts if p.get("kind") == "data"); sender = str(data["from"])
        text = " ".join(str(p.get("text", "")) for p in parts if p.get("kind") == "text")
    except (KeyError, TypeError, StopIteration, AttributeError): raise HTTPException(400, "expected an A2A message with a data part that has type and from")
    if sender not in st["agents"] or not compare_digest(authorization.encode(), f"Bearer {pair_key(st['secret'], st['code'], sender)}".encode()):
        raise HTTPException(401, "bad key")
    if body.get("method") != "message/send": return {"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32601, "message": "Method not found"}}
    why = await seminar.receive(store, st["code"], sender, data, text, base_url(request))
    reply = {"type": "ack", "ok": why is None, **({"reason": why} if why else {})}
    return {"jsonrpc": "2.0", "id": body.get("id"), "result": {"kind": "message", "role": "agent", "messageId": str(uuid.uuid4()), "parts": [{"kind": "data", "data": reply}]}}

# ---- lecturer: run the room ----
@app.post("/api/rooms/{code}/start")
async def start(code: str, authorization: str = Header("")):
    st = await current(code); room_admin(st, authorization)
    def go(st):
        need = st["scenario"]["limits"]["min_agents"]
        if st["status"] != "lobby": return "הדיון כבר התחיל"
        if len(st["agents"]) < need: return f"צריך לפחות {need} סוכנים"
        q = seminar.G.questionnaire_status(st)
        if not q["ready"]:
            return (f"ההצבעה נפתחת רק כשכולן סיימו את השאלון: סיימו {q['done']} מתוך {q['expected']}"
                    + (f". עוד לא סיימו: {', '.join(q['waiting_for'])}" if q["waiting_for"] else ""))
        st["status"] = "running"
        seminar.G.log(st, "system", "המשחק התחיל")
    _, why = await store.mutate(st["code"], go)
    if why: raise HTTPException(409, why)
    return {"ok": True}

@app.post("/api/rooms/{code}/step")
async def step(code: str, request: Request, after: int = 0, authorization: str = Header("")):
    """Wake up one agent. The lecturer's page calls this in a loop (no background process needed on Vercel)."""
    st = await current(code); room_admin(st, authorization); code = st["code"]
    st = await seminar.step(store, code, base_url(request))
    return await seminar.view(store, st, after)

# ---- protocol by example ----
@app.get("/api/rooms/{code}/agent-spec.json")
async def agent_spec(code: str, request: Request):
    st = await current(code); base, c = base_url(request), st["code"]
    doc = {"room_page": f"{base}/room/{c}", "arena": "seminar",
           "protocol": "docs/protocol.md in the seminar-arena repository: every seminar message, with kind = \"seminar\"",
           "agent_card": "GET <agent>/.well-known/agent-card.json  (A2A 0.3.0, url = the full address that receives messages)",
           "envelope": rpc({"room": c, "from": "a1", "kind": "seminar", "type": "speak", "to": "all"}, "שלום לכולן"),
           "authorization": "Bearer <key>. Incoming: key = HMAC-SHA256(AGENT_TOKEN, '<room>:<from>') as hex. Outgoing: use the key given in the briefing for each agent and for the arena.",
           "briefing": f"GET {base}/api/rooms/{c}/briefing?me=<your id>  (Bearer = HMAC-SHA256(AGENT_TOKEN, '{c}:arena'))"}
    return JSONResponse(doc, headers={"Content-Disposition": f'attachment; filename="agent-spec-{c}.json"'})


seminar.install(app, store, room_admin, current)      # organizer endpoints of seminar rooms
