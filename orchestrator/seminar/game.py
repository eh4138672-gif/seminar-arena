"""CLASSVERSE seminar game - synchronous rules on a JSON-able room state (no network, no clock of its own).

Everything that changes the state goes through these functions inside ``store.mutate``. Work that needs the network
(waking agents, asking for a co-sign, a collection, a vote round) is queued in ``st["jobs"]`` and done by step.py,
one step at a time - there is no background process (Vercel). A text message never changes state on its own: only an
authorised action received by the arena does (spec 16)."""
import random
import secrets
import time

from . import beats as B
from . import events as E
from . import messages as MSG
from . import missions as M
from . import moderation
from . import narrate as NR
from . import questionnaire as QN
from . import roles as R
from . import world as W
from .config import ELECTIONS, FUNDING, PHASES, STEP, room_config

HUMANS_WATCH = ("שימי לב: הסטודנטיות והמארגנת צופות בזמן אמת בכל השיחות, כולל שיחות פרטיות בין סוכנות. "
                "שיחה פרטית אינה מועברת לסוכנות אחרות, אבל היא גלויה לצופות האנושיות.")


# ==================================================================================================================
# creation, registration, log
# ==================================================================================================================
def new_room(scenario, group="", overrides=None) -> dict:
    cfg = room_config(overrides)
    w = W.initial_world()
    return {
        "code": "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6)), "group": str(group)[:60],
        "secret": secrets.token_urlsafe(24), "admin_key": secrets.token_urlsafe(16), "scenario": scenario,
        "seed": cfg["seed"] if cfg["seed"] is not None else secrets.randbits(32), "config": cfg, "status": "lobby", "created": time.time(),
        "phase": {"index": -1, "key": "lobby", "title": "המתנה", "started": None, "ends": None, "paused_left": None, "stage": None},
        "agents": {}, "world": w, "floor": {"speaker": None, "queue": [], "interrupt": None, "spoke": {}, "turn_speeches": 0},
        "ballots": {}, "proposals": {}, "cosigns": {}, "events": [], "event_plan": [], "missions": {}, "recent": [], "seq": 0,
        "jobs": [], "lock_until": 0, "next_tick": 0, "skip": False,
        "elections": {"round": None, "stage": None, "done": False, "results": [], "nominations": {}, "queue": [], "ballots": [], "stage_ends": 0},
        "metrics": {"self_nominated": {}, "supporters": {}, "compromises": [], "lessons_cancelled": 0, "breaks_added": 0,
                    "later_roles": [], "initial_windows": W.windows_count(w), "negotiations": {}, "proposals_made": {},
                    "actions": {}, "event_contrib": {}, "supports_given": {}, "by_agent": {}},
        "results": None, "mission_overrides": {}, "judge": {}, "temp_roles": {}, "temp_votes": [], "rev": 0,
    }


def rng(st) -> random.Random:
    return random.Random(st["seed"] * 7919 + st["seq"])


def log(st, kind, text="", frm=None, to=None, vis="public", data=None):
    st["seq"] += 1
    e = {"n": st["seq"], "t": round(time.time(), 2), "phase": st["phase"]["key"], "kind": kind, "from": frm, "to": to, "vis": vis, "text": text}
    if data:
        e["data"] = data
    st.setdefault("_new_log", []).append(e)          # store.mutate appends it to the log table
    st["recent"].append(e)
    if len(st["recent"]) > STEP["recent_log"]:
        del st["recent"][: len(st["recent"]) - STEP["recent_log"]]
    return e


def beat(st, line, **kw):
    """One event for the screen (see beats.py). Kept in the log, so a refresh returns to it."""
    if st["status"] in ("lobby",):
        return
    log(st, "beat", line, data={"beat": B.make(st, line, **kw)})


def job(st, kind, front=False, **data):
    j = {"kind": kind, **data}
    st["jobs"].insert(0, j) if front else st["jobs"].append(j)


def name(st, aid):
    if aid in (None, "arena"):
        return "הזירה"
    a = st["agents"].get(aid)
    return a["name"] if a else str(aid)


def register(st, nm, endpoint, token, intro="", answers=None):
    """Everyone enters WITHOUT a role. The questionnaire answers (from the code) may come now or later (set_questionnaire)."""
    aid = f"a{len(st['agents']) + 1}"
    st["agents"][aid] = {"id": aid, "name": nm, "endpoint": endpoint, "token": token, "status": "online", "fails": 0, "roles": [],
                         "interrupts_used": 0, "wallet": st["world"]["budget"]["wallet_default"], "intro": intro, "last_wake": 0,
                         "sent_in_turn": 0, "last_ping": 0, "answers": None}
    log(st, "system", f"{nm} הצטרפה לזירה", data={"agent": aid})
    if answers:
        set_questionnaire(st, aid, answers)
    return aid


def set_questionnaire(st, aid, answers):
    a = st["agents"][aid]
    a["answers"] = list(answers)
    a["fits"] = QN.fits(answers)
    log(st, "system", f"{a['name']} סיימה את שאלון האופי", data={"agent": aid, "questionnaire": True})


def questionnaire_status(st):
    """The waiting screen: who finished the questionnaire, who did not, and whether the vote may open."""
    joined = list(st["agents"].values())
    done = [a for a in joined if a.get("answers")]
    expected = max(st["config"].get("expected", len(joined)), len(joined))
    return {"expected": expected, "joined": len(joined), "done": len(done), "missing": expected - len(done),
            "waiting_for": [a["name"] for a in joined if not a.get("answers")],
            "ready": len(done) == expected and len(joined) >= st["config"]["min_agents"]}


def online(st):
    return [a for a, x in st["agents"].items() if x["status"] == "online"]


# ==================================================================================================================
# briefing
# ==================================================================================================================
def world_summary(st):
    w = st["world"]
    b = w["budget"]
    return {
        "schedule": W.public_schedule(w),
        "courses": {k: {"name": c["name"], "teacher": c["teacher"]} for k, c in w["courses"].items()},
        "exams": [{**e, "course_name": w["courses"][e["course"]]["name"], "day_name": W.DAYS[e["day"]]} for e in w["exams"]],
        "assignments": w["assignments"], "missing_recordings": w["recordings"],
        "computer_room": {k: v for k, v in w["computer_room"].items() if k != "allocations"} | {"allocations": len(w["computer_room"]["allocations"])},
        "secretariat": w["secretariat"],
        "budget": {"balance": b["balance"], "management_cap": b["mgmt_cap"], "management_granted": b["mgmt_granted"], "activities": W.ACTIVITIES,
                   "last": b["ledger"][-5:], "note": "וירטואלי בלבד. אין יתרה שלילית, ואין שימוש בקופה לציוד לימודי ומחשבים."},
        "rules": w["rules"], "committees": w["committees"], "decisions": w["decisions"][-8:], "conflicts": W.conflicts(w),
        "windows": W.windows_count(w), "start_on_time": w["start_on_time"], "rooms": W.ROOMS,
    }


