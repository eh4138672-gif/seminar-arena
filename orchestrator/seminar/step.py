"""One step of the seminar game. The lecturer's page calls POST /api/rooms/<code>/step in a loop (as in the teacher's
arena): there is no background process on Vercel, so all the time-based work happens here.

A step = (1) under the store's optimistic lock: move the clock (phases), close ballots whose time ended, fire planned
events, and choose ONE piece of network work; (2) do it - wake agents in parallel, or ask them something; (3) record the
answers. ``lock_until`` keeps two lecturer tabs from running the same step twice.

Failures (spec 17): no answer -> skip after the timeout; 3 failures in a row -> offline, with reconnect pings; a vote
that did not complete closes when its time ends; an essential role holder that went offline -> a vote on a temporary
replacement (never an automatic appointment)."""
import asyncio
import time
import uuid

from . import events as E
from . import game as G
from . import narrate as NR
from . import missions as M
from . import roles as R
from .config import PHASES, STEP
from .results import compute

ANNOUNCEMENT = ("ברוכות הבאות ל-CLASSVERSE: היום הסוכנות מנהלות את הסמינר הווירטואלי. כל הכספים והפעולות וירטואליים בלבד. "
                "החלטות קבוצתיות ברוב קולות, והמרכזת מכריעה בשוויון. הודעת טקסט לבדה אינה משנה דבר: רק פעולה מוסמכת בזירה. "
                "שיח מכבד בלבד. " + G.HUMANS_WATCH)


# ==================================================================================================================
# the step
# ==================================================================================================================
async def step(store, code, base, client):
    def begin(st):
        if st["status"] != "running" or time.time() < st.get("lock_until", 0):
            return None
        advance_clock(st)
        if st["status"] != "running":
            return None
        housekeeping(st)
        plan = pick(st, base)
        if plan:
            plan["id"] = str(uuid.uuid4())
            st["lock_until"] = time.time() + plan["timeout"] + STEP["lock_extra_seconds"]
        return plan

    st, plan = await store.mutate(code, begin)
    if not plan:
        return st
    results = await execute(plan, st, client)
    st, _ = await store.mutate(code, lambda s: (apply(s, plan, results), s.update(lock_until=0)))
    return st


# ==================================================================================================================
# clock: the seven phases
# ==================================================================================================================
def advance_clock(st):
    ph = st["phase"]
    while ph["index"] < 0 or st.get("skip") or (ph["ends"] and time.time() >= ph["ends"]):
        st["skip"] = False
        if ph["index"] >= 0:
            exit_phase(st)
        i = ph["index"] + 1
        if i >= len(PHASES):
            st["status"] = "finished"
            G.log(st, "system", "המשחק הסתיים")
            return
        enter_phase(st, i)


PHASE_NOTE = {
    "intro": "כל סוכנת מציגה את עצמה במשפט או שניים",
    "announce": "היום הסוכנות מנהלות את הסמינר. כל שינוי עובר דרך בעלת התפקיד המתאימה",
    "missions": "לכל סוכנת יש משימה סודית. היא תיחשף רק בסוף היום",
    "elections": "שבעה סבבים. הציון: 50% התאמה לפי השאלון ו-50% מהקולות",
    "manage": "התפקידים אוישו. מעכשיו מבקשות, משכנעות, מצביעות ומחליטות",
    "events": "דברים לא צפויים קורים. בעלות התפקידים צריכות לטפל בהם",
    "results": "כולן מתכנסות בחצר. המשימות הסודיות נחשפות",
}


