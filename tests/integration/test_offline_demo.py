"""The offline demo runs every preset with no API keys and no network (recorded model responses + snapshots)."""

import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.demo import PRESETS, RESPONSES

EXPECTED = {"target": "awaiting_l1", "riteaid": "awaiting_l1", "biglots": "awaiting_l1", "jpm": "out_of_scope",
            "injection": "awaiting_l1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    if not RESPONSES.exists():
        pytest.skip("offline demo not recorded")
    for k in ("GOOGLE_API_KEY", "GROQ_API_KEY", "FRED_API_KEY", "SEC_USER_AGENT", "EDGAR_IDENTITY"):
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("OFFLINE_DEMO", "on")
    monkeypatch.setenv("API_KEY", "demo-key")
    monkeypatch.setenv("VAR_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
    get_settings.cache_clear()
    from app.main import create_app

    with TestClient(create_app()) as c:
        c.headers["X-API-Key"] = "demo-key"
        yield c
    get_settings.cache_clear()


def wait(c, rid, timeout=60):
    t = time.time()
    while time.time() - t < timeout:
        r = c.get(f"/v1/credit-requests/{rid}").json()
        if r["status"] != "running":
            return r
        time.sleep(0.2)
    raise AssertionError("timeout")


def test_every_preset_replays_offline(client):
    assert client.get("/v1/demo/presets").json()["offline_demo"] is True
    for p in PRESETS:
        rid = client.post("/v1/credit-requests", json={"request_text": p["text"]}).json()["run_id"]
        r = wait(client, rid)
        assert r["status"] == EXPECTED[p["id"]], (p["id"], r["status"], r["status_reason"])
        if r["status"] == "awaiting_l1":
            assert client.get(f"/v1/credit-requests/{rid}/memo").status_code == 200


def test_offline_rejects_free_text(client):
    r = client.post("/v1/credit-requests", json={"request_text": "Assess a $10M loan for Apple"})
    assert r.status_code == 422 and "preset" in r.json()["detail"]