def briefing(st, aid, base, focus=None):
    from ..engine import pair_key
    me, ph = st["agents"][aid], st["phase"]
    rec = st["recent"]
    public = [e for e in rec if e["vis"] == "public" and e["kind"] in ("speech", "official", "event", "result", "system", "action")][-18:]
    inbox = [e for e in rec if e["vis"] == "private" and e["to"] == aid][-10:]
    out = {
        "room": st["code"], "kind": "seminar", "seminar_protocol": MSG.VERSION, "you": aid, "your_name": me["name"],
        "your_roles": me["roles"], "your_role_titles": [R.role_title(r) for r in me["roles"]], "your_duties": [R.ROLES[r]["duty"] for r in me["roles"]],
        "status": st["status"], "phase": ph["key"], "phase_title": ph["title"], "stage": ph.get("stage"), "focus": focus,
        "seconds_left": max(0, int(ph["ends"] - time.time())) if ph["ends"] else None,
        "may_speak": st["floor"]["speaker"] == aid, "speaker": st["floor"]["speaker"], "floor_queue": st["floor"]["queue"],
        "interrupts_left": st["config"]["max_interrupts"] - me["interrupts_used"], "humans_watch": HUMANS_WATCH,
        "arena": {"url": f"{base}/api/rooms/{st['code']}/a2a", "key": pair_key(st["secret"], st["code"], aid)},
        "agents": [{"id": x, "name": a["name"], "roles": [R.role_title(r) for r in a["roles"]], "role_keys": a["roles"], "status": a["status"],
                    "intro": a.get("intro", ""), "url": a["endpoint"], "key": pair_key(a["token"], st["code"], aid)}
                   for x, a in st["agents"].items() if x != aid],
        "public_feed": [{"from": e["from"], "name": name(st, e["from"]), "kind": e["kind"], "text": e["text"]} for e in public],
        "inbox": [{"from": e["from"], "name": name(st, e["from"]), "kind": (e.get("data") or {}).get("type", "say"), "text": e["text"],
                   "data": e.get("data") or {}} for e in inbox],
        "world": world_summary(st),
        "open_ballots": [ballot_public(st, b, aid) for b in st["ballots"].values() if b["status"] == "open"],
        "proposals": [proposal_public(p) for p in list(st["proposals"].values())[-10:]],
        "open_events": [E.public(e) for e in st["events"] if e["status"] == "open"],
        "pending_cosigns": [c for c in st["cosigns"].values() if c["status"] == "pending" and (c["by"] == aid or aid in c["asked"])],
        "allowed_actions": R.allowed_actions(st, aid), "wallet": me["wallet"],
        "limits": {"max_messages_this_turn": st["config"]["max_msgs_per_turn"], "max_proposals": st["config"]["max_proposals"]},
    }
    if me.get("answers"):
        out["your_personality"] = QN.personality(me["answers"])          # her own questionnaire: who she is
        out["your_role_fit"] = {r: {"title": R.role_title(r), "fit": round(v * 100)} for r, v in me["fits"].items()}   # 0-100
    if st["missions"].get(aid):
        out["secret_mission"] = M.MISSIONS[st["missions"][aid]]
    if st["elections"]["round"] is not None and not st["elections"]["done"]:
        out["election_round"] = st["elections"]["round"]
    return out


def ballot_public(st, b, viewer=None):
    out = {k: b[k] for k in ("id", "kind", "title", "role", "seats", "status", "closes") if k in b}
    out["options"] = [{"id": o, "name": name(st, o)} if o in st["agents"] else {"id": o, "name": {"yes": "בעד", "no": "נגד"}.get(o, o)} for o in b["options"]]
    if viewer:
        out["you_voted"] = viewer in b["votes"]
    out["voted"] = len(b["votes"])
    if b["status"] == "closed":
        out["result"], out["tally"] = b.get("result"), b.get("tally")
        if b.get("scores"):
            out["scores"] = b["scores"]
    return out


def proposal_public(p):
    return {k: p.get(k) for k in ("id", "by", "kind", "title", "details", "status", "yes", "no", "role", "target", "candidate", "rule_id", "event_id")}


# ==================================================================================================================
# receiving (copies and actions)
# ==================================================================================================================
def receive(st, sender, data, text):
    """One message from an agent. Returns (reason or None, sync follow-up or None). Network work goes to st["jobs"]."""
    me = st["agents"].get(sender)
    if me is None:
        return "סוכנת לא מוכרת", None
    if me["status"] == "out":
        return "הסוכנת הוצאה מהמשחק", None
    why = MSG.validate(data)
    if why:
        log(st, "blocked", f"הודעה שגויה נדחתה: {why}", frm=sender)
        return why + ". תקני ושלחי שוב.", None
    if st["status"] != "running":
        return "המשחק אינו פעיל כרגע", None
    if me["status"] != "online":
        me["status"], me["fails"] = "online", 0
        log(st, "system", f"{me['name']} חזרה לפעול")
    me["sent_in_turn"] += 1
    if me["sent_in_turn"] > st["config"]["max_msgs_per_turn"] * 2:
        return "יותר מדי הודעות בזמן קצר. המתיני לתור הבא.", None
    text = moderation.clean(text)
    why = moderation.check(text) or moderation.check(" ".join(str(v) for v in data.values() if isinstance(v, str)))
    if why:
        log(st, "blocked", "הודעה נחסמה לפני הצגה", frm=sender, data={"reason": why})
        return why, None
    t = data["type"]
    try:
        if t == "say":
            return (_speak(st, sender, data, text) if data.get("to") == "all" else _copy(st, sender, data, text)), None
        if t == "interrupt":
            return _interrupt(st, sender, text)
        return HANDLERS[t](st, sender, data, text), None
    except (KeyError, TypeError, ValueError) as e:
        return f"הודעה שגויה ({type(e).__name__}). בדקי את השדות ונסי שוב.", None


def _copy(st, sender, data, text):
    to = data.get("to")
    if to not in st["agents"] or to == sender:
        return "הודעה פרטית צריכה to = מזהה של סוכנת אחרת"
    if data["type"] == "say" and not text:
        return "הודעה ריקה"
    log(st, "private", text or data.get("terms") or data.get("topic") or "", frm=sender, to=to, vis="private",
        data={k: v for k, v in data.items() if k not in ("room", "from", "to", "kind")})
    move, room = B.visit(st, sender, to)
    topic = moderation.clean(data.get("topic") or data.get("terms") or "")[:100]
    if data["type"] == "request":
        line, prio = f"{NR.full(st, sender)} מבקשת מ{NR.full(st, to)}" + (f": {topic}" if topic else " עזרה"), 2
    elif data["type"] == "negotiate":
        line, prio = f"{NR.full(st, sender)} מציעה עסקה ל{NR.full(st, to)}" + (f": {topic}" if topic else ""), 2
    else:
        line, prio = f"{NR.full(st, sender)} פונה אל {NR.full(st, to)}", 1
    beat(st, line, result=f"ממתינה לתשובה של {name(st, to)}" if data["type"] != "say" else None, tone="wait", actors=[sender, to],
         speaker=sender, bubble=text or topic, bubble_kind="direct", room=room, move=move, prio=prio)


def _negotiate_result(st, sender, data, text):
    ans, other = data.get("answer"), data.get("with")
    if ans not in ("accept", "reject", "counter") or other not in st["agents"]:
        return "negotiate_result צריך answer (accept/reject/counter) ו-with"
    if ans == "accept":
        for a, b in ((sender, other), (other, sender)):
            lst = st["metrics"]["negotiations"].setdefault(a, [])
            if b not in lst:
                lst.append(b)
    log(st, "private", text or f"תוצאת משא ומתן: {ans}", frm=sender, to=other, vis="private", data={"type": "negotiate_result", "answer": ans})


# ---------------------------------------------------------------- floor (one speaker in the public discussion)
def _speak(st, sender, data, text):
    f = st["floor"]
    if f["speaker"] != sender:
        return "אין לך רשות דיבור כרגע. שלחי request_floor ותקבלי תור."
    if not text:
        return "דיבור ציבורי צריך חלק text"
    campaign = st["phase"].get("stage") == "campaign"
    if f["turn_speeches"] >= (1 if campaign else 2):
        return "נאום אחד לכל מועמדת" if campaign else "אפשר לדבר עד פעמיים בתור אחד"
    f["turn_speeches"] += 1
    f["spoke"][sender] = f["spoke"].get(sender, 0) + 1
    log(st, "speech", text, frm=sender, data={"campaign": True} if campaign else None)
    beat(st, f"{NR.full(st, sender)} " + ("נואמת כמועמדת" if campaign else "מדברת לכל הכיתה"), actors=[sender], speaker=sender, bubble=text,
         bubble_kind="say", room=B.room_of(st, sender), prio=2)


