import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("MOCK_AI", "1")
    monkeypatch.setenv("DEV_PAY", "1")
    monkeypatch.setenv("FREE_PER_DAY", "2")
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    for m in [m for m in sys.modules if m.startswith("app")]:
        del sys.modules[m]
    from fastapi.testclient import TestClient
    from app import main
    return TestClient(main.app)


def wait(client, rid, key):
    for _ in range(100):
        d = client.get(f"/api/reports/{rid}").json()
        if d[key] in ("done", "failed"):
            return d
        time.sleep(0.1)
    raise AssertionError("timed out")


BODY = {"niche": "coffee shop", "location": "Trento, Italy", "name": "Bean"}


def test_preview_then_pay_then_full(client):
    rid = client.post("/api/reports", json=BODY).json()["id"]
    d = wait(client, rid, "preview_status")
    assert d["preview_status"] == "done" and not d["paid"]
    assert "report" not in d
    t = d["teaser"]
    assert len(t["recommendations"]) == 1 and t["locked"]["recommendations"] == 2
    # The teaser must not leak what the paid report sells.
    assert all("weaknesses" not in c and "pricing" not in c for c in t["competitors"])

    assert client.post(f"/api/reports/{rid}/checkout").json() == {"paid": True}
    d = wait(client, rid, "full_status")
    assert d["paid"] and len(d["report"]["competitors"]) == 6
    # Paying twice does not start a second run.
    assert client.post(f"/api/reports/{rid}/checkout").json() == {"paid": True}


def test_validation_limit_and_404(client):
    assert client.post("/api/reports", json={"niche": "x", "location": ""}).status_code == 422
    assert client.post("/api/reports", json=BODY).status_code == 200
    assert client.post("/api/reports", json=BODY).status_code == 200
    assert client.post("/api/reports", json=BODY).status_code == 429
    assert client.get("/api/reports/nope").status_code == 404


def test_checkout_without_stripe_is_refused(client, monkeypatch):
    from app import main
    monkeypatch.setattr(main, "DEV_PAY", False)
    rid = client.post("/api/reports", json=BODY).json()["id"]
    assert client.post(f"/api/reports/{rid}/checkout").status_code == 503
    assert client.post("/api/stripe/webhook", content=b"{}").status_code == 400
    assert not client.get(f"/api/reports/{rid}").json()["paid"]


def test_failed_run_can_be_retried(client, monkeypatch):
    from app import agent, main
    calls = {"n": 0}

    def flaky(inp, depth, lang, on_stage=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise agent.AgentError("boom")
        return __import__("app.mock", fromlist=["x"]).mock_report(inp, depth)

    monkeypatch.setattr(main.agent, "run", flaky)
    rid = client.post("/api/reports", json=BODY).json()["id"]
    d = wait(client, rid, "preview_status")
    assert d["preview_status"] == "failed" and d["error"] == "boom"
    assert client.post(f"/api/reports/{rid}/retry").status_code == 200
    assert wait(client, rid, "preview_status")["preview_status"] == "done"


def test_play_purchase_unlocks_the_report_google_names(client, monkeypatch):
    from app import main, play
    rid = client.post("/api/reports", json=BODY).json()["id"]
    other = client.post("/api/reports", json=BODY).json()["id"]
    wait(client, rid, "preview_status")
    consumed = []
    monkeypatch.setattr(play, "verify", lambda token: rid)
    monkeypatch.setattr(play, "consume", consumed.append)
    r = client.post("/api/play/verify", json={"purchase_token": "tok-1234567890"})
    assert r.json() == {"paid": True, "id": rid} and consumed == ["tok-1234567890"]
    assert wait(client, rid, "full_status")["paid"]
    assert not client.get(f"/api/reports/{other}").json()["paid"]

    def bad(token):
        raise play.Invalid("Purchase not found.")
    monkeypatch.setattr(play, "verify", bad)
    assert client.post("/api/play/verify", json={"purchase_token": "forged-token-000"}).status_code == 400


def test_play_not_configured_flag_and_delete(client):
    rid = client.post("/api/reports", json=BODY).json()["id"]
    assert client.post("/api/play/verify", json={"purchase_token": "tok-1234567890"}).status_code == 503
    assert client.post(f"/api/reports/{rid}/flag", json={"reason": "wrong competitor"}).status_code == 200
    assert client.delete(f"/api/reports/{rid}").status_code == 200
    assert client.get(f"/api/reports/{rid}").status_code == 404
    assert client.get("/privacy").status_code == 200 and client.get("/terms").status_code == 200


def test_app_store_purchase_unlocks_the_report_apple_names(client, monkeypatch):
    from app import apple
    rid = client.post("/api/reports", json=BODY).json()["id"]
    other = client.post("/api/reports", json=BODY).json()["id"]
    token = wait(client, rid, "preview_status")["app_token"]
    assert apple.rid_from_token(token.upper()) == rid
    assert client.post("/api/apple/verify", json={"transaction_id": "2000000123456789"}).status_code == 503
    tx = {"bundleId": apple.BUNDLE, "productId": apple.PRODUCT, "appAccountToken": token}
    monkeypatch.setattr(apple, "_fetch", lambda tid: tx)
    r = client.post("/api/apple/verify", json={"transaction_id": "2000000123456789"})
    assert r.json() == {"paid": True, "id": rid}
    assert wait(client, rid, "full_status")["paid"]
    assert not client.get(f"/api/reports/{other}").json()["paid"]
    for bad in ({**tx, "revocationDate": 1}, {**tx, "productId": "other"}, {**tx, "bundleId": "x.y"},
                {**tx, "appAccountToken": None}):
        monkeypatch.setattr(apple, "_fetch", lambda tid, bad=bad: bad)
        assert client.post("/api/apple/verify", json={"transaction_id": "2000000123456780"}).status_code == 400
    assert client.post("/api/apple/verify", json={"transaction_id": "../x"}).status_code == 400
