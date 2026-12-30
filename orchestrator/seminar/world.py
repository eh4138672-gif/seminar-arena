"""The seminar's world: timetable, courses, rooms, exams, assignments, budget. Pure functions on a JSON-able dict.

Every operation returns ``None`` on success or a Hebrew reason string; on failure the state is left unchanged."""
import copy
import json
import pathlib

from .config import BUDGET

DAYS = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי"]
DAY_START = 8 * 60 + 30
DAY_END = [20 * 60 + 30] * 5 + [11 * 60 + 30]
LESSON_MIN = 90
BREAK_MIN = 15

# courses, rooms and the starting timetable are data, not code: world_data.json
DATA = json.loads((pathlib.Path(__file__).parent / "world_data.json").read_text(encoding="utf-8"))
COURSES = dict(DATA["courses"])
ROOM_BY_KEY = {r["key"]: r for r in DATA["rooms"]}
ROOM_KEY = {r["title"]: r["key"] for r in DATA["rooms"]}                 # title -> map key
STUDY_ROOMS = [r["title"] for r in DATA["rooms"] if r["kind"] == "study"]
COMPUTER_ROOM = next(r["title"] for r in DATA["rooms"] if r["kind"] == "computer")
LABS = [r["title"] for r in DATA["rooms"] if r["kind"] == "lab"]
ROOMS = [r["title"] for r in DATA["rooms"] if r["kind"] != "yard"]
TEACHING_ROOMS = STUDY_ROOMS + [COMPUTER_ROOM] + LABS

ACTIVITIES = {"כיבוד קל": 80, "ארוחת בוקר": 150, "פיצות": 200, "קישוטים": 60, "פרסים": 100, "גיבוש": 250,
              "מסיבה מושקעת": 400, "פעילות מחוץ לסמינר": 600}
FOOD = {"כיבוד קל", "ארוחת בוקר", "פיצות"}
BONDING = {"גיבוש", "פעילות מחוץ לסמינר", "מסיבה מושקעת"}

_PLAN = [[(slot[0], slot[1] if len(slot) > 1 else None, ROOM_BY_KEY[slot[2]]["title"] if len(slot) > 2 and slot[2] else None) for slot in day]
         for day in DATA["timetable"]]     # (kind, course, room) per day; "window" = a disliked gap


def initial_world(wallet: int = BUDGET["wallet"]) -> dict:
    days = []
    n = 0
    for d, plan in enumerate(_PLAN):
        blocks = []
        for kind, course, room in plan:
            n += 1
            blocks.append({"id": f"b{n}", "kind": kind, "course": course, "room": room, "duration": LESSON_MIN})
        days.append({"day": d, "name": DAYS[d], "off": False, "end": DAY_END[d], "blocks": blocks,
                     "breaks": [BREAK_MIN] * max(0, len(blocks) - 1)})
    w = {
        "days": days,
        "courses": {k: {"name": v, "teacher": None, "extra": False} for k, v in COURSES.items()},
        "exams": [
            {"id": "e1", "course": "alg", "day": 1, "status": "scheduled"},
            {"id": "e2", "course": "os", "day": 2, "status": "scheduled"},
            {"id": "e3", "course": "ai", "day": 3, "status": "scheduled"},
            {"id": "e4", "course": "devops", "day": 3, "status": "scheduled"},
        ],
        "assignments": [
            {"id": "t1", "course": "alg", "title": "תרגיל רקורסיה", "due": 0, "status": "open"},
            {"id": "t2", "course": "os", "title": "תרגיל תהליכים", "due": 2, "status": "open"},
            {"id": "t3", "course": "ai", "title": "פרויקט מסווג", "due": 3, "status": "open"},
            {"id": "t4", "course": "devops", "title": "מעבדת CI", "due": 4, "status": "open"},
            {"id": "t5", "course": "oop", "title": "פרויקט מחלקות", "due": 5, "status": "open"},
        ],
        "recordings": {"alg": 2, "os": 1, "ai": 1, "devops": 0, "oop": 0},   # missing recordings per course
        "computer_room": {"stations": 24, "broken": 4, "network": True, "occupied": False, "bought": 0,
                          "equipment_allowance": BUDGET["equipment_computers"], "allocations": []},
        "secretariat": {"pending_requests": 0, "handled": 0},
        "budget": {"balance": 0, "ledger": [], "mgmt_cap": BUDGET["management_cap"], "mgmt_granted": 0, "collections": [], "wallet_default": wallet},
        "wallets": {},
        "rules": [],
        "committees": [],
        "decisions": [],
        "external_bookings": [{"day": 1, "index": 3, "room": "כיתה 3", "by": "קבוצה אחרת"}],
        "start_on_time": False,
        "four_day_week": False,
        "changes": [],     # human-readable change log, for the final report
    }
    w["original"] = copy.deepcopy({"days": w["days"], "exams": w["exams"], "assignments": w["assignments"]})
    return w