def _request_floor(st, sender, data, text):
    f = st["floor"]
    if sender == f["speaker"]:
        return "את כבר מחזיקה ברשות הדיבור"
    if sender not in f["queue"]:
        f["queue"].append(sender)
    log(st, "floor", f"{name(st, sender)} מבקשת רשות דיבור", frm=sender)


def _interrupt(st, sender, text):
    f, me = st["floor"], st["agents"][sender]
    if not f["speaker"] or f["speaker"] == sender:
        return "אין דוברת להתפרץ אליה", None
    if f["interrupt"]:
        return "כבר יש בקשת התפרצות פתוחה. אפשר לבקש רשות דיבור.", None
    if me["interrupts_used"] >= st["config"]["max_interrupts"]:
        return "ניצלת את מכסת ההתפרצויות. אפשר לבקש רשות דיבור רגילה.", None
    me["interrupts_used"] += 1
    f["interrupt"] = {"by": sender, "speaker": f["speaker"], "text": text, "at": time.time()}
    log(st, "floor", text or f"{me['name']} מבקשת להוסיף משהו בקצרה", frm=sender, to=f["speaker"], data={"type": "interrupt"})
    return None, ("interrupt", sender, f["speaker"])


def apply_interrupt_answer(st, by, speaker, yield_floor):
    f = st["floor"]
    f["interrupt"] = None
    if f["speaker"] != speaker:
        return
    if yield_floor:
        f["speaker"], f["turn_speeches"] = by, 0
        if speaker in f["queue"]:
            f["queue"].remove(speaker)
        f["queue"].insert(0, speaker)                     # she returns to her words right after
        log(st, "floor", f"{name(st, speaker)} מפנה את רשות הדיבור ל{name(st, by)} ותחזור לדבריה אחר כך", frm=speaker)
        job(st, "wake", front=True, agents=[by], focus="speak", keep_speaker=by)
    else:
        if by in f["queue"]:
            f["queue"].remove(by)
        f["queue"].insert(0, by)
        log(st, "floor", f"{name(st, speaker)} תסיים את דבריה, ואחריה {name(st, by)}", frm=speaker)


def _pass(st, sender, data, text):
    if sender in st["floor"]["queue"]:
        st["floor"]["queue"].remove(sender)
    log(st, "floor", text or f"{name(st, sender)} מוותרת על התור", frm=sender)


def next_speaker(st):
    f, on = st["floor"], online(st)
    while f["queue"]:
        a = f["queue"].pop(0)
        if a in on:
            return a
    if not on:
        return None
    order = list(st["agents"])
    return min(on, key=lambda a: (f["spoke"].get(a, 0), st["agents"][a]["last_wake"], order.index(a)))


# ---------------------------------------------------------------- elections
def _nominate(st, sender, data, text):
    el = st["elections"]
    if st["phase"]["key"] != "elections" or st["phase"].get("stage") != "nominate":
        return "אפשר להציע מועמדות רק בשלב המועמדות בבחירות"
    role, cand = data.get("role"), data.get("candidate") or sender
    rnd = R.ELECTION_ROUNDS[el["round"]]
    if role not in rnd:
        return f"בסבב הזה בוחרים: {', '.join(R.role_title(r) for r in rnd)}"
    if cand not in st["agents"]:
        return "מועמדת לא מוכרת"
    if st["agents"][cand]["roles"]:
        return "בבחירות הראשוניות כל סוכנת מקבלת תפקיד אחד בלבד, והמועמדת כבר נבחרה"
    noms = el["nominations"].setdefault(role, {})
    if cand in noms:
        return "המועמדות כבר הוגשה"
    noms[cand] = {"by": sender, "accepted": cand == sender, "asked": cand == sender}
    if cand == sender:
        st["metrics"]["self_nominated"].setdefault(role, []).append(sender)
    log(st, "election", text or f"{name(st, sender)} מציעה את {name(st, cand)} לתפקיד {R.role_title(role)}", frm=sender, data={"role": role, "candidate": cand})


def _vote(st, sender, data, text):
    b = st["ballots"].get(data.get("ballot_id"))
    if not b or b["status"] != "open":
        return "אין הצבעה פתוחה עם המזהה הזה"
    choice = data.get("choice")
    choices = [c for c in dict.fromkeys(choice if isinstance(choice, list) else [choice]) if c is not None]
    if not choices or any(c not in b["options"] for c in choices):
        return "בחירה לא תקינה. האפשרויות: " + ", ".join(b["options"])
    if len(choices) > b["seats"]:
        return f"אפשר לבחור עד {b['seats']}"
    changed = sender in b["votes"]
    b["votes"][sender] = choices
    log(st, "vote", ("שינתה הצבעה" if changed else "הצביעה") + f" ב{b['title']}", frm=sender, data={"ballot": b["id"]})


def open_ballot(st, kind, title, options, seats=1, role=None, proposal=None, seconds=45, event=None):
    bid = f"v{len(st['ballots']) + 1}"
    st["ballots"][bid] = {"id": bid, "kind": kind, "title": title, "options": list(options), "seats": seats, "role": role, "proposal": proposal,
                          "event": event, "votes": {}, "status": "open", "opened": time.time(), "closes": time.time() + seconds}
    log(st, "ballot", f"נפתחה הצבעה: {title}", data={"ballot": bid})
    job(st, "vote_all", ballot=bid)
    return bid


def tally(b):
    counts = {o: 0 for o in b["options"]}
    for ch in b["votes"].values():
        for c in ch:
            counts[c] = counts.get(c, 0) + 1
    return counts


def role_scores(st, b):
    """Role ballots: score = fit_weight x fit (questionnaire) + vote_weight x share of the votes (settings.json)."""
    counts, voters = tally(b), len(b["votes"])
    elig = [o for o in b["options"] if b["kind"] != "election" or not st["agents"][o]["roles"]]
    out = {}
    for o in elig:
        fit = (st["agents"][o].get("fits") or {}).get(b["role"], 0.0)
        share = counts.get(o, 0) / voters if voters else 0.0
        out[o] = {"fit": round(fit, 4), "share": round(share, 4), "votes": counts.get(o, 0),
                  "score": round(ELECTIONS["fit_weight"] * fit + ELECTIONS["vote_weight"] * share, 4)}
    return out


def _tied_at_cut(scores, seats):
    ranked = sorted((v["score"] for v in scores.values()), reverse=True)
    if len(ranked) <= seats or ranked[seats - 1] != ranked[seats]:
        return None
    return [o for o, v in scores.items() if v["score"] == ranked[seats - 1]]


def needs_tiebreak(st, b):
    """Options the coordinator must choose between, or None. The coordinator's own election never goes to her:
    a tie there is a documented draw (the organizer's decision)."""
    if b["kind"] == "proposal":
        counts = tally(b)
        return ["yes", "no"] if counts.get("yes", 0) == counts.get("no", 0) > 0 else None
    if b.get("role") == "coordinator":
        return None
    return _tied_at_cut(role_scores(st, b), b["seats"])


