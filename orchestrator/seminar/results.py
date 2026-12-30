"""End of game (spec 18): final state, changes, budget, decisions, events, missions and titles.

Titles describe the agents' play only - never an evaluation of the students."""
import os

from . import events as E
from . import missions as M
from . import roles as R
from . import world as W

TITLES = {
    "negotiation": "תואר המשא ומתן",
    "creative": "תואר הפתרון היצירתי",
    "initiative": "תואר היוזמה",
    "cooperation": "תואר שיתוף הפעולה",
    "budget": "תואר ניהול התקציב",
}


def judge_mission(st, aid, mid):
    """AI judgment for missions that need more than the state. Limited retry; None when undecided."""
    if mid == 4:
        extra = [c["name"] for c in st["world"]["courses"].values() if c["extra"]]
        question = f"נפתחו בסמינר הקורסים החדשים הבאים: {extra}. האם לפחות אחד מהם הוא קורס משעשע או מהנה? ענו רק כן או לא."
    else:
        return None
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
    except ImportError:
        return None
    for _ in range(2):
        try:
            client = anthropic.Anthropic(timeout=20, max_retries=1)
            r = client.messages.create(model=os.environ.get("ARENA_JUDGE_MODEL", "claude-haiku-5-5"), max_tokens=10,
                                       messages=[{"role": "user", "content": question}])
            ans = "".join(b.text for b in r.content if b.type == "text").strip()
            if ans.startswith("כן"):
                return True
            if ans.startswith("לא"):
                return False
        except Exception:
            continue
    return None


def compute(st, judge=True):
    w = st["world"]
    m = st["metrics"]
    names = {a: x["name"] for a, x in st["agents"].items()}
    missions = []
    for aid, mid in st["missions"].items():
        ok = M.check(st, aid, mid)
        how = "מצב המשחק"
        if ok is None:
            key = f"{aid}:{mid}"
            if key in st["judge"]:
                ok = st["judge"][key]
            elif judge:
                ok = judge_mission(st, aid, mid)
                st["judge"][key] = ok
            how = "שיפוט AI לפי התיעוד" if ok is not None else "ממתין להכרעת המארגנת"
        if aid in st["mission_overrides"]:
            ok, how = st["mission_overrides"][aid], "הכרעת המארגנת"
        missions.append({"agent": aid, "name": names[aid], "mission": M.MISSIONS[mid], "id": mid, "success": ok, "how": how})

    def best(score):
        vals = {a: score(a) for a in st["agents"]}
        top = max(vals.values(), default=0)
        if top <= 0:
            return None
        return [{"agent": a, "name": names[a], "score": v} for a, v in vals.items() if v == top]

    treasurers = [a for a, x in st["agents"].items() if "treasurer" in x["roles"]]
    expenses = [x for x in w["budget"]["ledger"] if x["kind"] == "expense"]
    titles = {
        "negotiation": best(lambda a: len(m["negotiations"].get(a, [])) * 2 + sum(1 for c in m["compromises"] if c["confirmed"] and a in c["parties"]) * 3),
        "creative": best(lambda a: sum(1 for e in st["events"] if e.get("resolved_by") == a and e.get("solution"))),
        "initiative": best(lambda a: m["proposals_made"].get(a, 0) + m.get("by_agent", {}).get(a, 0)),
        "cooperation": best(lambda a: m["supports_given"].get(a, 0) + m["event_contrib"].get(a, 0)
                            + sum(1 for k in w["budget"]["collections"] for x, v in k["answers"].items() if x == a and v > 0)),
        "budget": best(lambda a: len([x for x in expenses if x.get("by") == a]) * 2 + (1 if a in treasurers and w["budget"]["balance"] >= 0 and expenses else 0)),
    }
    orig = w["original"]
    return {
        "final_schedule": W.public_schedule(w),
        "changes": w["changes"],
        "exams": [{**e, "course_name": w["courses"][e["course"]]["name"], "day_name": W.DAYS[e["day"]],
                   "original_day": W.DAYS[next(o["day"] for o in orig["exams"] if o["id"] == e["id"])]} for e in w["exams"]],
        "assignments": w["assignments"],
        "budget": {"balance": w["budget"]["balance"], "ledger": w["budget"]["ledger"], "management_granted": w["budget"]["mgmt_granted"]},
        "decisions": w["decisions"], "rules": w["rules"], "committees": w["committees"],
        "roles": {a: [R.role_title(r) for r in x["roles"]] for a, x in st["agents"].items() if x["roles"]},
        "events": {"resolved": [E.public(e) for e in st["events"] if e["status"] == "resolved"],
                   "open": [E.public(e) for e in st["events"] if e["status"] == "open"]},
        "missions": missions,
        "missions_success": sum(1 for x in missions if x["success"] is True),
        "titles": {TITLES[k]: v for k, v in titles.items()},
        "windows": {"start": m["initial_windows"], "end": W.windows_count(w)},
        "note": "התארים מתייחסים לסוכנות במשחק בלבד ואינם הערכה של הסטודנטיות.",
    }
