"""Roles, election rounds and the permission matrix (spec 6-8). The arena enforces these. Generic role names only."""

ROLES = {
    "coordinator": {"title": "מרכזת", "seats": 1, "duty": "מבחנים ומטלות רשמיות, קורסים, מבחנים חוזרים, ישיבות מורות, הכרעה בשוויון"},
    "secretary_requests": {"title": "מזכירת פניות", "seats": 1, "duty": "בקשות, הודעות, העברת קבצים לאחר מועד הגשה, תיאום חדרים"},
    "secretary_org": {"title": "מזכירת ארגון", "seats": 1, "duty": "העלאת הקלטות לדרייב, חיתוך והתאמה לצפייה מוצפנת"},
    "teacher": {"title": "מורה", "seats": 5, "duty": "שיעורים, שיעורי בית, תוכן בשיתוף המרכזת; לא מבחנים ומטלות רשמיות באופן עצמאי"},
    "rep": {"title": "נציגה", "seats": 2, "duty": "ייצוג, דרישות והצעות להצבעה"},
    "scheduler": {"title": "אחראית מערכת שעות", "seats": 1, "duty": "שיעורים, הפסקות ומבחנים"},
    "treasurer": {"title": "אחראית תקציב", "seats": 1, "duty": "איסוף כספים, פעילויות והוצאות קבוצתיות בלבד"},
    "computers": {"title": "אחראית חדר מחשבים", "seats": 1, "duty": "רשת, מחשבים, רכישה, עמדות ושיבוץ חדרים"},
}
ESSENTIAL = ["coordinator", "secretary_requests", "secretary_org", "scheduler", "treasurer", "computers"]

# Seven rounds. Round 2 elects both secretaries (two separate ballots that run in parallel).
ELECTION_ROUNDS = [["coordinator"], ["secretary_requests", "secretary_org"], ["teacher"], ["rep"], ["scheduler"], ["treasurer"], ["computers"]]

# action -> list of alternatives; each alternative is a list of roles that must ALL agree (co-sign).
# Missing action = anybody. "ROLE" = any role holder.
PERMISSIONS = {
    "cancel_exam": [["coordinator"]],
    "move_exam": [["coordinator", "scheduler"]],
    "replace_exam_with_project": [["coordinator"]],          # official exams are the coordinator's (docs/decisions.md)
    "extend_assignment": [["coordinator"]],
    "cancel_assignment": [["coordinator"]],
    "extend_break": [["coordinator", "scheduler"]],
    "add_break": [["coordinator", "scheduler"]],
    "move_lesson": [["scheduler"]],
    "cancel_lesson": [["scheduler"]],
    "replace_lesson": [["scheduler"]],
    "remove_window": [["scheduler"]],
    "shorten_day": [["scheduler"]],
    "day_off": [["coordinator", "scheduler"]],
    "change_room": [["secretary_requests", "computers"]],
    "open_course": [["coordinator"]],
    "start_on_time": [["scheduler"]],
    "buy_computers": [["computers"]],
    "allocate_computer_room": [["computers"]],
    "fix_network": [["computers"]],
    "upload_recording": [["secretary_org"]],
    "process_requests": [["secretary_requests"]],
    "collect": [["treasurer"]],
    "spend": [["treasurer"]],
    "request_funding": [["treasurer", "coordinator"]],
    "accept_donation": [["treasurer"]],
    "create_committee": [["coordinator"], ["rep"]],
    "staff_meeting": [["coordinator"]],
    "announce": "ROLE",
    "meeting": "ROLE",
}


def holders(st, role):
    return [a for a, x in st["agents"].items() if role in x["roles"] and x["status"] != "out"]


def role_title(role):
    return ROLES.get(role, {}).get("title", role)


def check(st, actor, action):
    """Return (ok, cosigner_roles, reason)."""
    rule = PERMISSIONS.get(action)
    if rule is None:
        return True, [], None
    mine = set(st["agents"][actor]["roles"])
    if rule == "ROLE":
        return (True, [], None) if mine else (False, [], "רק בעלת תפקיד יכולה לעשות זאת")
    for alt in rule:
        if mine & set(alt):
            missing = [r for r in alt if r not in mine]
            for r in missing:
                if not holders(st, r):
                    return False, [], f"התפקיד {role_title(r)} לא מאויש כרגע, ולכן אי אפשר לקבל את האישור הנדרש"
            return True, missing, None
    need = " או ".join(" + ".join(role_title(r) for r in alt) for alt in rule)
    return False, [], f"אין לך סמכות לפעולה הזו. גורם מוסמך: {need}"


def allowed_actions(st, actor):
    out = []
    for action in PERMISSIONS:
        ok, cos, _ = check(st, actor, action)
        if ok:
            out.append({"action": action, "needs_cosign": [role_title(r) for r in cos]} if cos else {"action": action})
    return out