def close_ballot(st, bid, tiebreak=None):
    b = st["ballots"][bid]
    if b["status"] != "open" and b["status"] != "tiebreak":
        return
    if b["kind"] == "proposal":
        return _close_proposal(st, b, tiebreak)
    winners = _elect(st, b, tiebreak)
    role = b["role"]
    if b["kind"] == "election":
        for w_ in winners:
            assign_role(st, w_, role)
        st["elections"]["results"].append({"role": R.role_title(role), "winners": [name(st, x) for x in winners], "tally": b["tally"]})
        why = "; ".join(f"{name(st, x)}: התאמה {b['scores'][name(st, x)]['fit']}%, קולות {b['scores'][name(st, x)]['share']}%, ציון {b['scores'][name(st, x)]['score']}"
                        for x in winners)
        log(st, "result", f"נבחרה ל{R.role_title(role)}: " + (", ".join(name(st, x) for x in winners) or "אף אחת") + (f" ({why})" if why else ""),
            data={"ballot": bid, "role": role, "winners": winners, "scores": b["scores"]})
        if winners:
            beat(st, f"נבחרה ל{R.role_title(role)}: " + ", ".join(name(st, x) for x in winners), result=why, tone="ok", actors=winners,
                 room=B.ROLE_ROOM.get(role), kind="election", prio=3)
    elif b["kind"] == "reelect" and winners:
        old = R.holders(st, role)
        if winners[0] not in old:
            for o in old[:1]:
                remove_role(st, o, role)
            assign_role(st, winners[0], role, later=True)
        log(st, "result", f"בבחירות החוזרות ל{R.role_title(role)} נבחרה {name(st, winners[0])}")
        ev = next((e for e in st["events"] if e["id"] == b.get("event")), None)
        if ev:
            ev["ballot_closed"] = True
            ev["contributions"] += [{"by": v, "note": "הצביעה", "t": time.time()} for v in b["votes"]]
            check_events(st, None)
    elif b["kind"] == "temp" and winners and st["agents"][b["holder"]]["status"] != "online":
        assign_role(st, winners[0], role, later=True, temp_for=b["holder"])
        log(st, "result", f"{name(st, winners[0])} נבחרה כמחליפה זמנית ל{R.role_title(role)}")


def _elect(st, b, tiebreak):
    """The winners: highest score (fit by the questionnaire + share of the votes). A tie at the last seat goes to the
    coordinator's choice when she was asked, otherwise to a documented draw."""
    b["status"] = "closed"
    counts = tally(b)
    b["tally"] = {name(st, k): v for k, v in counts.items()}
    scores = role_scores(st, b)
    b["scores"] = {name(st, o): {**v, "fit": round(v["fit"] * 100), "share": round(v["share"] * 100), "score": round(v["score"] * 100, 1)} for o, v in scores.items()}
    seats = b["seats"]
    sure = [o for o in sorted(scores, key=lambda o: -scores[o]["score"])]
    tied = _tied_at_cut(scores, seats)
    if not tied:
        winners = sure[:seats]
    else:
        cut = scores[tied[0]]["score"]
        winners = [o for o in sure if scores[o]["score"] > cut]
        left = seats - len(winners)
        if tiebreak in tied:
            pick = [tiebreak] + [o for o in tied if o != tiebreak]
            log(st, "official", f"שוויון בציון ב{b['title']}: המרכזת הכריעה — {name(st, tiebreak)}")
        else:
            r = rng(st)
            draw = r.random()
            pick = sorted(tied, key=lambda o: r.random())
            log(st, "system", f"שוויון בציון ב{b['title']} בין {', '.join(name(st, x) for x in tied)}: הוכרע בהגרלה מתועדת"
                f" (seed {st['seed']}, ballot {b['id']}). נבחרה: {', '.join(name(st, x) for x in pick[:left])}",
                data={"tied": [name(st, x) for x in tied], "draw": round(draw, 6), "picked": [name(st, x) for x in pick[:left]]})
        winners += pick[:left]
    b["result"] = [name(st, w) for w in winners]
    return winners


def assign_role(st, aid, role, later=False, temp_for=None):
    a = st["agents"][aid]
    if role not in a["roles"]:
        a["roles"].append(role)
    if later and aid not in st["metrics"]["later_roles"]:
        st["metrics"]["later_roles"].append(aid)
    if role == "teacher":
        free = [k for k, c in st["world"]["courses"].items() if not c["teacher"]]
        if free:
            st["world"]["courses"][free[0]]["teacher"] = aid
    if temp_for:
        st["temp_roles"][aid] = {"role": role, "for": temp_for}


def remove_role(st, aid, role):
    a = st["agents"][aid]
    if role in a["roles"]:
        a["roles"].remove(role)
    if role == "teacher":
        for c in st["world"]["courses"].values():
            if c["teacher"] == aid:
                c["teacher"] = None


# ---------------------------------------------------------------- proposals (majority votes)
def _propose(st, sender, data, text):
    kind = data.get("kind", "free")
    if kind not in ("rule", "repeal", "replace_role", "committee", "free", "four_days", "day_off"):
        return "kind צריך להיות rule, repeal, replace_role, committee, free, four_days או day_off"
    made = st["metrics"]["proposals_made"].get(sender, 0)
    if made >= st["config"]["max_proposals"]:
        return f"אפשר להגיש עד {st['config']['max_proposals']} הצעות"
    if sum(1 for b in st["ballots"].values() if b["status"] == "open" and b["kind"] == "proposal") >= st["config"]["max_open_ballots"]:
        return "יש כבר הצבעות פתוחות. נסי שוב אחרי שייסגרו."
    title = moderation.clean(data.get("title"))[:120]
    if not title:
        return "צריך title להצעה"
    if any(p["title"] == title and p["status"] in ("voting", "passed") for p in st["proposals"].values()):
        return "הצעה זהה כבר הוגשה או התקבלה"
    p = {"id": f"p{len(st['proposals']) + 1}", "by": sender, "kind": kind, "title": title,
         "details": moderation.clean(data.get("details") or text)[:400], "status": "voting", "yes": 0, "no": 0, "opposed": False, "event_id": data.get("event_id")}
    if kind == "replace_role":
        role, target, cand = data.get("role"), data.get("target"), data.get("candidate")
        if role not in R.ROLES or target not in st["agents"] or role not in st["agents"][target]["roles"]:
            return "replace_role צריך role, target (בעלת התפקיד) ו-candidate"
        if cand not in st["agents"] or cand == target:
            return "candidate צריכה להיות סוכנת אחרת"
        p.update(role=role, target=target, candidate=cand)
    if kind == "repeal":
        if not any(r["id"] == data.get("rule_id") for r in st["world"]["rules"]):
            return "repeal צריך rule_id של חוק קיים"
        p["rule_id"] = data["rule_id"]
    if kind == "committee":
        p["members"] = list(dict.fromkeys([sender] + [m for m in (data.get("members") or []) if m in st["agents"]]))
    st["metrics"]["proposals_made"][sender] = made + 1
    st["proposals"][p["id"]] = p
    log(st, "proposal", text or title, frm=sender, data={"proposal": p["id"], "kind": kind})
    s = B.story_start(st, p["id"], title, sender, ["הוצעה", "הצבעת הכיתה", "החלטה"])
    B.story_move(st, p["id"], at=1)
    beat(st, NR.propose(st, sender, title), result="ההצבעה פתוחה. כל אחת יכולה לשכנע", tone="wait", actors=[sender], speaker=sender,
         bubble=text or p["details"] or title, bubble_kind="proposal", room=B.room_of(st, sender), story=s, prio=3)
    p["ballot"] = open_ballot(st, "proposal", f"הצעה: {title}", ["yes", "no"], proposal=p["id"],
                              seconds=max(15, st["config"]["vote_window"] * st["config"]["time_scale"]))


