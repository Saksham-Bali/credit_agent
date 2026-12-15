"""Live smoke test: needs the running stack (API + LOS), real keys, LLM_CACHE=off.
Run: python -m pytest -m live tests/live -q"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.live
API = os.environ.get("API_BASE_URL", "http://localhost:8000")
LOS = os.environ.get("LOS_PUBLIC_URL", "http://localhost:8001")
H = {"X-API-Key": os.environ.get("API_KEY", "change-me")}
LOG: list[str] = []


def submit(text: str) -> str:
    r = httpx.post(f"{API}/v1/credit-requests", json={"request_text": text, "requester_id": "smoke"}, headers=H)
    assert r.status_code == 202, r.text
    return r.json()["run_id"]


def wait(run_id: str, timeout: int = 240) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        r = httpx.get(f"{API}/v1/credit-requests/{run_id}", headers=H).json()
        if r["status"] != "running":
            return r
        time.sleep(2)
    raise AssertionError("timeout")


def review(run_id, level, decision, reviewer, note=None):
    r = httpx.post(f"{API}/v1/credit-requests/{run_id}/reviews", headers=H, timeout=120,
                   json={"level": level, "decision": decision, "reviewer_id": reviewer, "exception_note": note})
    assert r.status_code == 200, r.text
    return r.json()["status"]


def test_s1_book_jnj():
    rid = submit("$20M two-year revolver for Johnson & Johnson")
    r = wait(rid)
    assert r["status"] == "awaiting_l1", r
    note = "Smoke test override: reviewed policy exceptions manually." \
        if r["summary"]["recommendation"] in ("refer", "decline") else None
    s = review(rid, "L1", "approve", "officer_a", note)
    if s == "awaiting_l2":
        s = review(rid, "L2", "approve", "senior_x")
    assert s == "booked"
    fac = httpx.get(f"{API}/v1/credit-requests/{rid}", headers=H).json()["credit_decision"]["booking"]["facility_id"]
    assert httpx.get(f"{LOS}/facilities/{fac}").status_code == 200
    LOG.append(f"S-1 JNJ: booked {fac}; recommendation {r['summary']['recommendation']}")


def test_s2_jpm_out_of_scope():
    r = wait(submit("$50M revolver for JPMorgan Chase"))
    assert r["status"] == "out_of_scope"
    LOG.append(f"S-2 JPM: out_of_scope ({r['status_reason']})")


def test_s3_decline_no_booking():
    before = len(httpx.get(f"{LOS}/facilities").json()["facilities"])
    rid = submit("$30M three-year revolver for Costco Wholesale")
    r = wait(rid)
    assert r["status"] == "awaiting_l1", r
    assert review(rid, "L1", "decline", "officer_b") == "declined"
    assert len(httpx.get(f"{LOS}/facilities").json()["facilities"]) == before
    LOG.append("S-3 COST: declined at L1, no facility created")


def teardown_module(module):
    out = Path(__file__).resolve().parents[2] / "eval" / "reports" / "smoke_latest.md"
    out.write_text(f"# Smoke test {datetime.now(UTC).isoformat()}\n\n" + "\n".join(f"- {x}" for x in LOG),
                   encoding="utf-8")