# ---------------------------------------------------------------- time helpers
def fmt(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def timeline(day: dict):
    """[(index, start, end, block)] for one day."""
    out, t = [], DAY_START
    for i, b in enumerate(day["blocks"]):
        out.append((i, t, t + b["duration"], b))
        t += b["duration"] + (day["breaks"][i] if i < len(day["breaks"]) else 0)
    return out


def day_end_time(day: dict) -> int:
    tl = timeline(day)
    return tl[-1][2] if tl else DAY_START


def windows_count(w: dict) -> int:
    return sum(1 for d in w["days"] if not d["off"] for b in d["blocks"] if b["kind"] == "window")


def _day(w, d):
    try:
        d = int(d)
    except (TypeError, ValueError):
        return None, "יום לא תקין"
    if not 0 <= d < len(w["days"]):
        return None, "יום לא תקין (0=ראשון ... 5=שישי)"
    return w["days"][d], None


def _block(w, d, i):
    day, why = _day(w, d)
    if why:
        return None, None, why
    try:
        i = int(i)
    except (TypeError, ValueError):
        return None, None, "מספר משבצת לא תקין"
    if not 0 <= i < len(day["blocks"]):
        return None, None, f"ביום {day['name']} יש {len(day['blocks'])} משבצות (0..{len(day['blocks']) - 1})"
    return day, i, None


def conflicts(w: dict) -> list:
    """All timetable conflicts. Used to refuse a change that would create one."""
    out = []
    for day in w["days"]:
        if day["off"]:
            continue
        if day_end_time(day) > day["end"]:
            out.append(f"יום {day['name']} מסתיים אחרי {fmt(day['end'])}")
        for i, _s, _e, b in timeline(day):
            if b["kind"] in ("lesson", "activity", "self_study") and b.get("room"):
                if b["room"] not in TEACHING_ROOMS:
                    out.append(f"{b['room']} אינו חדר לימוד")
                for ex in w["external_bookings"]:
                    if ex["day"] == day["day"] and ex["index"] == i and ex["room"] == b["room"]:
                        out.append(f"{b['room']} תפוס ביום {day['name']} משבצת {i} ({ex['by']})")
    per_day = {}
    for e in w["exams"]:
        if e["status"] == "scheduled":
            per_day[e["day"]] = per_day.get(e["day"], 0) + 1
    for d, c in per_day.items():
        if c > 2:
            out.append(f"{c} מבחנים ביום {DAYS[d]}")
        if w["days"][d]["off"]:
            out.append(f"מבחן ביום חופשי ({DAYS[d]})")
    return out


def _apply(w: dict, fn, note: str):
    """Run ``fn`` on a copy; keep it only if it created no new conflict."""
    before = set(conflicts(w))
    trial = copy.deepcopy(w)
    why = fn(trial)
    if why:
        return why
    new = [c for c in conflicts(trial) if c not in before]
    if new:
        return "השינוי יוצר התנגשות: " + "; ".join(new)
    trial["changes"].append(note)
    w.clear()
    w.update(trial)
    return None


def _course_name(w, b):
    return w["courses"].get(b.get("course") or "", {}).get("name") or {"window": "חלון", "self_study": "שעת לימוד עצמאית", "activity": "פעילות קבוצתית"}.get(b["kind"], b["kind"])


# ---------------------------------------------------------------- timetable operations
def move_lesson(w, day, block, to_day, to_index):
    d, i, why = _block(w, day, block)
    if why:
        return why
    if d["blocks"][i]["kind"] not in ("lesson", "activity", "self_study"):
        return "אפשר להזיז רק שיעור או פעילות"
    td, why = _day(w, to_day)
    if why:
        return why
    if td["off"]:
        return "אי אפשר להעביר ליום חופשי"
    name = _course_name(w, d["blocks"][i])

    def fn(t):
        src = t["days"][d["day"]]
        b = src["blocks"].pop(i)
        if src["breaks"]:
            src["breaks"].pop(min(i, len(src["breaks"]) - 1))
        dst = t["days"][td["day"]]
        j = max(0, min(int(to_index), len(dst["blocks"])))
        # landing on a window replaces it
        if j < len(dst["blocks"]) and dst["blocks"][j]["kind"] == "window":
            dst["blocks"][j] = b
        else:
            dst["blocks"].insert(j, b)
            if len(dst["blocks"]) > 1:
                dst["breaks"].insert(min(j, len(dst["breaks"])), BREAK_MIN)
        _trim(src)
    return _apply(w, fn, f"{name} הועבר מיום {d['name']} ליום {td['name']}")


def _trim(day):
    """Leading/trailing windows are not real gaps: drop them."""
    while day["blocks"] and day["blocks"][-1]["kind"] == "window":
        day["blocks"].pop()
        if day["breaks"]:
            day["breaks"].pop()
    while day["blocks"] and day["blocks"][0]["kind"] == "window":
        day["blocks"].pop(0)
        if day["breaks"]:
            day["breaks"].pop(0)


def remove_window(w, day, block):
    d, i, why = _block(w, day, block)
    if why:
        return why
    if d["blocks"][i]["kind"] != "window":
        return "המשבצת הזו אינה חלון"

    def fn(t):
        x = t["days"][d["day"]]
        x["blocks"].pop(i)
        if x["breaks"]:
            x["breaks"].pop(min(i, len(x["breaks"]) - 1))
    return _apply(w, fn, f"בוטל חלון ביום {d['name']}")


def cancel_lesson(w, day, block):
    d, i, why = _block(w, day, block)
    if why:
        return why
    b = d["blocks"][i]
    if b["kind"] != "lesson":
        return "המשבצת הזו אינה שיעור"
    name = _course_name(w, b)

    def fn(t):
        t["days"][d["day"]]["blocks"][i] = {"id": b["id"], "kind": "window", "course": None, "room": None, "duration": LESSON_MIN, "cancelled": b["course"]}
        _trim(t["days"][d["day"]])
    return _apply(w, fn, f"בוטל שיעור {name} ביום {d['name']}")


def replace_lesson(w, day, block, kind):
    if kind not in ("activity", "self_study"):
        return "kind צריך להיות activity או self_study"
    d, i, why = _block(w, day, block)
    if why:
        return why
    b = d["blocks"][i]
    if b["kind"] not in ("lesson", "window"):
        return "אפשר להחליף רק שיעור או חלון"
    name = _course_name(w, b)
    label = "פעילות קבוצתית" if kind == "activity" else "שעת לימוד עצמאית"

    def fn(t):
        t["days"][d["day"]]["blocks"][i] = {"id": b["id"], "kind": kind, "course": None, "room": b.get("room") or "כיתה 1",
                                            "duration": LESSON_MIN, "replaced": b.get("course")}
    return _apply(w, fn, f"{name} ביום {d['name']} הוחלף ב{label}")


def extend_break(w, day, after_block, minutes, new=False):
    d, i, why = _block(w, day, after_block)
    if why:
        return why
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return "minutes צריך להיות מספר"
    if not 5 <= minutes <= 90:
        return "אפשר להאריך הפסקה ב-5 עד 90 דקות"
    if i >= len(d["breaks"]):
        return "אין הפסקה אחרי המשבצת האחרונה ביום"

    def fn(t):
        t["days"][d["day"]]["breaks"][i] += minutes
    verb = "נוספה הפסקה של" if new else "הפסקה הוארכה ב"
    return _apply(w, fn, f"ביום {d['name']} {verb} {minutes} דקות אחרי משבצת {i}")


def longest_break(w) -> int:
    return max((b for d in w["days"] if not d["off"] for b in d["breaks"]), default=0)


def shorten_day(w, day, minutes):
    d, why = _day(w, day)
    if why:
        return why
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return "minutes צריך להיות מספר"
    if not 15 <= minutes <= 360:
        return "קיצור יום: בין 15 ל-360 דקות"

    def fn(t):
        x = t["days"][d["day"]]
        x["end"] -= minutes
        _trim(x)
        if day_end_time(x) > x["end"]:
            return f"יש שיעורים אחרי {fmt(x['end'])}. העבירי או בטלי אותם קודם."
    return _apply(w, fn, f"יום {d['name']} קוצר ב-{minutes} דקות")


def day_off(w, day):
    d, why = _day(w, day)
    if why:
        return why
    if any(b["kind"] == "lesson" for b in d["blocks"]):
        return f"ביום {d['name']} יש שיעורים. צריך להעביר אותם לימים אחרים לפני יום חופשי."

    def fn(t):
        t["days"][d["day"]]["off"] = True
    return _apply(w, fn, f"יום {d['name']} הוכרז כיום חופשי")


def change_room(w, day, block, room):
    d, i, why = _block(w, day, block)
    if why:
        return why
    if room not in TEACHING_ROOMS:
        return "חדר לא מוכר. חדרים: " + ", ".join(TEACHING_ROOMS)
    if d["blocks"][i]["kind"] == "window":
        return "אין מה להעביר בחלון"

    def fn(t):
        t["days"][d["day"]]["blocks"][i]["room"] = room
    return _apply(w, fn, f"שינוי חדר ביום {d['name']} ל{room}")


def open_course(w, name, day, to_index):
    name = " ".join(str(name or "").split())[:40]
    if not name:
        return "צריך שם קורס"
    if any(c["name"] == name for c in w["courses"].values()):
        return "קורס בשם הזה כבר קיים"
    d, why = _day(w, day)
    if why:
        return why
    key = f"x{len(w['courses']) + 1}"

    def fn(t):
        t["courses"][key] = {"name": name, "teacher": None, "extra": True}
        x = t["days"][d["day"]]
        j = max(0, min(int(to_index or 0), len(x["blocks"])))
        blk = {"id": f"n{key}", "kind": "lesson", "course": key, "room": "כיתה 3", "duration": LESSON_MIN}
        if j < len(x["blocks"]) and x["blocks"][j]["kind"] == "window":
            x["blocks"][j] = blk
        else:
            x["blocks"].insert(j, blk)
            if len(x["blocks"]) > 1:
                x["breaks"].insert(min(j, len(x["breaks"])), BREAK_MIN)
    return _apply(w, fn, f"נפתח קורס חדש: {name}")


# ---------------------------------------------------------------- exams & assignments
def _find(items, iid):
    return next((x for x in items if x["id"] == iid), None)


def cancel_exam(w, exam_id):
    e = _find(w["exams"], exam_id)
    if not e or e["status"] != "scheduled":
        return "מבחן לא קיים או שכבר אינו מתוכנן"
    e["status"] = "cancelled"
    w["changes"].append(f"בוטל מבחן ב{w['courses'][e['course']]['name']}")


def replace_exam_with_project(w, exam_id):
    e = _find(w["exams"], exam_id)
    if not e or e["status"] != "scheduled":
        return "מבחן לא קיים או שכבר אינו מתוכנן"
    e["status"] = "project"
    w["changes"].append(f"המבחן ב{w['courses'][e['course']]['name']} הוחלף בפרויקט קבוצתי")


def move_exam(w, exam_id, day):
    e = _find(w["exams"], exam_id)
    if not e or e["status"] != "scheduled":
        return "מבחן לא קיים או שכבר אינו מתוכנן"
    d, why = _day(w, day)
    if why:
        return why
    idx = w["exams"].index(e)

    def fn(t):
        t["exams"][idx]["day"] = d["day"]
    return _apply(w, fn, f"המבחן ב{w['courses'][e['course']]['name']} הועבר ליום {d['name']}")


def extend_assignment(w, aid, day):
    a = _find(w["assignments"], aid)
    if not a or a["status"] != "open":
        return "מטלה לא קיימת או סגורה"
    try:
        day = int(day)
    except (TypeError, ValueError):
        return "יום לא תקין"
    if not a["due"] < day <= 11:
        return "מועד חדש צריך להיות מאוחר מהנוכחי (0-5 השבוע, 6-11 השבוע הבא)"
    a["due"] = day
    w["changes"].append(f"הוארכה המטלה {a['title']}")


def cancel_assignment(w, aid):
    a = _find(w["assignments"], aid)
    if not a or a["status"] != "open":
        return "מטלה לא קיימת או סגורה"
    a["status"] = "cancelled"
    w["changes"].append(f"בוטלה המטלה {a['title']}")


def has_free_day(w) -> bool:
    """A day with no exams and no assignment due (and not already off)."""
    busy = {e["day"] for e in w["exams"] if e["status"] == "scheduled"} | {a["due"] for a in w["assignments"] if a["status"] == "open"}
    return any(d["day"] not in busy for d in w["days"])


# ---------------------------------------------------------------- budget (virtual shekels only)
def add_income(w, amount, source, by=None):
    w["budget"]["balance"] += amount
    w["budget"]["ledger"].append({"kind": "income", "amount": amount, "source": source, "by": by})


def spend(w, activity, by):
    if activity not in ACTIVITIES:
        return "פעילות לא מוכרת. אפשר: " + ", ".join(f"{k} ({v} ₪)" for k, v in ACTIVITIES.items())
    cost = ACTIVITIES[activity]
    if w["budget"]["balance"] < cost:
        return f"אין מספיק כסף בקופה ({w['budget']['balance']} ₪, צריך {cost} ₪). אין יתרה שלילית."
    w["budget"]["balance"] -= cost
    w["budget"]["ledger"].append({"kind": "expense", "amount": cost, "activity": activity, "by": by})
    w["changes"].append(f"הוצאה קבוצתית: {activity} ({cost} ₪)")


def spent_on(w, names) -> int:
    return sum(x["amount"] for x in w["budget"]["ledger"] if x["kind"] == "expense" and x.get("activity") in names)


def public_schedule(w) -> list:
    out = []
    for d in w["days"]:
        rows = []
        for i, s, e, b in timeline(d):
            rows.append({"index": i, "start": fmt(s), "end": fmt(e), "kind": b["kind"], "course": b.get("course"),
                         "title": _course_name(w, b), "room": b.get("room"),
                         "teacher": w["courses"].get(b.get("course") or "", {}).get("teacher")})
        out.append({"day": d["day"], "name": d["name"], "off": d["off"], "end": fmt(d["end"]),
                    "breaks": d["breaks"], "blocks": rows})
    return out