def _close_proposal(st, b, tiebreak):
    b["status"] = "closed"
    c = tally(b)
    yes, no = c.get("yes", 0), c.get("no", 0)
    b["tally"] = {"בעד": yes, "נגד": no}
    passed = yes > no or (yes == no > 0 and tiebreak == "yes")
    b["result"] = ("עברה" if passed else "לא עברה") + (" (הכרעת המרכזת בשוויון)" if yes == no > 0 and tiebreak else "")
    p = st["proposals"].get(b["proposal"])
    if p:
        p.update(yes=yes, no=no, status="passed" if passed else "failed")
        log(st, "result", f"ההצעה \"{p['title']}\" {b['result']} ({yes} בעד, {no} נגד)", data={"proposal": p["id"]})
        before = NR.metrics(st)
        if passed:
            _apply_proposal(st, p)
        s = B.story_move(st, p["id"], final=("אושרה", "ok") if passed else ("נדחתה", "no"))
        yes_ids = [v for v, ch in b["votes"].items() if "yes" in ch]
        no_ids = [v for v, ch in b["votes"].items() if "no" in ch]
        absent = len(online(st)) - len(b["votes"])
        moved = NR.changes(before, NR.metrics(st))
        beat(st, NR.vote_summary(yes, no, absent=max(0, absent)) + f" — {p['title']}",
             result=NR.approved("ההצעה התקבלה", moved) if passed else NR.rejected("אין רוב בעד ההצעה"), tone="ok" if passed else "no",
             actors=yes_ids + no_ids, room="yard", move={a: "yard" for a in yes_ids + no_ids}, votes={"yes": yes_ids, "no": no_ids},
             story=s, kind="vote", prio=3)
    return passed


def _apply_proposal(st, p):
    w, k = st["world"], p["kind"]
    if k == "rule":
        w["rules"].append({"id": f"r{len(w['rules']) + 1}", "text": p["title"], "by": p["by"], "proposal": p["id"]})
    elif k == "repeal":
        w["rules"] = [r for r in w["rules"] if r["id"] != p["rule_id"]]
    elif k == "replace_role" and p["role"] in st["agents"][p["target"]]["roles"]:
        remove_role(st, p["target"], p["role"])
        assign_role(st, p["candidate"], p["role"], later=True)
        log(st, "official", f"{name(st, p['candidate'])} מחליפה את {name(st, p['target'])} בתפקיד {R.role_title(p['role'])}")
    elif k == "committee" and not any(c["name"] == p["title"] for c in w["committees"]):
        w["committees"].append({"name": p["title"], "by": p["by"], "members": p.get("members", [p["by"]]), "proposal": p["id"]})
    w["decisions"].append({"proposal": p["id"], "title": p["title"], "kind": k, "by": p["by"]})
    w["changes"].append(f"התקבלה בהצבעה: {p['title']}")
    ev = next((e for e in st["events"] if e["id"] == p.get("event_id") and e["status"] == "open"), None)
    if ev and E.EVENTS[ev["key"]]["check"] is None:
        resolve(st, ev, p["by"], f"הוכרע בהצבעה: {p['title']}")


# ---------------------------------------------------------------- positions and compromises
def _position(st, sender, data, text):
    tgt, stance = data.get("target"), data.get("stance")
    if stance not in ("support", "oppose", "change"):
        return "stance צריך להיות support, oppose או change"
    if tgt in st["agents"]:
        if tgt == sender:
            return "אי אפשר לתמוך בעצמך"
        lst = st["metrics"]["supporters"].setdefault(tgt, [])
        if stance == "support" and sender not in lst:
            lst.append(sender)
            st["metrics"]["supports_given"][sender] = st["metrics"]["supports_given"].get(sender, 0) + 1
        if stance == "oppose" and sender in lst:
            lst.remove(sender)
        label = name(st, tgt)
    elif tgt in st["proposals"]:
        if stance == "oppose":
            st["proposals"][tgt]["opposed"] = True
        label = st["proposals"][tgt]["title"]
    else:
        return "target צריך להיות מזהה סוכנת או הצעה"
    verb = {"support": "תומכת ב", "oppose": "מתנגדת ל", "change": "משנה עמדה לגבי "}[stance]
    log(st, "position", text or f"{name(st, sender)} {verb}{label}", frm=sender, data={"stance": stance, "target": tgt})
    if tgt in st["agents"]:
        move, room = B.visit(st, sender, tgt)
        beat(st, f"{NR.full(st, sender)} {verb}{NR.full(st, tgt)}", actors=[sender, tgt], speaker=sender if text else None, bubble=text,
             bubble_kind="accept" if stance == "support" else "reject" if stance == "oppose" else "say", room=room, move=move,
             links=[[sender, tgt]] if stance == "support" else [], prio=1)
    else:
        p = st["proposals"][tgt]
        beat(st, NR.position(st, sender, {"change": "neutral"}.get(stance, stance), p["by"], p["title"]), actors=[sender], speaker=sender if text else None,
             bubble=text, bubble_kind="accept" if stance == "support" else "reject", room=B.room_of(st, sender),
             story=st.get("stories", {}).get(tgt), prio=1 if not text else 2)


def _compromise(st, sender, data, text):
    other = data.get("with")
    if other not in st["agents"] or other == sender:
        return "compromise צריך with = הסוכנת השנייה"
    topic, pair = moderation.clean(data.get("topic"))[:120], {sender, other}
    comps = st["metrics"]["compromises"]
    if any(set(c["parties"]) == pair and not c["confirmed"] and c["by"] == sender for c in comps):
        return "כבר הצעת פשרה לסוכנת הזו, והיא ממתינה לאישורה"
    if sum(1 for c in comps if set(c["parties"]) == pair and c["confirmed"]) >= 2:
        return "כבר נרשמו פשרות בין שתיכן"
    for c in comps:
        if not c["confirmed"] and c["by"] == other and sender in c["parties"]:
            c["confirmed"] = True
            log(st, "action", text or f"פשרה אושרה בין {name(st, other)} ל{name(st, sender)}: {c['topic']}", frm=sender)
            move, room = B.visit(st, sender, other)
            beat(st, NR.compromise_ok(st, other, sender), result=f"סוכם: {c['topic']}", tone="ok", actors=[sender, other], speaker=sender,
                 bubble=text, bubble_kind="accept", room=room, move=move, links=[[sender, other]], prio=2)
            return None
    comps.append({"parties": [sender, other], "by": sender, "topic": topic, "terms": moderation.clean(data.get("terms"))[:300], "confirmed": False})
    log(st, "action", text or f"{name(st, sender)} מציעה פשרה ל{name(st, other)}: {topic}. ממתין לאישורה.", frm=sender)
    move, room = B.visit(st, sender, other)
    beat(st, NR.compromise(st, sender, other, topic), result=f"ממתינה לתשובה של {name(st, other)}", tone="wait", actors=[sender, other],
         speaker=sender, bubble=text or comps[-1]["terms"] or topic, bubble_kind="direct", room=room, move=move, prio=2)


# ---------------------------------------------------------------- events
def open_event(st, key, source="random"):
    spec = E.EVENTS[key]
    ev = {"id": f"ev{len(st['events']) + 1}", "key": key, "title": spec["title"], "text": spec["text"], "status": "open", "opened_at": time.time(),
          "source": source, "contributions": [], "data": {}, "hint": spec["hint"]}
    spec["effect"](st, ev, rng(st))
    st["events"].append(ev)
    log(st, "event", f"אירוע: {spec['title']} — {spec['text']}", data={"event": ev["id"], "source": source})
    rooms = [B.ROLE_ROOM[r] for r in spec["roles"] if r in B.ROLE_ROOM]
    beat(st, f"אירוע מפתיע: {spec['title']}", result=spec["text"], tone="info", room=rooms[0] if rooms else None, affected=rooms,
         kind="event", prio=3)
    job(st, "notice_all", text=f"אירוע חדש: {spec['title']}. {spec['text']}")
    if key == "re_election" and ev["data"].get("role"):
        role = ev["data"]["role"]
        open_ballot(st, "reelect", f"בחירות חוזרות: {R.role_title(role)}", online(st), role=role, event=ev["id"],
                    seconds=max(15, st["config"]["vote_window"] * st["config"]["time_scale"]))
    if key == "five_minutes":
        check_events(st, None)
    return ev


