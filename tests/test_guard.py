"""Public-demo protections: request limits, paid-credit cap, phone-line token."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient  # noqa: E402

from app import guard  # noqa: E402
from app.main import app  # noqa: E402


def test_rate_limit_blocks_a_flood_but_not_normal_use():
    ok = [guard.allow("1.2.3.4", "/api/turn", now=1000 + i * 0.1) for i in range(70)]
    assert all(ok[:60]) and not any(ok[60:])
    assert guard.allow("5.6.7.8", "/api/turn", now=1000)          # other people unaffected
    assert guard.allow("1.2.3.4", "/api/turn", now=1000 + 120)     # and it recovers after a minute


def test_unlisted_paths_are_never_limited():
    assert all(guard.allow("9.9.9.9", "/static/app.js", now=1) for _ in range(500))


def test_daily_sarvam_cap(monkeypatch):
    monkeypatch.setenv("SARVAM_DAILY_LIMIT", "3")
    guard._day.update(date="", count=0)
    assert [guard.sarvam_budget_ok() for _ in range(5)] == [True, True, True, False, False]


def test_config_never_leaks_keys(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "sk-secret-123")
    body = TestClient(app).get("/api/config").text
    assert "sk-secret-123" not in body


def test_phone_ws_refuses_strangers(monkeypatch):
    monkeypatch.setenv("PHONE_WS_TOKEN", "abc")
    c = TestClient(app)
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/phone/ws?t=wrong") as ws:
            ws.receive_text()
    assert "t=abc" in c.post("/phone/answer").text            # Vobiz is told the right URL


def test_incident_ids_keep_counting_after_reset_of_list():
    from app import incidents
    incidents.reset_incidents()
    a = incidents.match_or_create(12.9, 80.1, "fall", "x")
    b = incidents.match_or_create(13.5, 80.9, "fall", "y")
    assert b["incident"]["id"] == a["incident"]["id"] + 1
