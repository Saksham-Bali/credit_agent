"""One test per core failure row."""

import json
from datetime import date

import httpx
import pytest
import respx
from pydantic import BaseModel

from app.data.fred import FredClient, pick_observation, series_for
from app.data.provider import FaultyProvider
from app.data.sec_client import SecClient
from app.llm.guard import LLMGateway, ResponseCache, Usage
from app.resilience import RateUnavailable, RunFailure, SecForbidden, SecUnavailable
from tests.fakes import FakeProvider

UA = "Test Agent test@example.com"
URL = "https://data.sec.gov/submissions/CIK0000027419.json"


def noop(_):
    pass


# ---- SEC ----------------------------------------------------------------------------------------
@respx.mock
def test_sec_success_and_cache(tmp_path):
    route = respx.get(URL).mock(return_value=httpx.Response(200, json={"name": "TARGET CORP"}))
    c = SecClient(UA, tmp_path, sleep=noop)
    assert c.get_json(URL, 3600) == ({"name": "TARGET CORP"}, False)
    assert c.get_json(URL, 3600)[0]["name"] == "TARGET CORP" and route.call_count == 1
    assert route.calls[0].request.headers["User-Agent"] == UA


@respx.mock
def test_sec_403_no_retry(tmp_path):
    route = respx.get(URL).mock(return_value=httpx.Response(403))
    with pytest.raises(SecForbidden):
        SecClient(UA, tmp_path, sleep=noop).get_json(URL, 3600)
    assert route.call_count == 1


@respx.mock
def test_sec_429_then_success(tmp_path):
    route = respx.get(URL).mock(side_effect=[httpx.Response(429, headers={"Retry-After": "0"}),
                                             httpx.Response(200, json={"ok": 1})])
    assert SecClient(UA, tmp_path, sleep=noop).get_json(URL, 3600)[0] == {"ok": 1}
    assert route.call_count == 2


@respx.mock
def test_sec_500_exhausted_uses_stale_cache(tmp_path):
    c = SecClient(UA, tmp_path, sleep=noop)
    respx.get(URL).mock(return_value=httpx.Response(200, json={"v": 1}))
    c.get_json(URL, 3600)
    respx.get(URL).mock(return_value=httpx.Response(500))
    data, degraded = c.get_json(URL, ttl=0)  # force refresh
    assert data == {"v": 1} and degraded


@respx.mock
def test_sec_500_no_cache_fails(tmp_path):
    respx.get(URL).mock(return_value=httpx.Response(503))
    with pytest.raises(SecUnavailable):
        SecClient(UA, tmp_path, sleep=noop).get_json(URL, 3600)


@respx.mock
def test_sec_timeout_and_malformed(tmp_path):
    respx.get(URL).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(SecUnavailable):
        SecClient(UA, tmp_path, sleep=noop).get_json(URL, 3600)
    respx.get(URL).mock(return_value=httpx.Response(200, content=b"<html>not json"))
    with pytest.raises(SecUnavailable):
        SecClient(UA, tmp_path / "b", sleep=noop).get_json(URL, 3600)


def test_sec_requires_user_agent(tmp_path):
    with pytest.raises(ValueError):
        SecClient("", tmp_path)


# ---- FRED ---------------------------------------------------------------------------------------
def test_fred_series_and_pick():
    assert series_for(date(2018, 4, 3)) == "SOFR" and series_for(date(2018, 4, 2)) == "DGS3MO"
    obs = [{"date": "2024-11-27", "value": "4.60"}, {"date": "2024-11-28", "value": "."},
           {"date": "2024-12-02", "value": "4.70"}]
    assert pick_observation(obs, date(2024, 11, 30)) == (date(2024, 11, 27), 4.60)


@respx.mock
def test_fred_ok_then_down_uses_cache(tmp_path):
    respx.get("https://api.stlouisfed.org/fred/series/observations").mock(
        return_value=httpx.Response(200, json={"observations": [{"date": "2024-11-27", "value": "4.6"}]}))
    f = FredClient("k", tmp_path, sleep=noop)
    o = f.base_rate(date(2024, 11, 30))
    assert o.series == "SOFR" and o.value == pytest.approx(0.046) and not o.degraded
    respx.get("https://api.stlouisfed.org/fred/series/observations").mock(return_value=httpx.Response(500))
    o2 = f.base_rate(date(2024, 11, 30))
    assert o2.degraded and o2.value == pytest.approx(0.046)


@respx.mock
def test_fred_down_no_cache_fails(tmp_path):
    respx.get("https://api.stlouisfed.org/fred/series/observations").mock(return_value=httpx.Response(500))
    with pytest.raises(RateUnavailable):
        FredClient("k", tmp_path, sleep=noop).base_rate(date(2024, 11, 30))


