import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from trdr.api.auth import SUPER_ADMIN_EMAIL, AuthService
from trdr.api.main import create_app
from trdr.db import utcnow
from trdr.models import Position, Signal, SignalStatus, market_key, odds_key, set_setting

from .conftest import NOW


@pytest.fixture
def auth_settings(settings):
    return settings.model_copy(update={"google_client_id": "client-test", "jwt_secret": "s" * 48})


@pytest.fixture
def client(auth_settings, session_factory):
    return TestClient(create_app(auth_settings, session_factory))


def auth_headers(client) -> dict[str, str]:
    """Jeton émis directement : la vérification du jeton Google n'est pas testée (clés publiques en ligne)."""
    return {"Authorization": f"Bearer {client.app.state.auth.issue_token(SUPER_ADMIN_EMAIL)}"}


@pytest.fixture
def headers(client):
    return auth_headers(client)


def add_signal(session_factory, **overrides) -> int:
    fields = dict(
        symbol="ETH/USDT", timeframe="4h", candle_time=NOW, price=100.0, stop_loss=95.0,
        take_profit=110.0, rsi=41.0, sma_fast=105.0, sma_slow=98.0,
    )  # fmt: skip
    with session_factory() as session:
        sig = Signal(**(fields | overrides))
        session.add(sig)
        session.commit()
        return sig.id


def test_health_is_public_and_the_rest_is_not(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    for path in ("/api/status", "/api/signals", "/api/positions", "/api/market"):
        assert client.get(path).status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Bearer faux"}).status_code == 401
    assert client.post("/api/signals/1/approve").status_code == 401
    assert client.put("/api/settings/mode", json={"mode": "auto"}).status_code == 401


def test_expired_token_is_refused(auth_settings):
    auth = AuthService(auth_settings)
    assert auth.verify_token(auth.issue_token(SUPER_ADMIN_EMAIL))
    assert not auth.verify_token(auth.issue_token(SUPER_ADMIN_EMAIL, utcnow() - timedelta(days=2)))


def test_without_auth_config_everything_is_closed(settings, session_factory):
    client = TestClient(create_app(settings, session_factory))
    assert client.get("/api/auth/config").json() == {"google_client_id": None}
    assert client.post("/api/auth/google", json={"credential": ""}).status_code == 503
    assert client.get("/api/status").status_code == 401


def modes(client, headers):
    return {a["account"]: a["mode"] for a in client.get("/api/status", headers=headers).json()["accounts"]}


def test_status_and_mode(client, headers):
    status = client.get("/api/status", headers=headers).json()
    assert [(a["account"], a["enabled"], a["mode"]) for a in status["accounts"]] == [("test", True, "auto"), ("real", False, "manual")]
    assert client.put("/api/settings/mode", json={"account": "test", "mode": "manual"}, headers=headers).status_code == 422
    assert client.put("/api/settings/mode", json={"account": "real", "mode": "live"}, headers=headers).status_code == 422
    assert client.put("/api/settings/mode", json={"account": "real", "mode": "auto"}, headers=headers).status_code == 409


def test_real_account_when_configured(auth_settings, session_factory):
    settings = auth_settings.model_copy(update={"real_enabled": True, "kraken_api_key": "k", "kraken_api_secret": "s"})
    client = TestClient(create_app(settings, session_factory))
    headers = auth_headers(client)
    assert client.put("/api/settings/mode", json={"account": "real", "mode": "auto"}, headers=headers).status_code == 200
    assert modes(client, headers) == {"test": "auto", "real": "auto"}


def test_approve_and_reject(client, headers, session_factory):
    first = add_signal(session_factory, created_at=utcnow())
    second = add_signal(session_factory, created_at=utcnow(), candle_time=NOW + timedelta(hours=4))

    assert client.get("/api/status", headers=headers).json()["accounts"][0]["pending_signals"] == 2
    assert client.post(f"/api/signals/{first}/approve", headers=headers).json()["status"] == SignalStatus.APPROVED
    assert client.post(f"/api/signals/{first}/approve", headers=headers).status_code == 409
    assert client.post(f"/api/signals/{second}/reject", headers=headers).json()["status"] == SignalStatus.REJECTED
    assert client.post("/api/signals/999/approve", headers=headers).status_code == 404
    assert [s["id"] for s in client.get("/api/signals", headers=headers).json()] == [second, first]

    real = add_signal(session_factory, created_at=utcnow(), account="real")
    assert [s["id"] for s in client.get("/api/signals?account=real", headers=headers).json()] == [real]
    assert client.get("/api/status", headers=headers).json()["accounts"][1]["pending_signals"] == 1


def test_expired_signal_cannot_be_approved(client, headers, session_factory):
    old = add_signal(session_factory, created_at=utcnow() - timedelta(hours=13))
    assert client.post(f"/api/signals/{old}/approve", headers=headers).status_code == 409
    assert client.get("/api/signals", headers=headers).json()[0]["status"] == SignalStatus.EXPIRED


def test_close_position(client, headers, session_factory):
    with session_factory() as session:
        position = Position(symbol="ETH/USDT", entry_price=100.0, quantity=0.2, cost=20.0, stop_loss=95.0, take_profit=110.0)
        session.add(position)
        session.commit()
        position_id = position.id

    body = client.post(f"/api/positions/{position_id}/close", headers=headers).json()
    assert body["close_requested"] is True
    assert body["opened_at"].endswith("Z") or body["opened_at"].endswith("+00:00")
    assert len(client.get("/api/positions?status=open", headers=headers).json()) == 1
    assert client.get("/api/positions?status=closed", headers=headers).json() == []


def candle_state(close, rsi, **conditions):
    return {"time": NOW.isoformat(), "close": close, "sma_slow": 95.0, "bb_upper": 110.0, "rsi": rsi,
            "trend": True, "breakout": False, "momentum": False} | conditions  # fmt: skip


def test_market(client, headers, session_factory):
    assert client.get("/api/market", headers=headers).json() == [{"symbol": "ETH/USDT", "live": None, "odds": None}]

    stats = {"count": 10, "win_rate": 0.4, "avg_return": 0.01}
    with session_factory() as session:
        set_setting(session, market_key("ETH/USDT"), json.dumps({
            "updated_at": NOW.isoformat(), "price": 101.0, "change_24h": 0.02, "last_close": NOW.isoformat(), "next_close": NOW.isoformat(),
            "closed": candle_state(100.0, 48.0), "live": candle_state(101.0, 57.3),
        }))  # fmt: skip
        set_setting(session, odds_key("ETH/USDT"), json.dumps({
            "computed_at": NOW.isoformat(), "since": NOW.isoformat(), "until": NOW.isoformat(),
            "strategy": stats, "any_time": stats,
            "buckets": [stats | {"above_sma": True, "rsi_from": 40}, stats | {"above_sma": True, "rsi_from": 50, "count": 7}],
        }))  # fmt: skip
        session.commit()

    market = client.get("/api/market", headers=headers).json()[0]
    assert market["live"]["live"]["rsi"] == 57.3
    assert market["odds"]["now"] == stats | {"above_sma": True, "rsi_from": 50, "count": 7}  # RSI en cours : 57,3
    assert "buckets" not in market["odds"]
