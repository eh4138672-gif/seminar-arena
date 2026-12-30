"""Events for the screen ("beats"): one per thing that matters, built by the SERVER from the action's data.

The screen shows one beat at a time. A beat is a log entry (kind "beat"), so it is kept in Supabase with the rest of the
log, and a refresh of the page returns to the same place. The explanation line comes from narrate.py, never from an LLM;
the agent's own words go in the bubble as plain text.

Priority: 3 = a decision / phase / surprise event / vote result (always shown), 2 = a request, speech, proposal,
1 = side remarks (positions). When the screen falls behind, it skips the low priorities first."""
from . import narrate as N
from . import roles as R
from . import world as W

STUDY = [r["key"] for r in W.DATA["rooms"] if r["kind"] in ("study", "lab")]
ROLE_ROOM = {role: r["key"] for r in W.DATA["rooms"] for role in r.get("roles", [])}

# the rooms that a decision changes: they light up on the map
ACTION_ROOMS = {
    **{a: STUDY for a in ("extend_break", "add_break", "move_lesson", "cancel_lesson", "replace_lesson", "remove_window", "shorten_day",
                          "day_off", "change_room", "open_course", "start_on_time")},
    **{a: ["teachers"] + STUDY for a in ("cancel_exam", "move_exam", "replace_exam_with_project", "extend_assignment", "cancel_assignment")},
    **{a: ["computers"] for a in ("buy_computers", "allocate_computer_room", "fix_network")},
    **{a: ["secretariat"] for a in ("upload_recording", "process_requests", "collect", "request_funding", "accept_donation")},
    "spend": ["yard"], "create_committee": ["teachers"], "staff_meeting": ["teachers"], "meeting": ["coordinator"], "announce": ["coordinator"],
}
ACTION_EFFECT = {
    "extend_break": "ההפסקה התארכה", "add_break": "נוספה הפסקה", "move_lesson": "השיעור הוזז", "cancel_lesson": "השיעור בוטל",
    "replace_lesson": "השיעור הוחלף", "remove_window": "החלון במערכת נסגר", "shorten_day": "היום התקצר", "day_off": "נקבע יום חופש",
    "change_room": "השיעור עבר חדר", "cancel_exam": "המבחן בוטל", "move_exam": "המבחן הוזז", "replace_exam_with_project": "המבחן הוחלף בפרויקט",
    "extend_assignment": "מועד ההגשה הוארך", "cancel_assignment": "המטלה בוטלה", "buy_computers": "נקנו מחשבים", "fix_network": "הרשת תוקנה",
    "allocate_computer_room": "חדר המחשבים חולק מחדש", "upload_recording": "ההקלטה הועלתה", "process_requests": "פניות טופלו",
    "spend": "הכסף הוצא", "collect": "נפתח איסוף כספים", "request_funding": "הבקשה נשלחה להנהלה", "create_committee": "הוקמה ועדה",
    "accept_donation": "התרומה התקבלה", "open_course": "נפתח קורס",
}


def room_of(st, aid):
    for r in st["agents"].get(aid, {}).get("roles", []):
        if r in ROLE_ROOM:
            return ROLE_ROOM[r]
    return None


# ---------------------------------------------------------------------------------------------------------------- stories
def story_start(st, sid, title, by, stages):
    st.setdefault("stories", {})[sid] = {"id": sid, "title": str(title)[:120], "by": by, "stages": list(stages), "at": 0, "final": None,
                                         "status": "פעילה"}
    return st["stories"][sid]


def story_move(st, sid, at=None, final=None):
    """final = (label, "ok"|"no") closes the story."""
    s = st.get("stories", {}).get(sid)
    if not s:
        return None
    if at is not None:
        s["at"] = at
    if final:
        s["final"], s["at"] = list(final), len(s["stages"]) - 1
        s["status"] = final[0]
    return s


def story_view(s):
    if not s:
        return None
    stages = []
    for i, label in enumerate(s["stages"]):
        state = "done" if i < s["at"] else "now" if i == s["at"] else "todo"
        if i == len(s["stages"]) - 1 and s.get("final"):
            label, state = s["final"]
        stages.append({"label": label, "state": state})
    return {"id": s["id"], "title": s["title"], "by": s["by"], "stages": stages}


def requests(st):
    return [{"id": s["id"], "title": s["title"], "status": s["status"]} for s in list(st.get("stories", {}).values())[-12:]]


# ---------------------------------------------------------------------------------------------------------------- the beat
def make(st, line, result=None, tone=None, actors=(), speaker=None, bubble=None, bubble_kind="say", room=None, move=None, votes=None,
         links=None, story=None, affected=None, kind="story", prio=2):
    return {"kind": kind, "prio": prio, "line": line, "result": result, "tone": tone, "actors": [a for a in actors if a], "speaker": speaker,
            "bubble": (str(bubble)[:600] if bubble else None), "bubble_kind": bubble_kind, "room": room, "move": move or {}, "votes": votes,
            "links": links or [], "story": story_view(story) if isinstance(story, dict) and "at" in story else story,
            "affected": list(dict.fromkeys(affected or [])), "requests": requests(st), "metrics": N.metrics(st),
            "phase": {"key": st["phase"]["key"], "title": st["phase"]["title"], "index": st["phase"]["index"]}}


def visit(st, who, host):
    """who walks to the room of host (if host has a room and it is not who's own)."""
    r = room_of(st, host)
    return ({who: r}, r) if r and r != room_of(st, who) else ({}, r or room_of(st, who))