def test_faulty_provider_marks_degraded():
    p = FaultyProvider(FakeProvider(), {"sec_down", "fred_down"})
    p.facts(1, date(2024, 12, 1))
    assert p.base_rate(date(2024, 12, 1)).degraded
    assert {"sec_cache", "fred_cache"} <= set(p.degraded)
    with pytest.raises(SecUnavailable):
        FaultyProvider(FakeProvider(), {"sec_down"}, cache_available=False).facts(1, date(2024, 12, 1))


# ---- LLM gateway ---------------------------------------------------------------------------------
class Out(BaseModel):
    answer: str


class FakeModel:
    def __init__(self, behaviours):
        self.behaviours = list(behaviours)
        self.calls = 0

    def with_structured_output(self, schema, include_raw=False):
        return self

    def bind_tools(self, tools):
        return self

    def invoke(self, msgs):
        self.calls += 1
        b = self.behaviours.pop(0) if self.behaviours else self.behaviours_last
        self.behaviours_last = b
        if isinstance(b, Exception):
            raise b
        return b


class RateLimited(Exception):
    def __str__(self):
        return "429 Too Many Requests"


MSGS = [{"role": "user", "content": "hi"}]


def gw(models: dict, tmp_path=None, **kw):
    cache = ResponseCache(tmp_path / "c.db") if tmp_path else ResponseCache(None)
    return LLMGateway(list(models), cache=cache, model_factory=lambda s: models[s], sleep=noop, **kw)


def ok(answer="yes"):
    return {"raw": None, "parsed": Out(answer=answer), "parsing_error": None}


def test_llm_429_falls_back_and_records_degraded():
    m1, m2 = FakeModel([RateLimited(), RateLimited()]), FakeModel([ok("fb")])
    u = Usage()
    out = gw({"a:primary": m1, "b:fallback": m2}).structured(Out, MSGS, u)
    assert out.answer == "fb" and "llm_fallback:b:fallback" in u.degraded


def test_llm_all_rate_limited_quota_exhausted():
    m1, m2 = FakeModel([RateLimited()] * 5), FakeModel([RateLimited()] * 5)
    with pytest.raises(RunFailure) as e:
        gw({"a:x": m1, "b:y": m2}).structured(Out, MSGS, Usage())
    assert e.value.reason == "llm_quota_exhausted"


def test_llm_5xx_retries_then_succeeds():
    m = FakeModel([TimeoutError("t"), ConnectionError("5xx"), ok()])
    assert gw({"a:x": m}).structured(Out, MSGS, Usage()).answer == "yes" and m.calls == 3


def test_llm_unavailable_after_retries():
    m = FakeModel([ConnectionError("down")] * 10)
    with pytest.raises(RunFailure) as e:
        gw({"a:x": m}, retries=2).structured(Out, MSGS, Usage())
    assert e.value.reason == "llm_unavailable"


def test_structured_output_repair_once():
    bad = {"raw": None, "parsed": None, "parsing_error": ValueError("missing answer")}
    m = FakeModel([bad, ok("fixed")])
    u = Usage()
    assert gw({"a:x": m}).structured(Out, MSGS, u).answer == "fixed" and u.llm_calls == 2
    m2 = FakeModel([bad, bad])
    with pytest.raises(RunFailure) as e:
        gw({"a:x": m2}).structured(Out, MSGS, Usage())
    assert e.value.reason == "structured_output_invalid"


def test_budget_exceeded():
    u = Usage(max_calls=1)
    g = gw({"a:x": FakeModel([ok(), ok()])})
    g.structured(Out, MSGS, u)
    with pytest.raises(RunFailure) as e:
        g.structured(Out, [{"role": "user", "content": "other"}], u)
    assert e.value.reason == "llm_budget_exceeded"


def test_cache_hit_avoids_model_call(tmp_path):
    m = FakeModel([ok("first")])
    g = gw({"a:x": m}, tmp_path=tmp_path)
    g.structured(Out, MSGS, Usage())
    assert g.structured(Out, MSGS, Usage()).answer == "first" and m.calls == 1


def test_los_idempotency(tmp_path, monkeypatch):
    monkeypatch.setenv("LOS_DB", str(tmp_path / "los.db"))
    import importlib

    import los.main as lm

    importlib.reload(lm)
    from fastapi.testclient import TestClient

    c = TestClient(lm.app)
    r1 = c.post("/facilities", json={"cik": 1}, headers={"Idempotency-Key": "run1"})
    r2 = c.post("/facilities", json={"cik": 1}, headers={"Idempotency-Key": "run1"})
    assert r1.status_code == 201 and r2.status_code == 200 and r1.json()["facility_id"] == r2.json()["facility_id"]
    c.post("/admin/faults", json={"endpoint": "/facilities", "mode": "error_500", "count": 1})
    assert c.post("/facilities", json={"cik": 2}, headers={"Idempotency-Key": "run2"}).status_code == 500
    assert c.post("/facilities", json={"cik": 2}, headers={"Idempotency-Key": "run2"}).status_code == 201
    assert len(c.get("/facilities").json()["facilities"]) == 2
    _ = json
