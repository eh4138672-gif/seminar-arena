"""The demo story for the screen (GET /api/seminar/demo): one complete story, from a request to a decision, run on the
REAL engine (a room of 24 agents, real permissions, the real timetable and the real fund). The explanation lines come
from narrate.py, the server; only the agents' own words (the bubbles) are written here, as an agent would write them.

Names: names.local.json (kept on this computer only, never in Git) if it exists, otherwise names.example.json."""
import json
import pathlib
import random

from . import beats as B
from . import game as G
from . import narrate as N
from . import roles as R
from . import world as W

HERE = pathlib.Path(__file__).parent
ROLE_ROOM = B.ROLE_ROOM          # from world_data.json


def load_names():
    for f in ("names.local.json", "names.example.json"):
        p = HERE / f
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))["names"], f.split(".")[1]
    return [f"סוכנת {i + 1}" for i in range(24)], "none"


def room_of(st, aid):
    for r in st["agents"][aid]["roles"]:
        if r in ROLE_ROOM:
            return ROLE_ROOM[r]
    return None


def agents_public(st):
    return {a: {"id": a, "name": x["name"], "short": N.short(x["name"]), "full": N.full(st, a), "roles": [R.role_title(r) for r in x["roles"]],
                "role_keys": x["roles"], "status": x["status"]} for a, x in st["agents"].items()}