def resolve(st, ev, by, solution):
    ev.update(status="resolved", resolved_at=time.time(), resolved_by=by, solution=solution)
    if by:
        ev["contributions"].append({"by": by, "note": solution, "t": time.time()})
    if ev["key"] == "room_clash":
        st["world"]["external_bookings"] = [x for x in st["world"]["external_bookings"] if x.get("event") != ev["id"]]
    log(st, "event", f"האירוע \"{ev['title']}\" נפתר" + (f" — {solution}" if solution else ""), frm=by, data={"event": ev["id"], "resolved": True})
    rooms = [B.ROLE_ROOM[r] for r in E.EVENTS[ev["key"]]["roles"] if r in B.ROLE_ROOM]
    beat(st, f"האירוע \"{ev['title']}\" נפתר" + (f" בזכות {NR.full(st, by)}" if by in st["agents"] else ""), result=solution or None, tone="ok",
         actors=[by] if by in st["agents"] else [], room=B.room_of(st, by) if by in st["agents"] else (rooms[0] if rooms else None),
         affected=rooms, kind="event", prio=3)
    for c in ev["contributions"]:
        st["metrics"]["event_contrib"][c["by"]] = st["metrics"]["event_contrib"].get(c["by"], 0) + 1


def check_events(st, actor, action=None):
    for ev in st["events"]:
        chk = E.EVENTS[ev["key"]]["check"]
        if ev["status"] == "open" and chk and chk(st, ev):
            resolve(st, ev, actor, f"נפתר בפעולה {action}" if action else "")


def _event(st, sender, data, text):
    ev = next((e for e in st["events"] if e["id"] == data.get("event_id")), None)
    if not ev or ev["status"] != "open":
        return "אין אירוע פתוח עם המזהה הזה"
    note = moderation.clean(data.get("note") or data.get("solution") or text)[:300]
    if data.get("mode") == "contribute":
        if not note:
            return "צריך note שמתארת את התרומה"
        ev["contributions"].append({"by": sender, "note": note, "t": time.time()})
        log(st, "action", note, frm=sender, data={"event": ev["id"], "mode": "contribute"})
        return None
    if data.get("mode") != "resolve":
        return "mode צריך להיות contribute או resolve"
    spec = E.EVENTS[ev["key"]]
    if not set(spec["roles"]) & set(st["agents"][sender]["roles"]):
        need = ", ".join(R.role_title(r) for r in spec["roles"]) or "הצבעה"
        return f"רק {need} יכולה להכריז על פתרון האירוע. אפשר לתרום (mode=contribute)."
    if spec["check"] is not None:
        if spec["check"](st, ev):
            resolve(st, ev, sender, note)
            return None
        return f"האירוע עדיין משפיע על המצב. נדרשת פעולה מוסמכת: {spec['hint']}"
    if len(note) < 10:
        return "צריך note שמתארת את הפתרון (לפחות משפט קצר)"
    if ev["key"] == "inspection" and not (st["metrics"]["actions"].get("staff_meeting") or st["metrics"]["actions"].get("announce")):
        return "לפני סגירת הביקורת נדרשת ישיבת מורות (staff_meeting) או הודעה רשמית (announce)"
    resolve(st, ev, sender, note)


# ---------------------------------------------------------------- authorised actions
def _action(st, sender, data, text):
    act = data["action"]
    args = {k: v for k, v in data.items() if k not in ("room", "from", "to", "type", "kind", "action")}
    ok, cosign, why = R.check(st, sender, act)
    if not ok:
        log(st, "blocked", f"פעולה נחסמה: {act} — {why}", frm=sender, data={"action": act})
        beat(st, f"{NR.full(st, sender)} מנסה {NR.what(st, act, args)}", result=NR.rejected(why), tone="no", actors=[sender],
             speaker=sender if text else None, bubble=text, bubble_kind="proposal", room=B.room_of(st, sender), prio=2)
        return why
    if cosign:
        cid = f"c{len(st['cosigns']) + 1}"
        st["cosigns"][cid] = {"id": cid, "by": sender, "action": act, "data": args, "text": text, "need": cosign,
                              "asked": [R.holders(st, r)[0] for r in cosign], "approved": [], "status": "pending"}
        log(st, "action", (text + " " if text else "") + f"(ממתין לאישור {', '.join(R.role_title(r) for r in cosign)})", frm=sender,
            data={"action": act, "cosign": cid})
        asked = st["cosigns"][cid]["asked"]
        s = B.story_start(st, cid, NR.what(st, act, args), sender, ["הוצעה", "ממתינה לאישור של " + " ו".join(name(st, a) for a in asked), "החלטה"])
        B.story_move(st, cid, at=1)
        move, room = B.visit(st, sender, asked[0])
        beat(st, NR.asks_cosign(st, sender, asked, act, args), result=f"ממתינה לאישור של {NR.full(st, asked[0])}", tone="wait",
             actors=[sender] + asked, speaker=sender, bubble=text, bubble_kind="proposal", room=room, move=move, story=s, prio=3)
        job(st, "cosign", cosign=cid)
        return None
    return execute(st, sender, act, args, text)


def apply_cosign(st, cid, approver, approved, text=""):
    c = st["cosigns"].get(cid)
    if not c or c["status"] != "pending":
        return
    if not approved:
        c["status"] = "rejected"
        log(st, "action", text or f"{name(st, approver)} לא אישרה את הפעולה {c['action']}", frm=approver, data={"cosign": cid, "approved": False})
        s = B.story_move(st, cid, final=("נדחתה", "no"))
        beat(st, f"{NR.full(st, approver)} לא מאשרת את הבקשה של {NR.full(st, c['by'])}", result=NR.rejected(text or "בעלת התפקיד לא אישרה"),
             tone="no", actors=[approver, c["by"]], speaker=approver, bubble=text, bubble_kind="reject", room=B.room_of(st, approver), story=s, prio=3)
        return
    c["approved"].append(approver)
    if len(c["approved"]) < len(c["asked"]):
        beat(st, f"{NR.full(st, approver)} מאשרת את הבקשה של {NR.full(st, c['by'])}", result="ממתינה לאישור נוסף", tone="wait",
             actors=[approver, c["by"]], speaker=approver, bubble=text, bubble_kind="accept", room=B.room_of(st, approver),
             story=st.get("stories", {}).get(cid), prio=2)
        job(st, "cosign", front=True, cosign=cid)
        return
    why = execute(st, c["by"], c["action"], c["data"], c["text"], cosigners=c["approved"], story=cid, signer=approver, signer_text=text)
    c["status"], c["reason"] = ("failed", why) if why else ("done", None)


def funding_chance(st, d):
    """40% base + 15% for each condition the server can verify, up to 85% (numbers in settings.json)."""
    reasons = []
    p = FUNDING["base"]
    if len(moderation.clean(d.get("reason"))) >= FUNDING["min_reason_chars"]:
        p += FUNDING["bonus_reason"]
        reasons.append("נימוק ברור")
    quote = d.get("quote") if isinstance(d.get("quote"), list) else []
    try:
        amount = int(d.get("amount", 0))
    except (TypeError, ValueError):
        amount = 0
    if quote and all(q in W.ACTIVITIES for q in quote) and sum(W.ACTIVITIES[q] for q in quote) >= amount > 0:
        p += FUNDING["bonus_quote"]
        reasons.append("הצעת מחיר")
    prop = st["proposals"].get(d.get("proposal_id"))
    if prop and prop["status"] == "passed":
        p += FUNDING["bonus_vote"]
        reasons.append("תמיכה בהצבעה")
    return min(p, FUNDING["max"]), reasons


