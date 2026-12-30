"""The start of a seminar game: everyone enters without a role, fills the 25-question questionnaire (a code), the vote
opens only when all have finished, and roles = 50% questionnaire fit + 50% share of the votes."""
import json, os, time
os.environ.update(ARENA_ADMIN_TOKEN="admin", ARENA_ALLOW_HTTP="1")
import httpx
import pytest
from fastapi.testclient import TestClient
from orchestrator.app import app
from orchestrator.seminar import api as seminar_api, game as G, questionnaire as Q, roles as R

H = {"Authorization": "Bearer admin"}


def best_answers(role):
    """A questionnaire whose character fits ``role`` best: per question, the option that adds most to that role's fit."""
    out = []
    for q in Q.QUESTIONS:
        gain = lambda opt: sum(Q.Q["role_weights"][role].get(t, 0) * v for t, v in opt["traits"].items())
        out.append("ABCD"[max(range(4), key=lambda i: gain(q["options"][i]))])
    return out


# ---------------------------------------------------------------------------------------------------------------- code
def test_code_roundtrip_and_typos():
    a = best_answers("treasurer")
    code = Q.encode(a)
    assert Q.decode(code) == (a, None)
    assert Q.decode(code.lower().replace("-", " "))[0] == a           # forgiving about case and spacing
    broken = code[:5] + ("B" if code[5] != "B" else "C") + code[6:]
    assert Q.decode(broken)[0] is None and Q.decode("")[0] is None and Q.decode(code[:-3])[0] is None


def test_fits_follow_the_answers():
    for role in R.ROLES:
        fits = Q.fits(best_answers(role))
        assert max(fits, key=fits.get) == role, (role, fits)


# ------------------------------------------------------------------------------------------------------ 50/50 election
def ballot_room(answers_by_agent, votes, role="treasurer"):
    st = G.new_room({"title": "t", "limits": {"min_agents": 1, "max_agents": 24}}, overrides={"seed": 5})
    for nm, ans in answers_by_agent.items():
        G.register(st, nm, f"http://{nm}", "t", answers=ans)
    ids = {st["agents"][a]["name"]: a for a in st["agents"]}
    bid = G.open_ballot(st, "election", R.role_title(role), list(ids.values()), role=role)
    st["ballots"][bid]["votes"] = {ids[v]: [ids[c]] for v, c in votes.items()}
    G.close_ballot(st, bid)
    return [st["agents"][a]["name"] for a in st["agents"] if role in st["agents"][a]["roles"]]


def test_answers_change_the_winner():
    same_votes = {"A": "A", "B": "B"}                                  # one vote each
    assert ballot_room({"A": best_answers("treasurer"), "B": best_answers("computers")}, same_votes) == ["A"]
    assert ballot_room({"A": best_answers("computers"), "B": best_answers("treasurer")}, same_votes) == ["B"]


def test_votes_change_the_winner():
    ans = {"A": best_answers("treasurer"), "B": best_answers("rep"), "C": best_answers("rep"), "D": best_answers("rep")}
    assert ballot_room(ans, {"A": "A", "B": "A", "C": "A", "D": "B"}) == ["A"]
    assert ballot_room(ans, {"A": "B", "B": "B", "C": "B", "D": "B"}) == ["B"]       # all votes outweigh A's better fit


def test_coordinator_tie_is_a_documented_draw():
    st = G.new_room({"title": "t", "limits": {"min_agents": 1, "max_agents": 24}}, overrides={"seed": 9})
    same = best_answers("coordinator")
    a, b = G.register(st, "A", "http://a", "t", answers=same), G.register(st, "B", "http://b", "t", answers=same)
    bid = G.open_ballot(st, "election", "מרכזת", [a, b], role="coordinator")
    st["ballots"][bid]["votes"] = {a: [b], b: [a]}
    assert G.needs_tiebreak(st, st["ballots"][bid]) is None              # never asks the (not yet existing) coordinator
    G.close_ballot(st, bid)
    assert sum("coordinator" in x["roles"] for x in st["agents"].values()) == 1
    assert any("הגרלה מתועדת" in e["text"] and "seed 9" in e["text"] for e in st["recent"])


# ------------------------------------------------------------------------------------- the path from entry to the map
def make_agent(prefs):
    """A fake agent: volunteers for the role it fits best this round, votes per ``prefs`` (role -> name), else itself."""
    def handler(request):
        body = json.loads(request.content)
        data = next(p["data"] for p in body["params"]["message"]["parts"] if p["kind"] == "data")
        me, t = data["to"], data.get("type")
        reply, moves = {"type": "ack"}, []
        if t in ("nomination", "cosign", "interrupt_request"):
            reply = {"type": "accept"}
        elif t == "tiebreak":
            reply = {"type": "accept", "choice": data["options"][0]}
        elif t == "turn":
            if data.get("focus") == "nominate" and data.get("election_round") is not None and not data.get("your_roles"):
                roles = R.ELECTION_ROUNDS[data["election_round"]]
                fit = data.get("your_role_fit") or {}
                best = max(roles, key=lambda r: fit.get(r, {}).get("fit", 0))
                if best == max(fit, key=lambda r: fit[r]["fit"]) or data["election_round"] >= 5:
                    moves.append({"type": "nominate", "role": best, "candidate": me})
            if data.get("focus") == "nominate" and data.get("election_round") is not None:
                for role, who in prefs.get(me, {}).items():          # nominate the classmate she wants for this role
                    if role in R.ELECTION_ROUNDS[data["election_round"]]:
                        cand = next((a["id"] for a in data.get("agents", []) if a["name"] == who), None)
                        if cand and cand != me:
                            moves.append({"type": "nominate", "role": role, "candidate": cand})
            if data.get("focus") == "vote":
                for bal in data.get("open_ballots", []):
                    if bal.get("you_voted") or bal.get("kind") != "election":
                        continue
                    names = {o["name"]: o["id"] for o in bal["options"]}
                    want = prefs.get(me, {}).get(bal.get("role"))
                    choice = names.get(want) or (me if me in names.values() else bal["options"][0]["id"])
                    moves.append({"type": "vote", "ballot_id": bal["id"], "choice": choice if bal["seats"] == 1 else [choice]})
        if moves:
            handler.sent.append((me, data["room"], moves))
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"kind": "message", "role": "agent", "messageId": "m",
                                                                                           "parts": [{"kind": "data", "data": reply}]}})
    handler.sent = []
    return handler