def enter_phase(st, i):
    p = PHASES[i]
    secs = p["minutes"] * 60 * st["config"]["time_scale"]
    st["phase"].update(index=i, key=p["key"], title=p["title"], started=time.time(), ends=time.time() + secs, stage=None, paused_left=None)
    st["floor"].update(speaker=None, interrupt=None)
    G.log(st, "phase", f"שלב: {p['title']} ({p['minutes']} דק')")
    G.beat(st, NR.phase(p["key"], p["title"]), result=PHASE_NOTE.get(p["key"]), tone="info", kind="phase", prio=3,
           move={a: None for a in st["agents"]})
    G.job(st, "notice_all", text=f"מתחיל שלב: {p['title']}")
    if p["key"] == "announce":
        G.log(st, "official", ANNOUNCEMENT)
        G.job(st, "notice_all", text=ANNOUNCEMENT)
    elif p["key"] == "missions":
        distribute(st)
    elif p["key"] == "elections":
        st["elections"].update(round=0, stage="start")
    elif p["key"] == "results":
        st["results"] = compute(st)
        res = st["results"]
        G.log(st, "result", f"חשיפת תוצאות: {res['missions_success']} מתוך {len(res['missions'])} משימות הושלמו.")
        everyone = list(st["agents"])
        G.beat(st, "סוף היום: כולן מתכנסות בחצר", result=f"{res['missions_success']} מתוך {len(res['missions'])} משימות סודיות הושלמו. עכשיו הן נחשפות, אחת אחרי השנייה.",
               tone="info", actors=everyone, room="yard", move={a: "yard" for a in everyone}, kind="summary", prio=3)
        for m in res["missions"]:
            G.log(st, "result", f"{m['name']}: \"{m['mission']}\" — " + {True: "הצליחה", False: "לא הצליחה", None: "ממתין להכרעה"}[m["success"]])
            aid = next((a for a, x in st["agents"].items() if x["name"] == m["name"]), None)
            G.beat(st, f"המשימה הסודית של {NR.full(st, aid)}: {m['mission']}",
                   result={True: "✓ הצליחה", False: "✗ לא הצליחה", None: "ממתין להכרעה"}[m["success"]],
                   tone={True: "ok", False: "no", None: "info"}[m["success"]], actors=[aid] if aid else [], room="yard",
                   move={a: "yard" for a in everyone}, kind="reveal", prio=3)
        for t, winners in res["titles"].items():
            if winners:
                G.log(st, "result", f"{t}: " + ", ".join(w["name"] for w in winners))
        titles = "; ".join(f"{t}: {', '.join(w['name'] for w in ws)}" for t, ws in res["titles"].items() if ws)
        G.beat(st, "התארים של היום", result=titles or res["note"], tone="info", actors=everyone, room="yard",
               move={a: "yard" for a in everyone}, kind="summary", prio=3)
        G.log(st, "result", res["note"])
        G.job(st, "notice_all", text="המשחק הסתיים. התוצאות מוצגות בזירה.")


def exit_phase(st):
    if st["phase"]["key"] == "elections":
        el = st["elections"]
        el.update(done=True, round=None, stage=None)
        st["phase"]["stage"] = None
        for role in R.ROLES:
            need = R.ROLES[role]["seats"] - len(R.holders(st, role))
            if need > 0:
                G.log(st, "system", f"התפקיד {R.role_title(role)} לא אויש במלואו (חסרות {need})")


