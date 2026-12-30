import pytest
from orchestrator.seminar import roster


@pytest.fixture(autouse=True)
def no_participants_list(monkeypatch):
    """Tests never depend on the real participants' list (names.local.json on this computer): no list unless a test sets one."""
    monkeypatch.setattr(roster, "names", lambda: [])
