"""Seminar arena: a whole (fast) game with simple fake agents over a mocked network, through the real HTTP API."""
import os, time
os.environ.update(ARENA_ADMIN_TOKEN="admin", ARENA_ALLOW_HTTP="1")
import httpx
from fastapi.testclient import TestClient
from orchestrator.app import app
from orchestrator.seminar import api as seminar_api, questionnaire as Q

H = {"Authorization": "Bearer admin"}


def fake_agent(request):
    """Answers like a minimal agent: ack info, accept requests, the coordinator picks the first option."""
    import json
    body = json.loads(request.content)
    data = next(p["data"] for p in body["params"]["message"]["parts"] if p["kind"] == "data")
    t = data.get("type")
    reply = {"type": "ack"}
    if t in ("nomination", "cosign", "interrupt_request"):
        reply = {"type": "accept"}
    elif t == "collection":
        reply = {"type": "accept", "amount": 5}
    elif t == "tiebreak":
        reply = {"type": "accept", "choice": data["options"][0]}
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"kind": "message", "role": "agent", "messageId": "m",
                                                                                       "parts": [{"kind": "data", "data": reply}]}})


def run_game(n, monkeypatch):
    import orchestrator.app as appmod
    async def card_ok(url, token, code): return url + "/a2a"
    monkeypatch.setattr(appmod, "check_agent", card_ok)
    seminar_api.TRANSPORT = httpx.MockTransport(fake_agent)
    c = TestClient(app)
    room = c.post("/api/rooms", json={"kind": "seminar", "params": {"time_scale": 0.05, "turn_timeout": 10, "vote_window": 15, "expected": n}}, headers=H).json()
    code, key = room["code"], room.get("admin_key")
    for i in range(n):
        r = c.post(f"/api/rooms/{code}/agents", json={"name": f"סוכנת {i+1}", "url": f"http://agent{i}.test", "token": f"tok{i}",
                                                     "questionnaire": Q.encode(["ABCD"[(i + k) % 4] for k in range(Q.N)])})
        assert r.status_code == 200, r.text
    ah = {"Authorization": f"Bearer {key}"} if key else H
    assert c.post(f"/api/rooms/{code}/start", headers=ah).status_code == 200
    end = time.time() + 400
    while time.time() < end:
        st = c.post(f"/api/rooms/{code}/step", headers=ah).json()
        if st["status"] == "finished":
            return c, code, ah, st
        time.sleep(0.05)
    raise AssertionError(f"not finished: {st['phase']}")


def test_full_game_three_agents(monkeypatch):
    c, code, ah, st = run_game(3, monkeypatch)
    view = c.get(f"/api/rooms/{code}").json()
    kinds = {e["kind"] for e in view["log"]}
    assert "phase" in kinds and "result" in kinds
    assert view["results"] and len(view["results"]["missions"]) == 3
    assert not [e for e in view["log"] if e["kind"] == "error"]
