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