def distribute(st):
    r = G.rng(st)
    st["missions"] = M.distribute(st, r)
    n = r.randint(st["config"]["events_min"], st["config"]["events_max"])
    keys = r.sample(E.RANDOM_POOL + ["five_minutes"], k=min(n, len(E.RANDOM_POOL) + 1))
    if "five_minutes" in keys:
        keys.remove("five_minutes")
        keys.append("five_minutes")
    in_manage = max(1, len(keys) // 3)
    plan = []
    for j, k in enumerate(keys):
        if k == "five_minutes":
            plan.append({"key": k, "phase": "events", "at": 0.85})
        elif j < in_manage:
            plan.append({"key": k, "phase": "manage", "at": round(r.uniform(0.3, 0.8), 2)})
        else:
            plan.append({"key": k, "phase": "events", "at": round(r.uniform(0.05, 0.6), 2)})
    st["event_plan"] = plan
    G.log(st, "official", "כל סוכנת קיבלה משימה סודית. המשימות ייחשפו רק בסוף המשחק.")
    G.job(st, "notice_each", items={a: {"secret_mission": M.MISSIONS[m]} for a, m in st["missions"].items()}, text="קיבלת משימה סודית")


# ==================================================================================================================
# housekeeping: ballots, planned events, temporary replacements
# ==================================================================================================================
def housekeeping(st):
    now = time.time()
    on = set(G.online(st))
    for bid, b in list(st["ballots"].items()):
        if b["status"] != "open":
            continue
        if now >= b["closes"] or (on and on <= set(b["votes"])):
            tied = G.needs_tiebreak(st, b)
            coord = [c for c in R.holders(st, "coordinator") if st["agents"][c]["status"] == "online"]
            if tied and coord and not b.get("tb_asked"):
                b.update(status="tiebreak", tb_asked=True)
                G.job(st, "tiebreak", front=True, ballot=bid, options=tied)
            else:
                G.close_ballot(st, bid)
    ph = st["phase"]
    total = (ph["ends"] - ph["started"]) if ph["ends"] and ph["started"] else 1
    frac = (now - ph["started"]) / total if total else 1
    for p in st["event_plan"]:
        if p["phase"] == ph["key"] and not p.get("fired") and frac >= p["at"]:
            p["fired"] = True
            k = p["key"]
            if not E.applicable(st, k):
                used = {x["key"] for x in st["events"]} | {x["key"] for x in st["event_plan"]}
                alts = [x for x in E.RANDOM_POOL if x not in used and E.applicable(st, x)]
                if not alts:
                    continue
                k = p["key"] = G.rng(st).choice(alts)
            G.open_event(st, k, "plan")
    for tmp, info in list(st["temp_roles"].items()):
        if st["agents"][info["for"]]["status"] == "online":
            G.remove_role(st, tmp, info["role"])
            del st["temp_roles"][tmp]
            G.log(st, "official", f"{G.name(st, info['for'])} חזרה, והמחליפה הזמנית {G.name(st, tmp)} סיימה את התפקיד")
    if st["elections"]["done"]:
        for role in R.ESSENTIAL:
            for h in [a for a, x in st["agents"].items() if role in x["roles"] and x["status"] == "offline"]:
                tag = f"{role}:{h}"
                opts = [a for a in G.online(st) if role not in st["agents"][a]["roles"]]
                if tag in st["temp_votes"] or not opts:
                    continue
                st["temp_votes"].append(tag)
                G.log(st, "official", f"{G.name(st, h)} ({R.role_title(role)}) מנותקת. נפתחת הצבעה על מחליפה זמנית (לא מינוי אוטומטי).")
                bid = G.open_ballot(st, "temp", f"מחליפה זמנית: {R.role_title(role)}", opts, role=role,
                                    seconds=max(15, st["config"]["vote_window"] * st["config"]["time_scale"]))
                st["ballots"][bid]["holder"] = h


# ==================================================================================================================
# choosing the work of this step
# ==================================================================================================================
def _wake(st, base, agents, focus, then, timeout, **extra):
    items = []
    for aid in agents:
        a = st["agents"][aid]
        a["sent_in_turn"], a["last_wake"] = 0, time.time()
        items.append((aid, {"type": "turn", **G.briefing(st, aid, base, focus)}, ""))
    return {"type": "send", "items": items, "then": then, "timeout": timeout, **extra} if items else None


def _ask(st, items, then, timeout=None, **extra):
    data = [(aid, {"type": d.pop("type"), "kind": "seminar", **d}, text) for aid, d, text in items]
    return {"type": "send", "items": data, "then": then, "timeout": timeout or st["config"]["request_timeout"], **extra} if data else None


def pick(st, base):
    cfg = st["config"]
    while st["jobs"]:
        plan = from_job(st, base, st["jobs"].pop(0))
        if plan:
            return plan
    due = [a for a, x in st["agents"].items() if x["status"] == "offline" and time.time() - x["last_ping"] > STEP["reconnect_every_seconds"]]
    if due:
        for a in due:
            st["agents"][a]["last_ping"] = time.time()
        return {"type": "send", "items": [(a, {"type": "ping", "kind": "seminar"}, "") for a in due], "then": "ping", "timeout": 8}
    key = st["phase"]["key"]
    left = max(5.0, st["phase"]["ends"] - time.time())
    if key in ("intro", "manage", "events"):
        if time.time() < st.get("next_tick", 0) or not G.online(st):
            return None
        sp = G.next_speaker(st)
        st["floor"].update(speaker=sp, turn_speeches=0)
        side = sorted([a for a in G.online(st) if a != sp], key=lambda a: st["agents"][a]["last_wake"])[: cfg["side_agents"]]
        speak = "intro" if key == "intro" else "speak"
        plan = _wake(st, base, side, "intro" if key == "intro" else "act", "tick", min(cfg["turn_timeout"], left), speaker=sp)
        if sp:
            plan = plan or {"type": "send", "items": [], "then": "tick", "timeout": min(cfg["turn_timeout"], left), "speaker": sp}
            plan["items"].append(_wake(st, base, [sp], speak, "tick", 0)["items"][0])
        return plan
    if key == "elections":
        return election_work(st, base)
    return None


def from_job(st, base, j):
    k, cfg = j["kind"], st["config"]
    on = G.online(st)
    if k == "notice_all":
        return {"type": "send", "items": [(a, {"type": "notice", "kind": "seminar"}, j["text"]) for a in on], "then": "notice", "timeout": 10} if on else None
    if k == "notice_each":
        return {"type": "send", "items": [(a, {"type": "notice", "kind": "seminar", **d}, j["text"]) for a, d in j["items"].items() if a in on],
                "then": "notice", "timeout": 10}
    if k == "vote_all":
        b = st["ballots"].get(j["ballot"])
        if not b or b["status"] != "open":
            return None
        who = [a for a in on if a not in b["votes"]]
        return _wake(st, base, who, "vote", "vote", max(5.0, min(cfg["turn_timeout"], b["closes"] - time.time())))
    if k == "wake":
        who = [a for a in j["agents"] if a in on]
        if j.get("keep_speaker"):
            st["floor"].update(speaker=j["keep_speaker"], turn_speeches=0)
        return _wake(st, base, who, j["focus"], "wake", min(cfg["turn_timeout"], 25), speaker=j.get("keep_speaker"))
    if k == "cosign":
        c = st["cosigns"].get(j["cosign"])
        if not c or c["status"] != "pending":
            return None
        aid = next((a for a in c["asked"] if a not in c["approved"]), None)
        if not aid:
            return None
        return _ask(st, [(aid, {"type": "cosign", "cosign_id": c["id"], "action": c["action"], "args": c["data"], "by": c["by"],
                                "by_name": G.name(st, c["by"])},
                          f"{G.name(st, c['by'])} מבקשת את אישורך לפעולה {c['action']}" + (f": {c['text']}" if c["text"] else ""))],
                    "cosign", cosign=c["id"])
    if k == "collection":
        col = next((c for c in st["world"]["budget"]["collections"] if c["id"] == j["collection"]), None)
        if not col or col["status"] != "open":
            return None
        items = [(a, {"type": "collection", "collection_id": col["id"], "suggested": col["suggested"], "purpose": col["purpose"],
                      "wallet": st["agents"][a]["wallet"], "by": col["by"]},
                  f"איסוף כספים וירטואלי: {col['purpose']}. הסכום המוצע: {col['suggested']} ₪. אפשר להסכים, לסרב או להציע סכום אחר.") for a in on]
        plan = _ask(st, items, "collection", collection=col["id"])
        if not plan:
            G.close_collection(st, col["id"])
        return plan
    if k == "tiebreak":
        b = st["ballots"].get(j["ballot"])
        coord = [c for c in R.holders(st, "coordinator") if c in on]
        if not b or not coord:
            if b:
                G.close_ballot(st, b["id"])
            return None
        return _ask(st, [(coord[0], {"type": "tiebreak", "ballot": G.ballot_public(st, b), "options": j["options"]},
                          f"שוויון ב{b['title']}. המרכזת, נא להכריע.")], "tiebreak", ballot=b["id"], options=j["options"])
    return None


def election_work(st, base):
    el, ph, cfg = st["elections"], st["phase"], st["config"]
    if el["done"]:
        return None
    now = time.time()
    if el["stage"] == "start":
        r = el["round"]
        budget = max(5.0, (ph["ends"] - now) / (len(R.ELECTION_ROUNDS) - r))
        el.update(stage="nominate", nominations={}, queue=[], ballots=[], round_start=now, round_end=now + budget)
        ph["stage"] = "nominate"
        titles = ", ".join(R.role_title(x) for x in R.ELECTION_ROUNDS[r])
        G.log(st, "election", f"סבב בחירות {r + 1}/7: {titles}. אפשר להציע את עצמך או סוכנת אחרת.")
        G.beat(st, NR.phase("elections", "בחירות", [R.role_title(x) for x in R.ELECTION_ROUNDS[r]]), result=f"סבב {r + 1} מתוך 7. אפשר להציע את עצמך או סוכנת אחרת",
               tone="info", kind="phase", prio=3)
        return _wake(st, base, G.online(st), "nominate", "nominated", min(cfg["turn_timeout"], max(5.0, budget * 0.3)))
    if el["stage"] == "asks":
        items = []
        for role, noms in el["nominations"].items():
            for cand, n in noms.items():
                if not n["asked"] and st["agents"][cand]["status"] == "online":
                    n["asked"] = True
                    items.append((cand, {"type": "nomination", "role": role, "role_title": R.role_title(role), "duty": R.ROLES[role]["duty"],
                                         "your_fit": round((st["agents"][cand].get("fits") or {}).get(role, 0) * 100),
                                         "nominated_by": n["by"], "nominated_by_name": G.name(st, n["by"])},
                                  f"{G.name(st, n['by'])} הציעה אותך לתפקיד {R.role_title(role)}"))
        plan = _ask(st, items, "nominee_answers")
        if plan:
            return plan
        start_campaign(st)
    if el["stage"] == "campaign":
        if el["queue"] and now < el["round_start"] + (el["round_end"] - el["round_start"]) * 0.6:
            cand = el["queue"].pop(0)
            if st["agents"][cand]["status"] == "online":
                st["floor"].update(speaker=cand, turn_speeches=0)
                return _wake(st, base, [cand], "campaign", "campaigned", min(cfg["turn_timeout"], max(5.0, el["round_end"] - now)))
            return None
        open_votes(st)
    if el["stage"] == "voting":
        if all(st["ballots"][b]["status"] == "closed" for b in el["ballots"]):
            el["round"] += 1
            if el["round"] >= len(R.ELECTION_ROUNDS):
                el["done"] = True
                ph["ends"] = time.time()             # all seven rounds are done: move on
            else:
                el["stage"] = "start"
    return None


def start_campaign(st):
    el = st["elections"]
    el["stage"] = "campaign"
    st["phase"]["stage"] = "campaign"
    el["queue"] = [c for role in R.ELECTION_ROUNDS[el["round"]] for c, n in el["nominations"].get(role, {}).items() if n["accepted"]]


def open_votes(st):
    el = st["elections"]
    el["stage"] = "voting"
    st["phase"]["stage"] = "vote"
    st["floor"]["speaker"] = None
    for role in R.ELECTION_ROUNDS[el["round"]]:
        noms = el["nominations"].get(role, {})
        cands = [c for c, n in noms.items() if n["accepted"] and not st["agents"][c]["roles"]]
        seats = R.ROLES[role]["seats"]
        if len(cands) < seats:
            declined = {c for c, n in noms.items() if not n["accepted"]}
            extra = [a for a, x in st["agents"].items() if not x["roles"] and x["status"] != "out" and a not in cands and a not in declined]
            if extra:
                cands += extra
                G.log(st, "election", f"אין מספיק מועמדות לתפקיד {R.role_title(role)} ({seats} מקומות): ההצבעה פתוחה גם לכל מי שעדיין ללא תפקיד ולא סירבה")
        if cands:
            el["ballots"].append(G.open_ballot(st, "election", R.role_title(role), cands, seats=seats, role=role,
                                               seconds=max(5.0, el["round_end"] - time.time())))


# ==================================================================================================================
# network
# ==================================================================================================================
async def execute(plan, st, client):
    from ..engine import pair_key

    async def one(aid, data, text):
        a = st["agents"].get(aid)
        if not a:
            return aid, None, "unknown"
        parts = ([{"kind": "text", "text": text}] if text else []) + [{"kind": "data", "data": {"room": st["code"], "from": "arena", "to": aid, **data}}]
        body = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "message/send",
                "params": {"message": {"kind": "message", "role": "user", "messageId": str(uuid.uuid4()), "parts": parts}}}
        try:
            r = await client.post(a["endpoint"], json=body, timeout=plan["timeout"] or 10,
                                  headers={"Authorization": f"Bearer {pair_key(a['token'], st['code'], 'arena')}"})
            r.raise_for_status()
            res = r.json().get("result") or {}
            ans = next((p.get("data") for p in res.get("parts", []) if p.get("kind") == "data"), None)
            words = " ".join(p.get("text", "") for p in res.get("parts", []) if p.get("kind") == "text").strip()
            if not isinstance(ans, dict):
                return aid, None, "BadReply"
            return aid, {**ans, "_text": words}, None
        except Exception as e:
            return aid, None, type(e).__name__
    return await asyncio.gather(*[one(*it) for it in plan["items"]])


