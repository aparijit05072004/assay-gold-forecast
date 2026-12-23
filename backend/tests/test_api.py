"""Accounts, alerts, rate limits and the WebSocket, exercised through the real app."""
from __future__ import annotations

import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import security
from app.cache import _MemoryBackend
from app.config import Settings, _check_secrets
from app.main import app
from app.market_clock import last_settled_session
from app.services.broadcaster import broadcaster
from app.services.ticker import Ticker, ticker


@pytest.fixture()
def client(db):
    day = last_settled_session()
    ticker.prices = {"XAUUSD": 4000.0, "USDINR": 90.0, "XAGUSD": 50.0, "DXY": 99.0}
    ticker.closes = {s: [(day, p), (day - timedelta(days=1), p * 0.99)] for s, p in ticker.prices.items()}
    ticker.data_source, ticker.source, ticker.alerts = "synthetic", "simulated", []
    ticker.refresh_alerts()
    return TestClient(app)  # no context manager: the lifespan (training, ticker) stays off


def sign_up(client, email="a@example.com"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 201, r.text
    return r.json()["access_token"], {"Authorization": f"Bearer {r.json()['access_token']}"}


def add_alert(client, headers, target=4100.0, condition="ABOVE"):
    return client.post("/api/v1/alerts", headers=headers,
                       json={"symbol": "XAUUSD", "condition": condition, "target_value": target})


def test_register_login_and_duplicate(client):
    _, headers = sign_up(client)
    assert client.get("/api/v1/auth/me", headers=headers).json()["email"] == "a@example.com"
    again = client.post("/api/v1/auth/register", json={"email": "A@example.com", "password": "password123"})
    assert again.status_code == 409
    bad = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "nope"})
    assert bad.status_code == 401


def test_register_race_is_a_conflict_not_a_crash(client, monkeypatch):
    sign_up(client)
    monkeypatch.setattr("sqlalchemy.orm.Session.scalar", lambda *a, **k: None)  # both requests saw "no such user"
    r = client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": "password123"})
    assert r.status_code == 409


def test_spoofed_forwarded_header_does_not_reset_the_limit(client):
    codes = [client.post("/api/v1/auth/login", json={"email": f"u{i}@example.com", "password": "x"},
                         headers={"X-Forwarded-For": f"9.9.9.{i}"}).status_code for i in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429] * 2


def test_alerts_belong_to_their_owner(client):
    _, alice = sign_up(client, "alice@example.com")
    _, bob = sign_up(client, "bob@example.com")
    alert = add_alert(client, alice).json()
    assert client.get("/api/v1/alerts", headers=bob).json() == []
    assert client.delete(f"/api/v1/alerts/{alert['id']}", headers=bob).status_code == 404


def test_rearm_follows_the_same_rules_as_create(client):
    _, headers = sign_up(client)
    alert = add_alert(client, headers).json()
    ticker.prices["XAUUSD"] = 4200.0
    ticker._evaluate_alerts(ticker.snapshot())
    assert client.get("/api/v1/alerts", headers=headers).json()[0]["status"] == "TRIGGERED"
    url = f"/api/v1/alerts/{alert['id']}/rearm"
    assert client.post(url, headers=headers).status_code == 422  # price is still past the target
    ticker.prices["XAUUSD"] = 4000.0
    assert client.post(url, headers=headers).json()["status"] == "ACTIVE"


def test_alert_reaches_only_its_owner_over_websocket(client):
    alice_token, alice = sign_up(client, "alice@example.com")
    bob_token, _ = sign_up(client, "bob@example.com")
    add_alert(client, alice)
    with client.websocket_connect("/ws/spot-ticker") as anon, \
         client.websocket_connect("/ws/spot-ticker") as bob, \
         client.websocket_connect("/ws/spot-ticker") as owner:
        for ws in (anon, bob, owner):
            assert ws.receive_json()["type"] == "tick"
        anon.send_json({"type": "auth", "token": "forged"})
        anon.send_text("not json")
        bob.send_json({"type": "auth", "token": bob_token})
        owner.send_json({"type": "auth", "token": alice_token})
        wait_until(lambda: sum(s.user_id is not None for s in broadcaster._subs) == 2)
        ticker.prices["XAUUSD"] = 4200.0
        ticker._evaluate_alerts(ticker.snapshot())
        broadcaster.publish({"type": "end"})
        event = owner.receive_json()
        assert event["type"] == "alert" and "user_id" not in event
        assert anon.receive_json()["type"] == "end"
        assert bob.receive_json()["type"] == "end"


def wait_until(check, tries=100):
    for _ in range(tries):
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("condition not reached")


def test_simulated_ticks_over_real_history_never_alert(monkeypatch):
    t = Ticker()
    t.data_source, t.source = "yfinance", "simulated"
    assert not t.trusted
    assert t.mode == "yfinance"  # auto follows the history
    t.source = "yfinance"
    assert t.trusted


def test_admin_token_required_away_from_localhost(client):
    assert client.post("/api/v1/system/pipeline/run?mode=daily").status_code == 403  # peer is "testclient"
    assert client.post("/api/v1/system/pipeline/run?mode=daily", headers={"X-Admin-Token": "wrong"}).status_code == 403


@pytest.mark.parametrize("secret", ["", "change-me-in-production-please-32+chars", "short"])
def test_production_refuses_public_or_weak_secrets(secret):
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        _check_secrets(Settings(_env_file=None, environment="production", jwt_secret=secret, admin_token="x" * 40))


def test_token_signed_with_the_old_public_secret_is_rejected(client):
    import jwt

    forged = jwt.encode({"sub": "anyone"}, "change-me-in-production-please-32+chars", algorithm="HS256")
    assert security.user_id_from_token(forged) is None


def test_memory_cache_is_bounded():
    b = _MemoryBackend()
    for i in range(b.MAX_ENTRIES + 50):
        b.set(f"k{i}", "v", 60)
    assert len(b._data) == b.MAX_ENTRIES
    assert b.get("k0") is None and b.get(f"k{b.MAX_ENTRIES + 49}") == "v"


def test_unknown_horizon_is_rejected(client):
    assert client.get("/api/v1/predictions/accuracy?horizon=99").status_code == 422