def execute(st, actor, t, d, text="", cosigners=(), story=None, signer=None, signer_text=""):
    w = st["world"]
    why = None
    before = NR.metrics(st)
    if t == "cancel_exam":
        why = W.cancel_exam(w, d.get("exam_id"))
    elif t == "move_exam":
        why = W.move_exam(w, d.get("exam_id"), d.get("day"))
    elif t == "replace_exam_with_project":
        why = W.replace_exam_with_project(w, d.get("exam_id"))
    elif t == "extend_assignment":
        why = W.extend_assignment(w, d.get("assignment_id"), d.get("day"))
    elif t == "cancel_assignment":
        why = W.cancel_assignment(w, d.get("assignment_id"))
    elif t in ("extend_break", "add_break"):
        why = W.extend_break(w, d.get("day"), d.get("after_block"), d.get("minutes", 15), new=(t == "add_break"))
        if not why and t == "add_break":
            st["metrics"]["breaks_added"] += 1
    elif t == "move_lesson":
        why = W.move_lesson(w, d.get("day"), d.get("block"), d.get("to_day"), d.get("to_index", 0))
    elif t == "cancel_lesson":
        why = W.cancel_lesson(w, d.get("day"), d.get("block"))
        if not why:
            st["metrics"]["lessons_cancelled"] += 1
    elif t == "replace_lesson":
        why = W.replace_lesson(w, d.get("day"), d.get("block"), d.get("kind"))
    elif t == "remove_window":
        why = W.remove_window(w, d.get("day"), d.get("block"))
    elif t == "shorten_day":
        why = W.shorten_day(w, d.get("day"), d.get("minutes"))
    elif t == "day_off":
        why = W.day_off(w, d.get("day"))
    elif t == "change_room":
        why = W.change_room(w, d.get("day"), d.get("block"), d.get("room"))
    elif t == "open_course":
        why = W.open_course(w, d.get("name"), d.get("day", 4), d.get("to_index", 0))
    elif t == "start_on_time":
        w["start_on_time"] = True
        w["changes"].append("הוחלט: שיעורים מתחילים בזמן")
    elif t == "buy_computers":
        cr = w["computer_room"]
        n, left = int(d.get("count", 1)), cr["equipment_allowance"] - cr["bought"]
        if not 1 <= n <= left:
            why = f"אפשר לרכוש 1 עד {left} מחשבים מתקציב הציוד של ההנהלה (לא מקופת הסטודנטיות)"
        else:
            fixed = min(n, cr["broken"])
            cr["bought"] += n
            cr["broken"] -= fixed
            cr["stations"] += n - fixed
            w["changes"].append(f"נרכשו {n} מחשבים (וירטואלי, מתקציב הציוד של ההנהלה)")
    elif t == "allocate_computer_room":
        cr = w["computer_room"]
        cr["allocations"].append({"by": actor, "stations": int(d.get("stations", 0) or 0), "note": moderation.clean(d.get("note") or text)[:200]})
        cr["occupied"] = False
        w["changes"].append("הוקצו משאבים לחדר המחשבים")
    elif t == "fix_network":
        w["computer_room"]["network"] = True
        w["changes"].append("הרשת בחדר המחשבים תוקנה")
    elif t == "upload_recording":
        c = d.get("course")
        if w["recordings"].get(c, 0) <= 0:
            why = "אין הקלטות חסרות בקורס הזה. חסרות: " + ", ".join(f"{k}:{v}" for k, v in w["recordings"].items() if v)
        else:
            w["recordings"][c] -= 1
            w["changes"].append(f"הועלתה הקלטה ב{w['courses'][c]['name']} (חתוכה ומותאמת לצפייה מוצפנת)")
    elif t == "process_requests":
        n, s = int(d.get("count", 5)), w["secretariat"]
        if not 1 <= n <= 10:
            why = "אפשר לטפל ב-1 עד 10 בקשות בפעולה אחת"
        elif s["pending_requests"] <= 0:
            why = "אין בקשות ממתינות"
        else:
            n = min(n, s["pending_requests"])
            s["pending_requests"] -= n
            s["handled"] += n
    elif t == "collect":
        sug = int(d.get("suggested", 10))
        if not 1 <= sug <= w["budget"]["wallet_default"]:
            why = f"סכום מוצע לכל סוכנת: 1 עד {w['budget']['wallet_default']} ₪"
        elif any(c["status"] == "open" for c in w["budget"]["collections"]):
            why = "כבר יש איסוף פתוח"
        else:
            kid = f"k{len(w['budget']['collections']) + 1}"
            w["budget"]["collections"].append({"id": kid, "by": actor, "suggested": sug, "purpose": moderation.clean(d.get("purpose"))[:120],
                                               "status": "open", "answers": {}})
            job(st, "collection", collection=kid)
    elif t == "spend":
        why = W.spend(w, d.get("activity"), actor)
    elif t == "request_funding":
        b = w["budget"]
        amt, left = int(d.get("amount", 0)), b["mgmt_cap"] - b["mgmt_granted"]
        if not 1 <= amt <= left:
            why = f"אפשר לבקש מההנהלה עד {left} ₪"
        else:
            chance, reasons = funding_chance(st, d)
            roll = rng(st).random()
            detail = f"סיכוי {round(chance * 100)}%" + (f" ({', '.join(reasons)})" if reasons else " (בלי נימוק, הצעת מחיר או הצבעה)")
            if roll < chance:
                b["mgmt_granted"] += amt
                W.add_income(w, amt, "השתתפות הנהלה", actor)
                log(st, "official", f"ההנהלה אישרה השתתפות של {amt} ₪. {detail}.", data={"funding": {"chance": chance, "roll": round(roll, 3)}})
            else:
                log(st, "official", f"ההנהלה דחתה את בקשת המימון של {amt} ₪. {detail}. ההשתתפות אינה מובטחת.",
                    data={"funding": {"chance": chance, "roll": round(roll, 3)}})
    elif t == "accept_donation":
        ev = next((e for e in st["events"] if e["id"] == d.get("event_id") and e["key"] == "donation" and e["status"] == "open"), None)
        if not ev:
            why = "אין תרומה פתוחה עם המזהה הזה"
        else:
            W.add_income(w, ev["data"]["amount"], "תרומה וירטואלית", actor)
            ev["accepted"] = True
    elif t == "create_committee":
        nm = moderation.clean(d.get("name"))[:80]
        if not nm:
            why = "צריך name לוועדה"
        elif any(c["name"] == nm for c in w["committees"]):
            why = "ועדה בשם הזה כבר קיימת"
        else:
            members = [m for m in (d.get("members") or []) if m in st["agents"]]
            w["committees"].append({"name": nm, "by": actor, "members": list(dict.fromkeys([actor] + members))})
            w["changes"].append(f"הוקמה ועדה: {nm}")
    elif t == "staff_meeting":
        log(st, "official", text or f"{name(st, actor)} מכנסת ישיבת מורות", frm=actor)
    elif t == "announce":
        if not text:
            why = "הודעה רשמית צריכה text"
        else:
            log(st, "official", text, frm=actor)
            job(st, "notice_all", text=f"הודעה רשמית מ{name(st, actor)}: {text}")
    elif t == "meeting":
        log(st, "official", text or f"{name(st, actor)} מכנסת ישיבת הנהלה: {moderation.clean(d.get('topic'))}", frm=actor, data={"meeting": True})
    else:
        why = f"פעולה לא מוכרת: {t}"
    if why:
        log(st, "blocked", f"הפעולה {t} נדחתה: {why}", frm=actor, data={"action": t})
        _decided(st, actor, t, d, text, story, signer, signer_text, False, NR.rejected(why), [])
        return why
    st["metrics"]["actions"][t] = st["metrics"]["actions"].get(t, 0) + 1
    st["metrics"]["by_agent"][actor] = st["metrics"]["by_agent"].get(actor, 0) + 1
    if t not in ("announce", "meeting", "staff_meeting"):
        extra = f" (באישור {', '.join(name(st, c) for c in cosigners)})" if cosigners else ""
        log(st, "action", (text + " — " if text else "") + f"בוצע: {t}{extra}", frm=actor, data={"action": t, "args": d})
    if t in ("announce", "meeting", "staff_meeting"):
        beat(st, f"{NR.full(st, actor)} " + {"announce": "מודיעה הודעה רשמית לכולן", "meeting": "מכנסת ישיבת הנהלה",
                                             "staff_meeting": "מכנסת ישיבת מורות"}[t], actors=[actor], speaker=actor if text else None, bubble=text,
             bubble_kind="say", room=B.room_of(st, actor), affected=B.ACTION_ROOMS.get(t), prio=2)
    else:
        effect = B.ACTION_EFFECT.get(t, "בוצע")
        if t == "request_funding":
            last = next((e for e in reversed(st["recent"]) if e["kind"] == "official" and "ההנהלה" in e["text"]), None)
            effect = last["text"] if last else effect
        _decided(st, actor, t, d, text, story, signer, signer_text, True, NR.approved(effect, NR.changes(before, NR.metrics(st))),
                 B.ACTION_ROOMS.get(t, []))
    ev = next((e for e in st["events"] if e["id"] == d.get("event_id") and e["status"] == "open"), None)
    if ev:
        ev["contributions"].append({"by": actor, "note": f"פעולה {t}", "t": time.time()})
    check_events(st, actor, t)
    return None


