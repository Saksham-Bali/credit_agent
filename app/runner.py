"""Runs the graph for the API: background start, synchronous resume with a per-run lock, persistence."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date

from langgraph.types import Command

from app.graph.review_rules import ReviewError, validate_review
from app.observability import REVIEWS, RUN_DURATION, get_logger
from app.resilience import RunFailure
from app.schemas import CreditDecision
from app.store import Store

log = get_logger(__name__)
TERMINAL = {"booked", "declined", "referred", "needs_clarification", "out_of_scope", "booking_failed", "failed",
            "approved"}


def summarize(state: dict) -> dict:
    d = state.get("decision") or {}
    b = state.get("borrower") or {}
    return {
        "borrower": b.get("name"), "ticker": b.get("ticker"), "as_of": state.get("as_of"),
        "recommendation": d.get("recommendation"), "policy_recommendation": d.get("policy_recommendation"),
        "final_rating": d.get("final_rating"), "approval_levels": d.get("approval_levels"),
        "l2_reasons": d.get("l2_reasons"), "verification": (state.get("verification") or {}).get("status"),
        "clarification": state.get("clarification"), "degraded": state.get("degraded"),
    }


def review_payload(state: dict) -> dict:
    return {
        "memo_markdown": state.get("memo_markdown"), "decision": state.get("decision"), "flags": state.get("flags"),
        "verification": state.get("verification"), "reviews": state.get("reviews"),
        "edit_cycles": state.get("edit_cycles"), "metrics": {k: v for k, v in (state.get("metrics") or {}).items()
                                                             if k in ("leverage_pf", "coverage_pf", "facility_amount",
                                                                      "tenor_years")},
        "risk_flags": state.get("risk_flags"), "degraded": state.get("degraded"),
    }


def to_credit_decision(state: dict) -> dict:
    ev = state.get("evidence") or {}
    b = state.get("borrower")
    if b and state.get("blind"):
        b = {**b, "name": b["alias"]}
    cd = CreditDecision(
        run_id=state.get("run_id", ""), status=state.get("status", "failed"), mode=state.get("mode", "live"),
        as_of=state.get("as_of") or date.today().isoformat(), borrower=b, request=state.get("request"),
        metrics=state.get("metrics") or {}, flags=state.get("flags") or [], assessment=state.get("assessment"),
        decision=state.get("decision"), memo_markdown=state.get("memo_markdown"),
        evidence=[e for e in ev.values() if e["kind"] != "xbrl_fact" or e["id"] in _cited_facts(state)],
        verification=state.get("verification") or {}, reviews=state.get("reviews") or [],
        final_decision=state.get("final_decision"), booking=state.get("booking"),
        degraded=state.get("degraded") or [], usage=state.get("usage") or {}, status_reason=state.get("status_reason"),
    )
    return cd.model_dump(mode="json")


def _cited_facts(state) -> set[str]:
    return {i for m in (state.get("metrics") or {}).values() for i in m.get("inputs", []) if i.startswith("F")}


class Runner:
    def __init__(self, graph, store: Store, deps_factory, timeout_s: int = 180):
        self.graph = graph
        self.store = store
        self.deps_factory = deps_factory
        self.timeout_s = timeout_s
        self.locks: dict[str, asyncio.Lock] = {}
        self.tasks: dict[str, asyncio.Task] = {}
        self.cases: dict[str, str] = {}  # offline demo: run_id -> snapshot case

    def _cfg(self, run_id: str) -> dict:
        return {"configurable": {"thread_id": run_id, "deps": self.deps_factory(self.cases.get(run_id))}}

    def state(self, run_id: str) -> dict:
        snap = self.graph.get_state({"configurable": {"thread_id": run_id}})
        return snap.values if snap else {}

    def persist(self, run_id: str) -> dict:
        st = self.state(run_id)
        status = st.get("status") or "failed"
        result = to_credit_decision(st) if status in TERMINAL else {}
        summary = summarize(st)
        if status in ("awaiting_l1", "awaiting_l2"):
            summary["review_payload"] = review_payload(st)
        self.store.update_run(run_id, status, st.get("status_reason"), summary, result)
        return st

    async def start(self, text: str, requester_id: str, as_of: str | None, case: str | None = None) -> str:
        run_id = uuid.uuid4().hex[:16]
        if case:
            self.cases[run_id] = case
        self.store.create_run(run_id, requester_id, text)
        init = {"run_id": run_id, "request_text": text, "requester_id": requester_id, "as_of_override": as_of,
                "mode": "live", "blind": False}
        self.tasks[run_id] = asyncio.create_task(self._run(run_id, init))
        return run_id

    async def _run(self, run_id: str, init: dict) -> None:
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        try:
            await asyncio.wait_for(asyncio.to_thread(self.graph.invoke, init, self._cfg(run_id)), self.timeout_s)
            st = self.persist(run_id)
            for d in st.get("degraded") or []:
                self.store.audit(run_id, "system", "degraded", {"item": d})
        except TimeoutError:
            self.store.update_run(run_id, "failed", "timeout", {}, {})
        except RunFailure as e:
            log.error("run_failed", run_id=run_id, reason=e.reason, msg=str(e)[:200])
            self.store.update_run(run_id, "failed", e.reason, {}, {})
        except Exception as e:  # never leak a stack trace through the API
            log.error("run_crashed", run_id=run_id, error=repr(e)[:300])
            self.store.update_run(run_id, "failed", "internal_error", {}, {})
        finally:
            RUN_DURATION.observe(loop.time() - t0)

    def lock(self, run_id: str) -> asyncio.Lock:
        return self.locks.setdefault(run_id, asyncio.Lock())

    async def review(self, run_id: str, rd: dict) -> dict:
        lk = self.lock(run_id)
        if lk.locked():
            raise ReviewError(409, "another review of this run is being processed")
        async with lk:
            st = self.state(run_id)
            if not st:
                raise ReviewError(404, "run not found")
            try:
                validate_review(st, rd)
            except ReviewError as e:
                self.store.audit(run_id, rd.get("reviewer_id", "?"), "review_rejected",
                                 {"code": e.code, "message": e.message, "decision": rd.get("decision")})
                raise
            self.store.audit(run_id, rd["reviewer_id"], "review_submitted",
                             {"level": rd["level"], "decision": rd["decision"], "comment": rd.get("comment"),
                              "edits": rd.get("edits")})
            REVIEWS.labels(rd["level"], rd["decision"]).inc()
            await asyncio.wait_for(asyncio.to_thread(self.graph.invoke, Command(resume=rd), self._cfg(run_id)), 90)
            st = self.persist(run_id)
            if st.get("booking") is not None:
                bk = st["booking"]
                self.store.audit(run_id, "system", "booking_attempted", {})
                self.store.audit(run_id, "system", "booking_succeeded" if bk.get("facility_id") else "booking_failed",
                                 bk)
            return {"run_id": run_id, "status": st.get("status")}
