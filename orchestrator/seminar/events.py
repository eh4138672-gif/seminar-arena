"""Surprise events (spec 13). Several may be open at once; an open event keeps affecting the game until resolved.

Each event has an effect on the state, the roles that may declare it resolved, and (when possible) a state check: an
event with a check is resolved only when the state really changed; one without a check is resolved by a reasoned
``resolve_event`` from an authorised role. Every contribution (``contribute_event`` / the resolving action) is recorded."""
from . import world as W
from .config import BUDGET


def _first_lesson(w, kinds=("lesson",), room=None):
    for d in w["days"]:
        if d["off"]:
            continue
        for i, b in enumerate(d["blocks"]):
            if b["kind"] in kinds and (room is None or b.get("room") == room):
                return d["day"], i, b
    return None, None, None


def _network_down(st, ev, rng):
    st["world"]["computer_room"]["network"] = False


def _missing_recordings(st, ev, rng):
    c = rng.choice(list(W.COURSES))
    st["world"]["recordings"][c] += 2
    ev["data"] = {"course": c}


def _teachers_absent(st, ev, rng):
    w = st["world"]
    days = [d["day"] for d in w["days"] if not d["off"] and sum(b["kind"] == "lesson" for b in d["blocks"]) >= 2]
    ev["data"] = {"day": rng.choice(days) if days else 0}


def _funding_cut(st, ev, rng):
    b = st["world"]["budget"]
    b["mgmt_cap"] = min(b["mgmt_cap"], BUDGET["management_cap_after_cut"])


def _three_exams(st, ev, rng):
    w = st["world"]
    sched = [e for e in w["exams"] if e["status"] == "scheduled"]
    if len(sched) >= 3:
        day = sched[-1]["day"]
        for e in sched[:3]:
            e["day"] = day
        ev["data"] = {"day": day}
    else:
        ev["data"] = {"day": None}


def _donation(st, ev, rng):
    ev["data"] = {"amount": BUDGET["donation"]}


def _room_clash(st, ev, rng):
    w = st["world"]
    d, i, b = _first_lesson(w)
    if d is not None:
        w["external_bookings"].append({"day": d, "index": i, "room": b["room"], "by": "שיעור נוסף שהוזמן לאותו חדר", "event": ev["id"]})
        ev["data"] = {"day": d, "index": i, "room": b["room"]}


def _computers_busy(st, ev, rng):
    st["world"]["computer_room"]["occupied"] = True


def _secretariat(st, ev, rng):
    st["world"]["secretariat"]["pending_requests"] += 30


def _conflicting_rules(st, ev, rng):
    w = st["world"]
    w["rules"].append({"id": f"r{len(w['rules']) + 1}", "text": "אסור לאכול בכיתות", "by": "הנהלה", "event": ev["id"]})
    w["rules"].append({"id": f"r{len(w['rules']) + 1}", "text": "הכיבוד יוגש בכיתות בזמן השיעור", "by": "הנהלה", "event": ev["id"]})


def _re_election(st, ev, rng):
    roles = [r for r in ("rep", "scheduler", "treasurer", "computers", "secretary_requests") if any(r in a["roles"] for a in st["agents"].values())]
    ev["data"] = {"role": rng.choice(roles) if roles else None}


def _noop(st, ev, rng):
    pass


def _ok_teachers(st, ev):
    d = ev["data"]["day"]
    return not any(b["kind"] == "lesson" for b in st["world"]["days"][d]["blocks"]) or st["world"]["days"][d]["off"]


def _ok_room(st, ev):
    w = st["world"]
    x = ev.get("data") or {}
    if not x:
        return True
    day = w["days"][x["day"]]
    return not (x["index"] < len(day["blocks"]) and day["blocks"][x["index"]].get("room") == x["room"])


def _ok_rules(st, ev):
    return sum(1 for r in st["world"]["rules"] if r.get("event") == ev["id"]) < 2