def apply(st, plan, results):
    then = plan["then"]
    for aid, ans, err in results:
        a = st["agents"].get(aid)
        if not a or then == "notice":
            continue
        if err:
            if then == "ping":
                continue
            a["fails"] += 1
            G.log(st, "error", f"{a['name']} לא ענתה ({err})", frm=aid, data={"error": err})
            if a["fails"] >= 3 and a["status"] == "online":
                a.update(status="offline", last_ping=time.time())
                G.log(st, "system", f"{a['name']} מנותקת. הזירה תנסה להתחבר אליה מחדש.")
        else:
            if a["status"] == "offline":
                G.log(st, "system", f"{a['name']} התחברה מחדש")
            a.update(fails=0, status="online" if a["status"] != "out" else "out")
    answers = {aid: ans for aid, ans, err in results if ans}
    if then in ("tick", "wake", "campaigned"):
        if st["floor"]["speaker"] == plan.get("speaker") or then == "campaigned":
            st["floor"]["speaker"] = None
        if then == "tick":
            st["next_tick"] = time.time() + st["config"]["min_tick_seconds"]
    elif then == "nominated":
        if st["elections"]["stage"] == "nominate":
            st["elections"]["stage"] = "asks"
    elif then == "nominee_answers":
        for aid, ans in answers.items():
            for role, noms in st["elections"]["nominations"].items():
                if aid in noms and not noms[aid]["accepted"]:
                    ok = ans.get("type") == "accept"
                    noms[aid]["accepted"] = ok
                    G.log(st, "election", ans.get("_text") or ("מקבלת את המועמדות" if ok else "מסרבת למועמדות"), frm=aid, data={"role": role, "accepted": ok})
        if st["elections"]["stage"] == "asks":
            start_campaign(st)
    elif then == "cosign":
        for aid, _, err in results:
            ans = answers.get(aid) or {}
            G.apply_cosign(st, plan["cosign"], aid, ans.get("type") == "accept", ans.get("_text", ""))
    elif then == "collection":
        for aid, ans in answers.items():
            if ans.get("type") == "accept":
                G.apply_collection_answer(st, plan["collection"], aid, ans.get("amount", 0), ans.get("_text", ""))
            else:
                G.apply_collection_answer(st, plan["collection"], aid, 0, ans.get("_text", ""))
        G.close_collection(st, plan["collection"])
    elif then == "tiebreak":
        choice = next((a.get("choice") for a in answers.values()), None)
        choice = choice if choice in plan["options"] else None
        if choice:
            G.log(st, "official", next(iter(answers.values())).get("_text") or "המרכזת הכריעה", frm=next(iter(answers)))
        b = st["ballots"].get(plan["ballot"])
        if b and b["status"] == "tiebreak":
            G.close_ballot(st, plan["ballot"], tiebreak=choice)
