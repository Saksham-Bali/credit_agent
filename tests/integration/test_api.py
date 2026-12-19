import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.graph.build import build_graph, sqlite_checkpointer
from app.graph.review_rules import ReviewError
from app.graph.state import Deps
from app.runner import Runner
from app.store import Store
from tests.fakes import FakeLLM, FakeProvider
from tests.graph_helpers import Booker, policy_index

REQ = "Target Corporation has asked for a $50 million, three-year revolving credit facility for working capital."


def components(tmp_path, booker=None):
    booker = booker or Booker()

    def factory():
        graph = build_graph(sqlite_checkpointer(tmp_path / "cp.db"))
        store = Store(tmp_path / "app.db")
        llm = FakeLLM()

        def deps(case=None):
            return Deps(provider=FakeProvider(), llm=llm, judge=llm, policy_index=policy_index(),
                        index_cache_dir=tmp_path / "idx", book_fn=booker)

        return graph, store, deps, policy_index()

    return factory


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key")
    get_settings.cache_clear()
    from app.main import create_app

    app = create_app(components(tmp_path))
    with TestClient(app) as c:
        c.headers["X-API-Key"] = "test-key"
        yield c
    get_settings.cache_clear()


def wait_status(client, run_id, want, timeout=30):
    t = time.time()
    while time.time() - t < timeout:
        r = client.get(f"/v1/credit-requests/{run_id}").json()
        if r["status"] in want:
            return r
        time.sleep(0.2)
    raise AssertionError(f"status stuck at {r['status']}")


def test_api_end_to_end(client):
    assert client.get("/healthz").status_code == 200
    assert client.post("/v1/credit-requests", json={"request_text": REQ}, headers={"X-API-Key": "bad"}).status_code == 401
    r = client.post("/v1/credit-requests", json={"request_text": REQ, "as_of_date": "2024-12-01"})
    assert r.status_code == 202 and "request_id" in r.headers
    run_id = r.json()["run_id"]
    r = wait_status(client, run_id, {"awaiting_l1", "failed"})
    assert r["status"] == "awaiting_l1", r
    assert r["summary"]["review_payload"]["memo_markdown"]
    assert client.get("/v1/review-queue?level=L1").json()["runs"][0]["run_id"] == run_id
    bad = client.post(f"/v1/credit-requests/{run_id}/reviews", json={"level": "L2", "decision": "approve",
                                                                      "reviewer_id": "senior_x"})
    assert bad.status_code == 409
    ok = client.post(f"/v1/credit-requests/{run_id}/reviews", json={"level": "L1", "decision": "approve",
                                                                     "reviewer_id": "officer_a"})
    assert ok.status_code == 200 and ok.json()["status"] == "awaiting_l2"
    four = client.post(f"/v1/credit-requests/{run_id}/reviews", json={"level": "L2", "decision": "approve",
                                                                       "reviewer_id": "officer_a"})
    assert four.status_code == 422
    done = client.post(f"/v1/credit-requests/{run_id}/reviews", json={"level": "L2", "decision": "approve",
                                                                       "reviewer_id": "senior_x"})
    assert done.json()["status"] == "booked"
    final = client.get(f"/v1/credit-requests/{run_id}").json()
    assert final["credit_decision"]["booking"]["facility_id"].startswith("FAC-")
    assert client.get(f"/v1/credit-requests/{run_id}/memo").headers["content-type"].startswith("text/markdown")
    events = [e["event"] for e in client.get(f"/v1/audit?run_id={run_id}").json()["entries"]]
    assert {"run_started", "review_submitted", "review_rejected", "booking_succeeded"} <= set(events)
    assert client.get("/metrics").status_code == 200
    assert len(client.get(f"/v1/credit-requests/{run_id}/trace").json()["trace"]) > 5


def test_body_limit_and_validation(client):
    assert client.post("/v1/credit-requests", json={"request_text": "x" * 9000}).status_code == 413
    assert client.post("/v1/credit-requests", json={"request_text": ""}).status_code == 422


def test_restart_while_awaiting_l2_then_resume(tmp_path):
    booker = Booker()
    graph, store, deps, _ = components(tmp_path, booker)()
    runner = Runner(graph, store, deps)

    async def flow1():
        rid = await runner.start(REQ, "rm", "2024-12-01")
        await runner.tasks[rid]
        await runner.review(rid, {"level": "L1", "decision": "approve", "reviewer_id": "officer_a"})
        return rid

    rid = asyncio.run(flow1())
    assert store.get_run(rid)["status"] == "awaiting_l2"
    # "restart": brand-new graph, saver and runner on the same files
    graph2, store2, deps2, _ = components(tmp_path, booker)()
    assert store2.mark_interrupted() == 0
    runner2 = Runner(graph2, store2, deps2)
    res = asyncio.run(runner2.review(rid, {"level": "L2", "decision": "approve", "reviewer_id": "senior_x"}))
    assert res["status"] == "booked"
    # duplicate resume does not book twice
    with pytest.raises(ReviewError) as e:
        asyncio.run(runner2.review(rid, {"level": "L2", "decision": "approve", "reviewer_id": "senior_y"}))
    assert e.value.code == 409 and len(booker.facilities) == 1


def test_concurrent_reviews_one_gets_409(tmp_path):
    graph, store, deps, _ = components(tmp_path)()
    runner = Runner(graph, store, deps)

    async def flow():
        rid = await runner.start(REQ, "rm", "2024-12-01")
        await runner.tasks[rid]
        rd = {"level": "L1", "decision": "approve", "reviewer_id": "officer_a"}
        return await asyncio.gather(runner.review(rid, rd), runner.review(rid, rd), return_exceptions=True)

    a, b = asyncio.run(flow())
    errs = [x for x in (a, b) if isinstance(x, ReviewError)]
    assert len(errs) == 1 and errs[0].code == 409


def test_restart_marks_running_failed(tmp_path):
    store = Store(tmp_path / "app.db")
    store.create_run("r1", "rm", "text")
    assert store.mark_interrupted() == 1
    assert store.get_run("r1")["status_reason"] == "interrupted_by_restart"