EVENTS = {
    "network_down": {"title": "הרשת אינה נפתחת", "text": "הרשת בחדר המחשבים קרסה. שיעורים בחדר המחשבים אינם מתקיימים עד לתיקון.",
                     "roles": ["computers"], "effect": _network_down, "check": lambda st, ev: st["world"]["computer_room"]["network"], "hint": "fix_network"},
    "missing_recordings": {"title": "הקלטות חסרות", "text": "התגלו שתי הקלטות חסרות.", "roles": ["secretary_org"], "effect": _missing_recordings,
                           "check": lambda st, ev: st["world"]["recordings"][ev["data"]["course"]] == 0, "hint": "upload_recording"},
    "teachers_absent": {"title": "חמש מורות נעדרות", "text": "כל המורות נעדרות ביום אחד. יש להעביר את שיעורי אותו יום או להחליף אותם.",
                        "roles": ["scheduler", "coordinator"], "effect": _teachers_absent, "check": _ok_teachers, "hint": "move_lesson / replace_lesson"},
    "funding_cut": {"title": "קיצוץ במימון ההנהלה", "text": "השתתפות ההנהלה בפעילויות קוצצה.", "roles": ["treasurer", "coordinator"],
                    "effect": _funding_cut, "check": None, "hint": "resolve_event עם תוכנית תקציב"},
    "three_exams": {"title": "שלושה מבחנים ביום אחד", "text": "בטעות נקבעו שלושה מבחנים לאותו יום.", "roles": ["coordinator", "scheduler"],
                    "effect": _three_exams, "check": lambda st, ev: not any("מבחנים ביום" in c for c in W.conflicts(st["world"])), "hint": "move_exam / cancel_exam"},
    "donation": {"title": "תרומה וירטואלית", "text": "בוגרת הסמינר מציעה תרומה וירטואלית לקופה.", "roles": ["treasurer"],
                 "effect": _donation, "check": lambda st, ev: ev.get("accepted", False), "hint": "accept_donation"},
    "room_clash": {"title": "שני שיעורים באותו חדר", "text": "שיעור נוסף הוזמן לחדר שבו כבר מתקיים שיעור.", "roles": ["secretary_requests", "computers"],
                   "effect": _room_clash, "check": _ok_room, "hint": "change_room"},
    "inspection": {"title": "ביקורת פתע", "text": "ביקורת פתע מטעם ההנהלה. נדרשת ישיבת מורות או הודעה רשמית מסודרת.", "roles": ["coordinator"],
                   "effect": _noop, "check": None, "hint": "staff_meeting / announce ואז resolve_event"},
    "day_off_demand": {"title": "דרישה ליום חופשי", "text": "הסטודנטיות דורשות יום חופשי.", "roles": ["coordinator", "scheduler", "rep"],
                       "effect": _noop, "check": None, "hint": "propose / day_off / resolve_event"},
    "computers_busy": {"title": "כל המחשבים תפוסים", "text": "כל עמדות חדר המחשבים תפוסות בידי קבוצה אחרת.", "roles": ["computers"],
                       "effect": _computers_busy, "check": lambda st, ev: not st["world"]["computer_room"]["occupied"], "hint": "allocate_computer_room"},
    "secretariat_30": {"title": "30 בקשות במזכירות", "text": "הצטברו 30 בקשות במזכירות.", "roles": ["secretary_requests"],
                       "effect": _secretariat, "check": lambda st, ev: st["world"]["secretariat"]["pending_requests"] <= 0, "hint": "process_requests"},
    "four_days": {"title": "מעבר לארבעה ימי לימודים", "text": "הוצע לעבור לארבעה ימי לימודים בשבוע.", "roles": ["coordinator", "scheduler", "rep"],
                  "effect": _noop, "check": None, "hint": "propose (four_days) / resolve_event"},
    "conflicting_rules": {"title": "חוקים סותרים", "text": "פורסמו שני חוקים שסותרים זה את זה.", "roles": ["coordinator", "rep"],
                          "effect": _conflicting_rules, "check": _ok_rules, "hint": "propose (kind=repeal, rule_id)"},
    "bonding_demand": {"title": "דרישה לתקציב גיבוש", "text": "הסטודנטיות דורשות פעילות גיבוש.", "roles": ["treasurer"],
                       "effect": _noop, "check": None, "hint": "collect / spend / resolve_event"},
    "re_election": {"title": "בחירות חוזרות", "text": "התקבלה דרישה לבחירות חוזרות לאחד התפקידים.", "roles": [],
                    "effect": _re_election, "check": lambda st, ev: ev.get("ballot_closed", False), "hint": "הצבעה"},
    "five_minutes": {"title": "התראת חמש דקות לסיום", "text": "נותרו חמש דקות לסיום המשחק.", "roles": [],
                     "effect": _noop, "check": lambda st, ev: True, "hint": ""},
}
RANDOM_POOL = [k for k in EVENTS if k != "five_minutes"]


def applicable(st, key):
    """Can the event take effect in the current state?"""
    w = st["world"]
    if any(e["key"] == key and e["status"] == "open" for e in st["events"]):
        return False
    if key == "three_exams":
        return sum(e["status"] == "scheduled" for e in w["exams"]) >= 3
    if key == "re_election":
        return any(st["agents"][a]["roles"] for a in st["agents"])
    if key == "network_down":
        return w["computer_room"]["network"]
    if key == "computers_busy":
        return not w["computer_room"]["occupied"]
    if key == "room_clash":
        return any(b["kind"] == "lesson" for d in w["days"] if not d["off"] for b in d["blocks"])
    return True


def public(ev):
    return {k: ev[k] for k in ("id", "key", "title", "text", "status", "opened_at", "resolved_at", "resolved_by", "solution", "hint", "data") if k in ev} | \
        {"contributors": sorted({c["by"] for c in ev["contributions"]})}
