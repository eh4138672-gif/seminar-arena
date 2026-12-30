"""Real games with a participants' list: only listed names connect, and the agent is shown by the full name, also on the map."""
import os
os.environ.update(ARENA_ADMIN_TOKEN="admin", ARENA_ALLOW_HTTP="1")
from fastapi.testclient import TestClient
import orchestrator.app as appmod
from orchestrator.app import app
from orchestrator.seminar import roster

LIST = ["ציבי כהן", "דבורי כהן", "שושי קלינמן", "שושי ברמן"]
H = {"Authorization": "Bearer admin"}


def test_match_rules():
    assert roster.match("ציבי כהן", LIST) == "ציבי כהן"
    assert roster.match("  ציבי   כהן ", LIST) == "ציבי כהן"
    assert roster.match("הסוכנת של שושי ברמן", LIST) == "שושי ברמן"
    assert roster.match("שושי", LIST) is None                       # two Shoshis: not enough
    assert roster.match("מישהי אחרת", LIST) is None


def test_env_list(monkeypatch):
    monkeypatch.undo()                                               # the real names() (conftest turns it off)
    monkeypatch.setenv("SEMINAR_NAMES", '["א ב", "ג ד"]')
    assert roster.names() == ["א ב", "ג ד"]
    monkeypatch.setenv("SEMINAR_NAMES", "א ב, ג ד")
    assert roster.names() == ["א ב", "ג ד"]


def test_listed_names_only_and_full_name_on_the_map(monkeypatch):
    monkeypatch.setattr(roster, "names", lambda: LIST)
    async def card_ok(url, token, code): return url + "/a2a"
    monkeypatch.setattr(appmod, "check_agent", card_ok)
    c = TestClient(app)
    code = c.post("/api/rooms", json={"kind": "seminar"}, headers=H).json()["code"]
    assert c.get(f"/api/rooms/{code}/seminar/roster").json()["names"] == LIST
    r = c.post(f"/api/rooms/{code}/agents", json={"name": "מישהי אחרת", "url": "http://a.test", "token": "t1"})
    assert r.status_code == 400 and "רשימת המשתתפות" in r.json()["detail"]
    assert c.post(f"/api/rooms/{code}/agents", json={"name": "הסוכנת של שושי ברמן", "url": "http://b.test", "token": "t2"}).status_code == 200
    a = next(iter(c.get(f"/api/rooms/{code}").json()["agents"].values()))
    assert a["name"] == "שושי ברמן" and a["short"] == "שושי ברמן"      # the full name, also on the map
    assert "שושי ברמן" not in c.get(f"/api/rooms/{code}/seminar/roster").json()["names"]


def test_no_market_rooms():
    c = TestClient(app)
    r = c.post("/api/rooms", json={"kind": "market"}, headers=H)
    assert r.status_code == 400
    assert "שוק" not in c.get("/").text and "Career" not in c.get("/").text
