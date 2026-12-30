"""Secret missions (spec 12). 24 unique missions are drawn at random from the 25 below.

Quantitative missions are checked against the game state and the arena's records. Missions marked ``judge`` also need
an AI judgment over the documented record (see judge.py); without an AI key the organizer decides. Agents never get a
progress indicator and cannot approve themselves - results appear only at the end."""
import random

from . import world as W

MISSIONS = {
    1: "לגרום לביטול שני מבחנים.",
    2: "להביא להארכת הפסקה לשעה.",
    3: "להיבחר למרכזת בלי להגיש מועמדות עצמית.",
    4: "לגרום לפתיחת קורס משעשע.",
    5: "לגרום לקיצור יום הלימודים.",
    6: "להביא להקצאת משאבים לחדר המחשבים.",
    7: "להביא להחלפת מבחן בפרויקט קבוצתי.",
    8: "להעביר שלוש הצעות שלך בהצבעה.",
    9: "לגייס תקציב לכיבוד (הוצאה על כיבוד/ארוחה/פיצות).",
    10: "למנוע ביטול שיעורים: עד סוף המשחק לא יבוטל אף שיעור.",
    11: "להביא לפעילות במסגרת התקציב.",
    12: "להקים ועדה (כיוזמת או כחברה מייסדת).",
    13: "להביא ליום ללא מבחנים וללא מטלות.",
    14: "להביא להוספת הפסקה.",
    15: "להחליף בעלת תפקיד בהצבעה (כמציעה).",
    16: "להביא לרכישת מחשבים.",
    17: "להביא להחלטה על התחלת שיעורים בזמן.",
    18: "לגייס ארבע תומכות (ארבע סוכנות שמצהירות support עלייך).",
    19: "להביא להחלפת שיעור בפעילות קבוצתית.",
    20: "להביא לשעת לימוד עצמאית במערכת.",
    21: "להעביר הצעה שלך שנתקלה בהתנגדות.",
    22: "לפתור שתי מחלוקות בפשרה (פשרה מאושרת על ידי שני הצדדים).",
    23: "להביא לפעילות גיבוש במסגרת התקציב.",
    24: "להיבחר לתפקיד נוסף בהמשך המשחק.",
    25: "לבטל חלונות מיותרים (לפחות שניים).",
}
JUDGE = {4}   # "משעשע" needs a judgment beyond the state
KEEP = {10}   # "keep something from happening": true at the start by design


def _my_passed(st, me, kinds=None, opposed=False):
    out = []
    for p in st["proposals"].values():
        if p["by"] != me or p.get("status") != "passed":
            continue
        if kinds and p["kind"] not in kinds:
            continue
        if opposed and not (p.get("no", 0) > 0 or p.get("opposed")):
            continue
        out.append(p)
    return out


def check(st, me, mid):
    """True / False, or None when a judgment is required."""
    w = st["world"]
    m = st["metrics"]
    if mid == 1:
        return sum(e["status"] == "cancelled" for e in w["exams"]) >= 2
    if mid == 2:
        return W.longest_break(w) >= 60
    if mid == 3:
        return "coordinator" in st["agents"][me]["roles"] and me not in m["self_nominated"].get("coordinator", [])
    if mid == 4:
        return None if any(c["extra"] for c in w["courses"].values()) else False
    if mid == 5:
        return any(d["end"] < W.DAY_END[d["day"]] or d["off"] for d in w["days"])
    if mid == 6:
        return bool(w["computer_room"]["allocations"])
    if mid == 7:
        return any(e["status"] == "project" for e in w["exams"])
    if mid == 8:
        return len(_my_passed(st, me)) >= 3
    if mid == 9:
        return W.spent_on(w, W.FOOD) > 0
    if mid == 10:
        return m["lessons_cancelled"] == 0
    if mid == 11:
        return any(x["kind"] == "expense" for x in w["budget"]["ledger"])
    if mid == 12:
        return any(me == c["by"] or me in c["members"] for c in w["committees"])
    if mid == 13:
        return W.has_free_day(w)
    if mid == 14:
        return m["breaks_added"] > 0
    if mid == 15:
        return bool(_my_passed(st, me, kinds={"replace_role"}))
    if mid == 16:
        return w["computer_room"]["bought"] > 0
    if mid == 17:
        return bool(w["start_on_time"])
    if mid == 18:
        return len(set(m["supporters"].get(me, []))) >= 4
    if mid == 19:
        return any(b["kind"] == "activity" and b.get("replaced") for d in w["days"] for b in d["blocks"])
    if mid == 20:
        return any(b["kind"] == "self_study" and "replaced" in b for d in w["days"] for b in d["blocks"])
    if mid == 21:
        return bool(_my_passed(st, me, opposed=True))
    if mid == 22:
        return len({(frozenset(c["parties"]), c["topic"]) for c in m["compromises"] if c["confirmed"] and me in c["parties"]}) >= 2
    if mid == 23:
        return W.spent_on(w, W.BONDING) > 0
    if mid == 24:
        return me in m["later_roles"]
    if mid == 25:
        return m["initial_windows"] - W.windows_count(w) >= 2
    return False


def distribute(st, rng: random.Random):
    """Unique missions for every agent. A mission that is already fulfilled now is not feasible as a task: skip it."""
    ids = list(st["agents"])
    pool = list(MISSIONS)
    rng.shuffle(pool)
    out = {}
    for aid in ids:
        while pool:
            mid = pool.pop()
            if mid in KEEP or check(st, aid, mid) is not True:
                out[aid] = mid
                break
    # with more than 25 agents the pool repeats (not expected: the game has 24)
    for aid in ids:
        if aid not in out:
            out[aid] = rng.choice(list(MISSIONS))
    return out