def play_elections(monkeypatch, codes, prefs=None):
    import orchestrator.app as appmod
    async def card_ok(url, token, code): return url + "/a2a"
    monkeypatch.setattr(appmod, "check_agent", card_ok)
    agent = make_agent(prefs or {})
    seminar_api.TRANSPORT = httpx.MockTransport(agent)
    c = TestClient(app)
    n = len(codes)
    room = c.post("/api/rooms", json={"kind": "seminar", "params": {"time_scale": 0.05, "turn_timeout": 10, "vote_window": 15, "expected": n}},
                  headers=H).json()
    code = room["code"]
    ah = {"Authorization": f"Bearer {room.get('admin_key') or 'admin'}"}
    # entry: half bring the code now, half later
    for i, qc in enumerate(codes):
        body = {"name": f"משתתפת {i+1}", "url": f"http://agent{i}.test", "token": f"tok{i}"}
        if i % 2 == 0:
            body["questionnaire"] = qc
        assert c.post(f"/api/rooms/{code}/agents", json=body).status_code == 200
    v = c.get(f"/api/rooms/{code}").json()
    assert all(a["roles"] == [] for a in v["agents"].values())              # everyone enters without a role
    assert v["questionnaire"]["done"] == (n + 1) // 2 and v["questionnaire"]["missing"] == n // 2
    r = c.post(f"/api/rooms/{code}/start", headers=ah)
    assert r.status_code == 409 and "סיימו" in r.json()["detail"]           # the vote waits for everyone
    assert c.post(f"/api/rooms/{code}/agents", json={"name": "x", "url": "http://x.test", "token": "t", "questionnaire": "AAAA-B"}).status_code == 400
    assert c.post(f"/api/rooms/{code}/seminar/questionnaire", json={"name": "משתתפת 2", "token": "wrong", "questionnaire": codes[1]}).status_code == 409
    for i in range(1, n, 2):
        r = c.post(f"/api/rooms/{code}/seminar/questionnaire", json={"name": f"משתתפת {i+1}", "token": f"tok{i}", "questionnaire": codes[i]})
        assert r.status_code == 200, r.text
    assert c.get(f"/api/rooms/{code}").json()["questionnaire"]["ready"]
    assert c.post(f"/api/rooms/{code}/start", headers=ah).status_code == 200

    # the moves of the fake agents go back through the real arena endpoint, signed like real agents
    from orchestrator.engine import pair_key
    import orchestrator.app as appmod
    secret = appmod.store.rooms[code]["secret"]
    refused = []
    end = time.time() + 300
    while time.time() < end:
        st = c.post(f"/api/rooms/{code}/step", headers=ah).json()
        while agent.sent:
            me, room_code, moves = agent.sent.pop(0)
            for m in moves:
                body = {"jsonrpc": "2.0", "id": "1", "method": "message/send", "params": {"message": {"kind": "message", "role": "user", "messageId": "x",
                        "parts": [{"kind": "data", "data": {"room": room_code, "from": me, "to": "arena", **m}}]}}}
                r = c.post(f"/api/rooms/{code}/a2a", json=body, headers={"Authorization": f"Bearer {pair_key(secret, room_code, me)}"})
                ans = r.json().get("result", {}).get("parts", [{}])[0].get("data", {}) if r.status_code == 200 else {"reason": r.text}
                if not ans.get("ok", False):
                    refused.append((m["type"], ans.get("reason")))
        view = c.get(f"/api/rooms/{code}", headers=ah).json()
        if view["phase"]["key"] in ("manage", "events", "results"):          # elections are over: the map / management phase
            c.post(f"/api/rooms/{code}/seminar/stop", headers=ah)
            view["_refused"] = refused
            return view
        time.sleep(0.05)
    raise AssertionError("elections did not finish")


def roles_by_name(view):
    return {a["name"]: tuple(sorted(a["role_keys"])) for a in view["agents"].values()}


def test_entry_to_map_and_roles_follow_answers_and_votes(monkeypatch):
    first = [Q.encode(best_answers(r)) for r in ("coordinator", "treasurer", "computers", "rep")]
    swapped = [first[1], first[0], first[3], first[2]]
    v1 = play_elections(monkeypatch, first)
    v2 = play_elections(monkeypatch, swapped)
    r1, r2 = roles_by_name(v1), roles_by_name(v2)
    print("answers A:", r1, "\nanswers B:", r2)
    assert any("coordinator" in x for x in r1.values())
    assert r1 != r2                                                       # different answers -> different roles
    texts = [e["text"] for e in v1["log"] if e["kind"] == "result"]
    assert texts and all("ציון" in t for t in texts if "אף אחת" not in t)     # every round reveals its result with the score
    # same answers, the whole class votes for participant 2 as coordinator
    v3 = play_elections(monkeypatch, first, prefs={f"a{i}": {"coordinator": "משתתפת 2"} for i in range(1, 5)})
    r3 = roles_by_name(v3)
    print("answers A, votes for 2:", r3)
    assert r3 != r1 and "coordinator" in r3["משתתפת 2"]
