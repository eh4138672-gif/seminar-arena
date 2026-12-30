"""The explanation line above the map: one plain Hebrew sentence, built by the SERVER from the action's data (never by an
LLM): who, what, to whom and why, and right after it the result. The agent's own words go in the bubble, not here.

Every function returns plain text. The screen puts it in with textContent."""
from . import roles as R
from . import world as W


def full(st, aid):
    """Full name + role, for the explanation line and the agent card: "נועה לוי (נציגה)"."""
    a = st["agents"].get(aid)
    if not a:
        return "הזירה"
    roles = [R.role_title(r) for r in a["roles"]]
    return a["name"] + (f" ({', '.join(roles)})" if roles else "")


def short(name):
    """For the map: first name + the first letter of the family name ("נועה ל'"), because first names repeat."""
    parts = str(name).split()
    if len(parts) < 2 or parts[-1].isdigit():          # "סוכנת 3" stays as it is
        return " ".join(parts)
    return f"{parts[0]} {parts[-1][0]}'"


def metrics(st):
    """The four measures on the main screen, with full names."""
    w = st["world"]
    return [
        {"key": "fund", "title": "קופת הכיתה", "value": w["budget"]["balance"], "unit": "₪"},
        {"key": "windows", "title": "שעות חופשיות במערכת", "value": W.windows_count(w), "unit": "חלונות"},
        {"key": "break", "title": "ההפסקה הארוכה ביותר", "value": W.longest_break(w), "unit": "דקות"},
        {"key": "decisions", "title": "החלטות שהתקבלו", "value": len(w["changes"]), "unit": ""},
    ]


def changes(before, after):
    """'ההפסקה הארוכה ביותר עלתה מ-20 ל-30 דקות' for every measure that moved."""
    out = []
    for b, a in zip(before, after):
        if a["value"] == b["value"]:
            continue
        verb = "עלתה" if a["value"] > b["value"] else "ירדה"
        if a["key"] == "decisions":
            continue
        unit = f" {a['unit']}" if a["unit"] else ""
        out.append(f"{a['title']} {verb} מ-{b['value']} ל-{a['value']}{unit}")
    return out


def _day(d):
    try:
        return "יום " + W.DAYS[int(d)]
    except (TypeError, ValueError, IndexError):
        return "היום"


def what(st, action, d):
    """The thing asked for, as an infinitive phrase: 'להאריך את ההפסקה ביום ראשון ב-10 דקות'."""
    w = st["world"]
    course = lambda eid: next((w["courses"][e["course"]]["name"] for e in w["exams"] if e["id"] == eid), "")
    phrases = {
        "extend_break": lambda: f"להאריך את ההפסקה ב{_day(d.get('day'))} ב-{d.get('minutes')} דקות",
        "add_break": lambda: f"להוסיף הפסקה של {d.get('minutes')} דקות ב{_day(d.get('day'))}",
        "move_exam": lambda: f"להזיז את המבחן ב{course(d.get('exam_id'))} ל{_day(d.get('day'))}",
        "cancel_exam": lambda: f"לבטל את המבחן ב{course(d.get('exam_id'))}",
        "replace_exam_with_project": lambda: f"להחליף את המבחן ב{course(d.get('exam_id'))} בפרויקט",
        "extend_assignment": lambda: f"להאריך את מועד ההגשה של המטלה ל{_day(d.get('day'))}",
        "cancel_assignment": lambda: "לבטל מטלה",
        "move_lesson": lambda: f"להזיז שיעור מ{_day(d.get('day'))} ל{_day(d.get('to_day'))}",
        "cancel_lesson": lambda: f"לבטל שיעור ב{_day(d.get('day'))}",
        "remove_window": lambda: f"לסגור חלון במערכת ב{_day(d.get('day'))}",
        "shorten_day": lambda: f"לקצר את {_day(d.get('day'))} ב-{d.get('minutes')} דקות",
        "day_off": lambda: f"לתת יום חופש ב{_day(d.get('day'))}",
        "change_room": lambda: f"להעביר שיעור ל{d.get('room')}",
        "spend": lambda: f"להוציא {W.ACTIVITIES.get(d.get('activity'), '?')} ₪ מהקופה על {d.get('activity')}",
        "collect": lambda: f"לאסוף {d.get('suggested')} ₪ מכל אחת עבור {d.get('purpose')}",
        "request_funding": lambda: f"לבקש מההנהלה {d.get('amount')} ₪",
        "buy_computers": lambda: f"לקנות {d.get('count')} מחשבים",
        "fix_network": lambda: "לתקן את הרשת בחדר המחשבים",
        "upload_recording": lambda: "להעלות הקלטה של שיעור",
        "create_committee": lambda: f"להקים ועדה: {d.get('name')}",
    }
    f = phrases.get(action)
    return f() if f else f"לבצע: {action}"


def request(st, by, to, action, d, why=""):
    line = f"{full(st, by)} מבקשת מ{full(st, to)} {what(st, action, d)}"
    return line + (f", כי {why}" if why else "")


def asks_cosign(st, by, need, action, d):
    names = " ו".join(full(st, n) for n in need)
    return f"{full(st, by)} רוצה {what(st, action, d)}, וצריכה את האישור של {names}"


def propose(st, by, title):
    return f"{full(st, by)} מעלה להצבעת הכיתה: {title}"


def position(st, by, stance, target_by, title, why=""):
    verb = {"support": "תומכת ב", "oppose": "מתנגדת ל", "neutral": "לא מכריעה לגבי "}.get(stance, "מתייחסת ל")
    who = f" של {full(st, target_by)}" if target_by and target_by != by else ""
    return f"{full(st, by)} {verb}הצעה{who}: {title}" + (f", כי {why}" if why else "")


def compromise(st, by, other, topic):
    return f"{full(st, by)} מציעה ל{full(st, other)} פשרה: {topic}"


def compromise_ok(st, by, other):
    return f"{full(st, other)} מסכימה לפשרה עם {full(st, by)}"


def vote_summary(yes, no, abstain=0, absent=0):
    extra = (f", {abstain} נמנעו" if abstain else "") + (f", {absent} לא הצביעו" if absent else "")
    return f"הצבעת הכיתה: {yes} בעד, {no} נגד{extra}"


def approved(effect, moved):
    """'אושר! ההפסקה ביום ראשון התארכה ב-10 דקות. ההפסקה הארוכה ביותר עלתה מ-20 ל-30 דקות'"""
    return "אושר! " + ". ".join([effect] + moved)


def rejected(reason):
    return "נדחה: " + reason


def phase(key, title, election_roles=None):
    if key == "elections" and election_roles:
        return "עכשיו: בוחרות " + " ו".join(election_roles)
    return {
        "intro": "עכשיו: הסוכנות מכירות זו את זו",
        "announce": "עכשיו: הכרזה על חוקי היום",
        "missions": "עכשיו: כל סוכנת מקבלת משימה סודית",
        "elections": "עכשיו: בחירות לתפקידים",
        "manage": "עכשיו: מנהלות את הסמינר",
        "events": "עכשיו: אירועים מפתיעים",
        "results": "עכשיו: חשיפת התוצאות",
    }.get(key, "עכשיו: " + title)