def build(seed=None):
    rnd = random.Random(seed)
    names, source = load_names()
    st = G.new_room({"id": "seminar-demo", "kind": "seminar", "title": "הדגמה", "limits": {"min_agents": 3, "max_agents": 24}}, "הדגמה")
    st["_new_log"] = []
    for i, n in enumerate(names[:24]):
        G.register(st, n, f"http://demo/{i}", "t")
    ids = list(st["agents"])
    order = ids[:]
    rnd.shuffle(order)                                    # the demo hands out roles at random
    seats = [r for r in R.ROLES for _ in range(R.ROLES[r]["seats"])]
    for aid, role in zip(order, seats):
        G.assign_role(st, aid, role)
    holder = lambda role: R.holders(st, role)[0]
    st["status"] = "running"
    st["phase"].update(index=4, key="manage", title="ניהול", stage=None)
    W.add_income(st["world"], 140, "איסוף כספים וירטואלי")
    st["world"]["changes"].append("נאספו 140 ₪ וירטואליים לקופה")

    rep, sch, coord, treas = holder("rep"), holder("scheduler"), holder("coordinator"), holder("treasurer")
    teacher = R.holders(st, "teacher")[0]
    beats, log_seen = [], [0]
    story = {"id": "r1", "title": "הארכת ההפסקה ביום ראשון", "by": rep,
             "stages": ["הוצעה", f"ממתינה לאישור של {st['agents'][coord]['name']}", "הצבעת הכיתה", "החלטה"]}
    requests = [{"id": "r1", "title": story["title"], "status": "פעילה"}]

    def beat(line, result=None, tone=None, actors=(), speaker=None, bubble=None, bubble_kind="say", room=None, move=None,
             stage=None, final=None, votes=None, kind="story", the_story=None, links=None, affected=None):
        new = [e for e in st["recent"] if e["n"] > log_seen[0]]
        log_seen[0] = st["seq"]
        s = the_story or story
        stages = []
        if s is not None and stage is not None:
            for i, label in enumerate(s["stages"]):
                state = "done" if i < stage else "now" if i == stage else "todo"
                if i == len(s["stages"]) - 1 and final:
                    label, state = final
                stages.append({"label": label, "state": state})
        entry = {"n": len(beats) + 1, "kind": kind, "line": line, "result": result, "tone": tone, "actors": list(actors), "speaker": speaker,
                 "bubble": bubble, "bubble_kind": bubble_kind, "room": room, "move": move or {}, "votes": votes, "links": links or [], "affected": affected or [],
                 "story": {"id": s["id"], "title": s["title"], "by": s["by"], "stages": stages} if stages else None,
                 "requests": [dict(r) for r in requests], "metrics": N.metrics(st), "agents": agents_public(st),
                 "phase": {"key": st["phase"]["key"], "title": st["phase"]["title"], "index": st["phase"]["index"]},
                 "log": [{k: e.get(k) for k in ("n", "kind", "from", "to", "text")} for e in new] + [{"n": None, "kind": "line", "from": None, "to": None, "text": line + (" — " + result if result else "")}]}
        beats.append(entry)

    beat(N.phase("manage", "ניהול"), "התפקידים אוישו בבחירות. מעכשיו כל שינוי עובר דרך בעלת התפקיד המתאימה.", "info", kind="phase")

    # 1. the request
    why = "הבנות לא מספיקות לאכול ולהגיע בזמן לשיעור הבא"
    G.receive(st, rep, {"type": "request", "kind": "seminar", "to": sch, "topic": "הארכת ההפסקה ביום ראשון"},
              "ההפסקה אחרי השיעור השני קצרה מדי. אנחנו לא מספיקות לאכול ולהגיע בזמן. אפשר להאריך אותה בעשר דקות?")
    beat(N.request(st, rep, sch, "extend_break", {"day": 0, "minutes": 10}, why), f"ממתינה לתשובה של {st['agents'][sch]['name']}", "wait",
         actors=[rep, sch], speaker=rep, bubble="ההפסקה אחרי השיעור השני קצרה מדי. אנחנו לא מספיקות לאכול ולהגיע בזמן. אפשר להאריך אותה בעשר דקות?",
         bubble_kind="direct", room=room_of(st, sch), move={rep: room_of(st, sch)}, stage=0)

    # 2. the scheduling officer acts; the engine asks for the coordinator's signature too
    G.receive(st, sch, {"type": "action", "kind": "seminar", "action": "extend_break", "day": 0, "after_block": 1, "minutes": 10},
              "אני בעד. מכינה את השינוי במערכת, והוא צריך גם את אישור המרכזת.")
    cid = next(c["id"] for c in st["cosigns"].values() if c["status"] == "pending")
    need = [h for r in st["cosigns"][cid]["need"] for h in R.holders(st, r)] if st["cosigns"][cid].get("need") else [coord]
    need = [n for n in need if n != sch] or [coord]
    beat(N.asks_cosign(st, sch, need, "extend_break", {"day": 0, "minutes": 10}), f"ממתינה לאישור של {N.full(st, need[0])}", "wait",
         actors=[sch, rep], speaker=sch, bubble="אני בעד. מכינה את השינוי במערכת, והוא צריך גם את אישור המרכזת.", bubble_kind="accept",
         room=room_of(st, sch), stage=1)

    # 3. the coordinator wants the class to decide
    beat(f"{N.full(st, coord)} מעבירה את הבקשה להחלטת הכיתה", "לפני ההצבעה: כל אחת יכולה לשכנע", "wait",
         actors=[coord, sch], speaker=coord, bubble="זה משנה את היום לכולן. אני רוצה שהכיתה תחליט, ואז אחתום.",
         room="coordinator", move={sch: "coordinator"}, stage=1)

    # 4. persuasion: a teacher objects
    title = story["title"]
    G.receive(st, teacher, {"type": "say", "kind": "seminar", "to": "all"}, "")
    beat(N.position(st, teacher, "oppose", rep, title, "השיעור שלה יתקצר"), "יש התנגדות. הבקשה עלולה להידחות בהצבעה", "no",
         actors=[teacher], speaker=teacher, bubble="אם ההפסקה תתארך, השיעור במערכות הפעלה יתקצר. כבר עכשיו חסר לנו זמן לחומר.",
         bubble_kind="reject", room="teachers", stage=2)

    # 5. a compromise
    topic = "עשר הדקות יתווספו בסוף היום, והשיעור לא יתקצר"
    beat(N.compromise(st, rep, teacher, topic), f"ממתינה לתשובה של {st['agents'][teacher]['name']}", "wait",
         actors=[rep, teacher], speaker=rep, bubble="מה אם נוסיף את עשר הדקות בסוף היום? כך השיעור שלך לא יתקצר בכלל.",
         bubble_kind="direct", room="teachers", move={rep: "teachers"}, stage=2)
    beat(N.compromise_ok(st, rep, teacher), f"{N.full(st, teacher)} תומכת עכשיו בבקשה", "ok",
         actors=[teacher, rep], speaker=teacher, bubble="בסדר גמור. ככה אני מסכימה, ואצביע בעד.", bubble_kind="accept",
         room="teachers", stage=2, links=[[rep, teacher]])

    # 6. the vote: one summary
    voters = [a for a in ids if st["agents"][a]["status"] == "online"]
    no = [a for a in voters if a != rep and a != teacher][:5]
    yes = [a for a in voters if a not in no]
    beat(N.vote_summary(len(yes), len(no)), "רוב בעד. הבקשה עוברת לחתימת המרכזת", "ok",
         actors=voters, room="yard", move={a: "yard" for a in voters}, stage=2, votes={"yes": yes, "no": no})

    # 7. the decision: the coordinator signs and the ENGINE changes the timetable
    before = N.metrics(st)
    G.apply_cosign(st, cid, coord, True, "הכיתה החליטה. אני מאשרת.")
    done = st["cosigns"][cid]["status"] == "done"
    after = N.metrics(st)
    requests[0]["status"] = "אושרה" if done else "נדחתה"
    if done:
        result, tone, final = N.approved("ההפסקה ביום ראשון התארכה ב-10 דקות", N.changes(before, after)), "ok", ("אושרה", "ok")
    else:
        reason = next((e["text"] for e in reversed(st["recent"]) if e["kind"] == "blocked"), "הפעולה נחסמה")
        result, tone, final = N.rejected(reason), "no", ("נדחתה", "no")
    beat(f"{N.full(st, coord)} חותמת על הבקשה של {N.full(st, rep)}", result, tone,
         actors=[coord, rep, sch], speaker=coord, bubble="הכיתה החליטה. אני מאשרת.", bubble_kind="accept", room="coordinator",
         move={rep: "coordinator", sch: "coordinator", **{a: None for a in voters if a not in (coord, rep, sch)}}, stage=3, final=final,
         affected=B.ACTION_ROOMS["extend_break"] if done else [])

    # 8. a second, short story that is refused by the rules (not enough money)
    cost_ok = sorted((v, k) for k, v in W.ACTIVITIES.items() if v > st["world"]["budget"]["balance"])
    activity = cost_ok[0][1] if cost_ok else "גיבוש"
    s2 = {"id": "r2", "title": f"{activity} לכל הכיתה", "by": treas, "stages": ["הוצעה", "בדיקה בקופה", "החלטה"]}
    requests.append({"id": "r2", "title": s2["title"], "status": "פעילה"})
    beat(f"{N.full(st, treas)} רוצה {N.what(st, 'spend', {'activity': activity})} לכבוד ההחלטה", "הקופה נבדקת", "wait",
         actors=[treas], speaker=treas, bubble=f"בואו נחגוג! אני מזמינה {activity} לכל הכיתה מהקופה.", bubble_kind="proposal",
         room=room_of(st, treas), stage=1, the_story=s2)
    why_not = G.execute(st, treas, "spend", {"activity": activity})
    requests[1]["status"] = "נדחתה" if why_not else "אושרה"
    beat(f"הקופה בודקת את הבקשה של {N.full(st, treas)}", N.rejected(why_not) if why_not else N.approved(f"נקנו {activity}", []),
         "no" if why_not else "ok", actors=[treas], speaker=treas, bubble="צודקות, אין מספיק. נאסוף קודם ונחזור לזה.", bubble_kind="reject",
         room=room_of(st, treas), stage=2, final=("נדחתה", "no") if why_not else ("אושרה", "ok"), the_story=s2)

    # 9. what happened in the end
    beat("סיכום: בקשה אחת אושרה ובקשה אחת נדחתה", N.approved("ההפסקה ביום ראשון ארוכה יותר", N.changes(beats[0]["metrics"], N.metrics(st))).replace("אושר! ", "מה השתנה: "),
         "info", kind="summary", room=None)

    legend = [{"key": k, "title": v["title"]} for k, v in R.ROLES.items()]
    return {"beats": beats, "legend": legend, "names": source}
