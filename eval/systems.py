"""Systems compared on the backtest and the graph runner with the reviewer bot."""

from __future__ import annotations

import uuid
from datetime import date

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.data.companyfacts import parse_companyfacts
from app.finance.metrics import compute_base_metrics
from app.finance.normalize import ALL_TAGS, normalize
from app.graph.build import build_graph
from app.graph.state import Deps
from app.policy.engine import DecideInputs, decide, scorecard
from app.policy.loader import load_policy, sector_group


def s0_altman(provider, case: dict) -> dict:
    as_of = date.fromisoformat(str(case["as_of"]))
    facts = provider.facts(int(case["cik"]), as_of)
    m = compute_base_metrics(normalize(facts, as_of), float(case["amount_usd"]), 3, None, 0.02, as_of)
    z = m["altman_z2"].value
    return {"system": "S0", "altman_z2": z, "flagged_override": z is None or z < 1.10, "recommendation": None,
            "final_rating": None}


def s1_policy(provider, case: dict) -> dict:
    p = load_policy()
    as_of = date.fromisoformat(str(case["as_of"]))
    cik = int(case["cik"])
    facts = provider.facts(cik, as_of)
    norm = normalize(facts, as_of)
    rate = provider.base_rate(as_of)
    m = compute_base_metrics(norm, float(case["amount_usd"]), 3, rate.value, p["pricing"]["reference_spread"], as_of)
    sc = scorecard(m, p)
    sic = provider.submissions(cik)["entity"]["sic"]
    d, _ = decide(DecideInputs(metrics=m, base_rating=sc.base_rating, sector_group=sector_group(sic),
                               amount=float(case["amount_usd"]), tenor_years=3, currency="USD", assessment=None,
                               evidence_ids=set(), missing_core=norm.missing_core, flag_codes=[],
                               mandatory_unresolved=[], verification_failed=False, degraded=[], risk_flags=[],
                               gc_disagreement=False, base_series=rate.series, base_date=rate.obs_date), p)
    return {"system": "S1", "recommendation": d.recommendation, "final_rating": d.final_rating,
            "base_rating": d.base_rating, "refer_reasons": d.refer_reasons, "hard_declines": d.hard_declines}


def revenue_amount(provider, case: dict) -> float:
    """amount = clamp(round_to_5M(0.02 * revenue_ttm), 10M, 150M)."""
    as_of = date.fromisoformat(str(case["as_of"]))
    norm = normalize(provider.facts(int(case["cik"]), as_of), as_of)
    rev = norm.ttm.get("revenue")
    if rev is None or rev.value is None:
        return 10e6
    return float(min(150e6, max(10e6, round(0.02 * rev.value / 5e6) * 5e6)))


def run_agent(deps: Deps, case: dict, blind: bool, text: str | None = None, live_request: bool = False) -> dict:
    """Runs the graph once with the reviewer bot (accepts the recommendation at L1 and L2; booking dry-run)."""
    deps.dry_run_booking = True
    g = build_graph(InMemorySaver())
    rid = f"{case['case_id']}-{uuid.uuid4().hex[:6]}"
    cfg = {"configurable": {"thread_id": rid, "deps": deps}}
    if live_request:
        init = {"run_id": rid, "request_text": text, "mode": "live", "blind": False,
                "as_of_override": str(case.get("as_of") or date.today())}
    else:
        req = {"borrower_query": "Company A" if blind else case.get("name"), "ticker": None if blind else case.get("ticker"),
               "amount_usd": float(case["amount_usd"]), "tenor_years": 3, "facility_type": "revolving_credit_facility",
               "purpose": "general corporate purposes", "currency": "USD", "as_of": str(case["as_of"]),
               "mode": "backtest", "blind": blind}
        amt = f"${float(case['amount_usd']) / 1e6:,.0f} million"
        who = "Company A" if blind else case.get("name", "The borrower")
        text = text or (f"{who} has requested a {amt} three-year revolving credit facility for general "
                        "corporate purposes. Assess it under our policy.")
        init = {"run_id": rid, "request_text": text, "mode": "backtest", "blind": blind, "request": req,
                "borrower": None, "cik_hint": int(case["cik"])}
    g.invoke(init, cfg)
    st = g.get_state(cfg).values
    for _ in range(4):
        status = st.get("status")
        if status not in ("awaiting_l1", "awaiting_l2"):
            break
        level = "L1" if status == "awaiting_l1" else "L2"
        rec = (st.get("decision") or {}).get("recommendation")
        dec = "approve" if rec and rec.startswith("approve") else ("refer" if rec == "refer" else "decline")
        if level == "L2":
            dec = "approve"
        rd = {"level": level, "decision": dec, "reviewer_id": "bot_l1" if level == "L1" else "bot_l2",
              "comment": "reviewer bot", "timestamp": "2026-12-15T00:00:00"}
        g.invoke(Command(resume=rd), cfg)
        st = g.get_state(cfg).values
    return st


def facts_from_snapshot(raw: dict, as_of: date):
    return parse_companyfacts(raw, ALL_TAGS, as_of)
