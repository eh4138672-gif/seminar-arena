import asyncio, os, pathlib, sys
os.environ.update(ARENA_ADMIN_TOKEN="admin", ARENA_ALLOW_HTTP="1")
import httpx, pytest
from fastapi.testclient import TestClient
import orchestrator.app as appmod
from orchestrator.app import MARKET, app, store
from orchestrator.engine import Arena, new_room, pair_key
from orchestrator.store import MemoryStore, SupabaseStore
from orchestrator.validation import build_scenario

c = TestClient(app); H = {"Authorization": "Bearer admin"}

def arena(n=3, **params):
    a = Arena(new_room(build_scenario(MARKET, params)))
    for i in range(n): a.register(f"S{i+1}", f"https://s{i+1}.example/a2a", f"t{i+1}")
    a.st["status"], a.st["round"] = "running", 1
    return a

def say(a, who, text="", mid=None, **msg): return a.receive(who, msg, text, mid)

def test_offers_updates_and_a_sale():
    a = arena()
    assert say(a, "a1", type="offer", item="bike", price=500) is None and say(a, "a1", "ok, less", type="offer", price=450) is None
    assert a.events[-1]["kind"] == "price_update" and a.events[-1]["old_price"] == 500 and a.events[-1]["text"] == "ok, less"
    assert say(a, "a1", type="sold", buyer="a2", price=450) == "this buyer did not offer this price"
    assert say(a, "a2", type="buy", to="a1", price=450) is None and say(a, "a1", type="sold", buyer="a2", price=450) is None
    assert a.trades == [{"item": "bike", "price": 450, "seller": "a1", "buyer": "a2", "round": 1}]

def test_one_sale_and_many_purchases_within_budget():
    a = arena()
    for k in ("a1", "a2"): say(a, k, type="offer", item="same name", price=100)       # equal names are fine, ids decide
    for k in ("a2", "a3"): say(a, k, type="buy", to="a1", price=100)
    assert say(a, "a1", type="sold", buyer="a2", price=100) is None
    assert say(a, "a1", type="sold", buyer="a3", price=100) == "you already sold your product"
    assert say(a, "a2", type="buy", to="a1", price=100) == "this product is already sold"
    assert say(a, "a3", type="buy", to="a1", price=100) == "this product is already sold" and len(a.trades) == 1

def test_budget_is_enforced_across_purchases():
    a = arena(4)
    for k in ("a1", "a2", "a3"): say(a, k, type="offer", item=k, price=200)
    for k in ("a1", "a2", "a3"): assert say(a, "a4", type="buy", to=k, price=200) is None
    assert say(a, "a1", type="sold", buyer="a4", price=200) is None and say(a, "a2", type="sold", buyer="a4", price=200) is None
    assert say(a, "a3", type="sold", buyer="a4", price=200) == "this buyer does not have enough money left"
    assert say(a, "a4", type="buy", to="a3", price=101) == "not enough money left" and a.money_left("a4") == 100

def test_bad_reports_are_refused_not_crashing():
    a = arena()
    for m in ({"type": "offer", "price": "5"}, {"type": "offer", "price": 5}, {"type": "offer", "price": True, "item": "x"}, {"type": "buy", "to": ["a1"], "price": 5},
              {"type": "buy", "to": "a1", "price": 5}, {"type": "sold", "price": 5}, {"type": ["x"]}, {}, {"type": "sold", "buyer": "a1", "price": 5}):
        assert a.receive("a1", m, None, None)
    assert say(a, "a2", mid="m", text="hi", type="say") is None; n = len(a.events)
    assert say(a, "a2", mid="m", text="hi", type="say") is None and len(a.events) == n                    # a retry is not shown twice
    assert "too many messages in one round" in [say(a, "a3", "x", type="say") for _ in range(40)]

def test_rounds_and_endings():
    a = arena(2, max_rounds=2); a.st["round"] = 0
    seen = [a.next_turn() for _ in range(5)]
    assert sorted(seen[:2]) == sorted(seen[2:4]) == ["a1", "a2"] and seen[4] is None and a.st["result"]["reason"] == "time_up"
    a = arena(2, max_rounds=50); a.st["round"] = 0
    while a.next_turn(): pass
    assert a.st["result"]["reason"] == "idle"
    a = arena(2)
    for _ in range(3): a.end_turn("a1", len(a.events), {"error": "ReadTimeout"})
    assert a.agents["a1"]["status"] == "dead" and a.next_turn() == "a2"

def test_briefing_has_keys_but_public_view_has_no_secrets():
    a = arena(); b = a.briefing("a1", "https://arena.example")
    peer = next(x for x in b["agents"] if x["id"] == "a2")
    assert peer["url"] == "https://s2.example/a2a" and peer["key"] == pair_key("t2", a.st["code"], "a1") and "key" not in b["agents"][0]
    assert not any(f"'{t}'" in str(b) for t in ("t1", "t2", "t3", a.st["secret"], a.st["admin_key"]))
    pub = str(appmod.public_view(a.st)); assert "example" not in pub and a.st["secret"] not in pub and "key" not in pub

def test_only_the_right_key_can_report_or_read():
    a = arena(); code = a.st["code"]; store.rooms[code] = a.st
    body = lambda who: {"id": 1, "method": "message/send", "params": {"message": {"messageId": "1", "parts": [{"kind": "data", "data": {"type": "offer", "from": who, "item": "x", "price": 5}}]}}}
    post = lambda who, key: c.post(f"/api/rooms/{code}/a2a", json=body(who), headers={"Authorization": f"Bearer {key}"})
    key = pair_key(a.st["secret"], code, "a1")
    assert post("a1", key).json()["result"]["parts"][0]["data"] == {"type": "ack", "ok": True}
    assert post("a2", key).status_code == 401 and post("a1", "x").status_code == 401 and post("a9", key).status_code == 401
    g = lambda t: c.get(f"/api/rooms/{code}/briefing?me=a1", headers={"Authorization": f"Bearer {pair_key(t, code, 'arena')}"}).status_code
    assert g("t1") == 200 and g("t2") == 401
    for bad in ({}, {"params": []}, {"params": {"message": {"parts": ["x"]}}}): assert c.post(f"/api/rooms/{code}/a2a", json=bad).status_code == 400
    assert c.post(f"/api/rooms/{code}/step").status_code == 401 and c.get(f"/api/rooms/{code}/agent-spec.json").status_code == 200

def test_old_rooms_and_params():
    store.rooms["OLDONE"] = {"code": "OLDONE", "scenario": {"id": "budget", "title": "x"}, "status": "finished", "round": 3, "agents": {}}
    assert c.get("/api/rooms/OLDONE").json()["legacy"] and c.post("/api/rooms/OLDONE/start").status_code == 409
    assert c.post("/api/rooms", json={}).status_code == 401 and c.post("/api/rooms", headers=H, json={"params": {"max_rounds": 0}}).status_code == 400
    assert c.get("/api/rooms", headers=H).status_code == 200

def test_simultaneous_changes_are_not_lost():
    s = MemoryStore()
    async def run():
        await s.create("R", {"n": 0})
        async def add():
            def f(st): st["n"] += 1
            await s.mutate("R", f)
        real = s.get
        async def slow(code):
            st = await real(code); await asyncio.sleep(0.001); return st
        s.get = slow
        await asyncio.gather(*[add() for _ in range(5)])
        return (await real("R"))["n"]
    assert asyncio.run(run()) == 5