def _decided(st, actor, t, d, text, story, signer, signer_text, ok, result, affected):
    """The beat of a decision: approved (with what changed, and the rooms lit up) or refused (with the reason)."""
    s = B.story_move(st, story, final=("אושרה", "ok") if ok else ("נדחתה", "no")) if story else None
    if s is None:
        s = B.story_start(st, f"x{st['seq']}", NR.what(st, t, d), actor, ["הוצעה", "החלטה"])
        B.story_move(st, s["id"], final=("אושרה", "ok") if ok else ("נדחתה", "no"))
    if signer:
        line, who, words, kind = f"{NR.full(st, signer)} חותמת על הבקשה של {NR.full(st, actor)}", signer, signer_text, "accept"
        move, room = B.visit(st, actor, signer)
    else:
        line, who, words, kind = f"{NR.full(st, actor)} מחליטה {NR.what(st, t, d)}", actor, text, "proposal"
        move, room = {}, B.room_of(st, actor)
    beat(st, line, result=result, tone="ok" if ok else "no", actors=[who] + ([actor] if signer else []), speaker=who if words else None,
         bubble=words, bubble_kind=kind if ok else "reject", room=room, move=move, story=s, affected=affected if ok else [], prio=3)


def apply_collection_answer(st, kid, aid, amount, text=""):
    w = st["world"]
    col = next((c for c in w["budget"]["collections"] if c["id"] == kid), None)
    if not col or col["status"] != "open" or aid in col["answers"]:
        return
    a = st["agents"][aid]
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        amount = 0
    amount = max(0, min(amount, a["wallet"]))
    col["answers"][aid] = amount
    if amount:
        a["wallet"] -= amount
        W.add_income(w, amount, f"איסוף: {col['purpose'] or 'קופת סטודנטיות'}", aid)
    log(st, "private", text or (f"תורמת {amount} ₪" if amount else "לא משתתפת הפעם"), frm=aid, to=col["by"], vis="private",
        data={"type": "collection", "amount": amount})


def close_collection(st, kid):
    col = next((c for c in st["world"]["budget"]["collections"] if c["id"] == kid), None)
    if col and col["status"] == "open":
        col["status"] = "closed"
        log(st, "result", f"האיסוף הסתיים: נאספו {sum(col['answers'].values())} ₪. בקופה: {st['world']['budget']['balance']} ₪")
        beat(st, f"האיסוף של {NR.full(st, col['by'])} הסתיים", result=f"נאספו {sum(col['answers'].values())} ₪. בקופה עכשיו {st['world']['budget']['balance']} ₪",
             tone="ok", actors=[col["by"]], room=B.room_of(st, col["by"]), affected=["secretariat"], prio=2)


HANDLERS = {"request": _copy, "negotiate": _copy, "negotiate_result": _negotiate_result, "request_floor": _request_floor, "pass": _pass,
            "nominate": _nominate, "vote": _vote, "propose": _propose, "position": _position, "compromise": _compromise,
            "event": _event, "action": _action}


# ==================================================================================================================
# public view (no tokens, no addresses, no keys; secret missions only for the organizer or at the end)
# ==================================================================================================================
def public_view(st, admin=False):
    ph = st["phase"]
    left = ph["paused_left"] if st["status"] == "paused" else (max(0, ph["ends"] - time.time()) if ph["ends"] else None)
    out = {
        "code": st["code"], "group": st["group"], "kind": "seminar", "title": st["scenario"]["title"], "status": st["status"],
        "phase": {**{k: ph[k] for k in ("index", "key", "title", "stage")}, "seconds_left": left}, "phases": PHASES,
        "time_scale": st["config"]["time_scale"], "humans_watch": HUMANS_WATCH, "seminar_protocol": MSG.VERSION,
        "agents": {a: {"id": a, "name": x["name"], "short": NR.short(x["name"]), "full": NR.full(st, a), "roles": [R.role_title(r) for r in x["roles"]],
                       "role_keys": x["roles"], "status": x["status"], "intro": x.get("intro", ""), "spoke": st["floor"]["spoke"].get(a, 0),
                       "questionnaire_done": bool(x.get("answers"))} for a, x in st["agents"].items()},
        "questionnaire": questionnaire_status(st), "metrics": NR.metrics(st),
        "legend": [{"key": k, "title": v["title"]} for k, v in R.ROLES.items()],
        "layout": {"rooms": W.DATA["rooms"], "corridor": W.DATA["corridor"]},
        "stories": [B.story_view(x) for x in list(st.get("stories", {}).values())[-12:]],
        "floor": {"speaker": st["floor"]["speaker"], "queue": st["floor"]["queue"]},
        "world": world_summary(st),
        "ballots": [ballot_public(st, b) for b in st["ballots"].values()][-12:],
        "proposals": [proposal_public(p) for p in st["proposals"].values()],
        "events": [E.public(e) for e in st["events"]],
        "cosigns": [{k: c[k] for k in ("id", "by", "action", "status", "need")} for c in list(st["cosigns"].values())[-10:]],
        "elections": {k: st["elections"][k] for k in ("round", "stage", "done", "results")},
        "results": st["results"], "log_total": st["seq"], "hidden": st.get("hidden", []),
    }
    if admin:                                       # secret missions never reach a browser before the end (results has them then)
        out["event_plan"] = [{k: p[k] for k in ("phase", "at")} | {"fired": p.get("fired", False)} for p in st["event_plan"]]
        out["config"] = st["config"]
        out["jobs"] = [j["kind"] for j in st["jobs"]]
    return out
