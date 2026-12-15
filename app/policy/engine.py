"""Policy engine: eligibility, scorecard, notch, hard declines, refer rules, exceptions, recommendation
. Pure functions; all thresholds come from policy.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.finance.metrics import finalize_pricing_metrics
from app.policy import routing, structure
from app.policy.loader import group_limits, in_ranges, load_policy
from app.schemas import Assessment, Decision, Edits, MetricValue, PolicyCheck, Pricing

SCORE_FACTORS = ["leverage_pf", "coverage_ref", "current_ratio", "fcf_to_debt", "ebitda_margin", "revenue_growth",
                 "altman_z2", "revenue_ttm"]


# ---- eligibility ------------------------------------------------------------------------------------
def borrower_ineligible_reason(sic: int, has_recent_10k: bool, has_usgaap: bool, policy=None) -> str | None:
    p = policy or load_policy()
    if not has_recent_10k or not has_usgaap:
        return "not_10k_filer"
    if in_ranges(sic, p["eligibility"]["excluded_sic"]):
        return "excluded_sector"
    return None


def facility_ineligible(amount: float | None, tenor: int, currency: str, policy=None) -> list[str]:
    p = (policy or load_policy())["eligibility"]
    why = []
    if amount is None or amount < p["min_amount"]:
        why.append("amount_below_minimum")
    if not (p["min_tenor_years"] <= tenor <= p["max_tenor_years"]):
        why.append("tenor_out_of_range")
    if (currency or "USD").upper() != p["currency"]:
        why.append("currency_not_usd")
    return why


# ---- scorecard --------------------------------------------------------------------------------------
def score_factor(name: str, mv: MetricValue | None, policy=None) -> tuple[int, bool]:
    """Returns (points, missing)."""
    cfg = (policy or load_policy())["scorecard"][name]
    if mv is None or mv.value is None:
        note = (mv.note or "") if mv else ""
        for key, pts in cfg["none_points"].items():
            if key in note.split(";"):
                return int(pts), False
        return int(cfg["worst"]), True
    x = mv.value
    for pts, lo, hi in cfg["buckets"]:
        if (lo is None or x >= lo) and (hi is None or x < hi):
            return int(pts), False
    return int(cfg["worst"]), True


def rating_from_points(points: int, policy=None) -> int:
    for lo, hi, r in (policy or load_policy())["rating_map"]:
        if lo <= points <= hi:
            return int(r)
    return 10


@dataclass
class Scorecard:
    points: dict[str, int]
    total: int
    base_rating: int
    missing: list[str] = field(default_factory=list)


def scorecard(metrics: dict[str, MetricValue], policy=None) -> Scorecard:
    pts, missing = {}, []
    for f in SCORE_FACTORS:
        p, miss = score_factor(f, metrics.get(f), policy)
        pts[f] = p
        if miss:
            missing.append(f)
    total = sum(pts.values())
    return Scorecard(pts, total, rating_from_points(total, policy), missing)


# ---- notch ------------------------------------------------------------------------------------------
def effective_notch(assessment: Assessment | None, evidence_ids: set[str], policy=None) -> tuple[int, str | None]:
    """Applies the notch rule; an invalid notch becomes 0 and returns a reason."""
    if assessment is None or assessment.notch == 0:
        return 0, None
    p = (policy or load_policy())["notch"]
    allowed = p["downgrade_reasons"] if assessment.notch == 1 else p["upgrade_reasons"]
    if assessment.notch_reason_code not in allowed:
        return 0, "notch_reason_not_allowed"
    ev = [e for e in assessment.notch_evidence_ids if e in evidence_ids and e[:1] in ("P", "T")]
    if not ev:
        return 0, "notch_without_evidence"
    return assessment.notch, None


def _v(m: dict[str, MetricValue], k: str):
    x = m.get(k)
    return None if x is None else x.value


def _note(m: dict[str, MetricValue], k: str) -> str:
    x = m.get(k)
    return (x.note or "") if x else ""


# ---- decision ---------------------------------------------------------------------------------------
@dataclass
class DecideInputs:
    metrics: dict[str, MetricValue]
    base_rating: int
    sector_group: str
    amount: float
    tenor_years: int
    currency: str
    assessment: Assessment | None
    evidence_ids: set[str]
    missing_core: list[str]
    flag_codes: list[str]
    mandatory_unresolved: list[str]
    verification_failed: bool
    degraded: list[str]
    risk_flags: list[str]
    gc_disagreement: bool
    base_series: str | None = None
    base_date: date | None = None
    edits: Edits | None = None
    l1_override: bool = False


def recommend(hard: list[str], refer: list[str], exceptions: list[str], final_rating: int, policy=None) -> str:
    p = policy or load_policy()
    lo, hi = p["conditions_ratings"]
    if hard:
        return "decline"
    if [r for r in refer if r != "ANALYST_ESCALATION"]:
        return "refer"
    if exceptions:
        return "approve_with_exception"
    if lo <= final_rating <= hi:
        return "approve_with_conditions"
    return "approve"


def apply_caution(rec: str, caution: str) -> str:
    if caution == "add_conditions" and rec == "approve":
        return "approve_with_conditions"
    if caution == "refer" and rec != "decline":
        return "refer"
    return rec


def decide(inp: DecideInputs, policy=None) -> tuple[Decision, dict[str, MetricValue]]:
    p = policy or load_policy()
    g = group_limits(inp.sector_group, p)
    notch, _ = effective_notch(inp.assessment, inp.evidence_ids, p)
    final_rating = max(1, min(10, inp.base_rating + notch))
    spread = structure.spread_for(final_rating, p)
    metrics = finalize_pricing_metrics(inp.metrics, spread)
    metrics["final_rating"] = MetricValue(id="final_rating", value=final_rating, unit="rating",
                                          formula="clamp(base_rating + notch, 1, 10)", inputs=["base_rating"])
    checks: list[PolicyCheck] = []
    exceptions: list[str] = []

    # eligibility of the facility
    inel = facility_ineligible(inp.amount, inp.tenor_years, inp.currency, p)
    checks.append(PolicyCheck(code="FACILITY_ELIGIBLE", kind="eligibility", description="amount, tenor and currency "
                              "within policy", metric_id="facility_amount", actual=inp.amount,
                              limit=p["eligibility"]["min_amount"], passed=not inel))

    # thresholds (boundary passes)
    lev, lev_note = _v(metrics, "leverage_pf"), _note(metrics, "leverage_pf")
    lev_fail = (lev is not None and lev > g["max_leverage_pf"]) or (lev is None and "nm_negative_ebitda" in lev_note)
    checks.append(PolicyCheck(code="LEVERAGE_ABOVE_MAX", kind="threshold", description="pro forma leverage <= group max",
                              metric_id="leverage_pf", actual=lev, limit=g["max_leverage_pf"], passed=not lev_fail))
    if lev_fail:
        exceptions.append("LEVERAGE_ABOVE_MAX")
    cov, cov_note = _v(metrics, "coverage_pf"), _note(metrics, "coverage_pf")
    cov_fail = (cov is not None and cov < g["min_coverage_pf"]) or (cov is None and "nm_negative_ebitda" in cov_note)
    checks.append(PolicyCheck(code="COVERAGE_BELOW_MIN", kind="threshold", description="pro forma coverage >= group min",
                              metric_id="coverage_pf", actual=cov, limit=g["min_coverage_pf"], passed=not cov_fail))
    if cov_fail:
        exceptions.append("COVERAGE_BELOW_MIN")
    cr = _v(metrics, "current_ratio")
    cr_fail = cr is not None and cr < g["min_current_ratio"]
    checks.append(PolicyCheck(code="CURRENT_RATIO_BELOW_MIN", kind="threshold", description="current ratio >= group min",
                              metric_id="current_ratio", actual=cr, limit=g["min_current_ratio"], passed=not cr_fail))
    if cr_fail:
        exceptions.append("CURRENT_RATIO_BELOW_MIN")
    atr = _v(metrics, "amount_to_revenue")
    atr_max = p["exceptions"]["amount_to_revenue_max"]
    atr_fail = atr is not None and atr > atr_max
    checks.append(PolicyCheck(code="AMOUNT_ABOVE_REVENUE_LIMIT", kind="threshold", description="amount / revenue <= max",
                              metric_id="amount_to_revenue", actual=atr, limit=atr_max, passed=not atr_fail))
    if atr_fail:
        exceptions.append("AMOUNT_ABOVE_REVENUE_LIMIT")
    mt = structure.max_tenor_for(final_rating, p)
    tenor_fail = mt is not None and inp.tenor_years > mt
    checks.append(PolicyCheck(code="TENOR_ABOVE_MAX", kind="threshold", description="tenor <= limit for rating",
                              metric_id="tenor_years", actual=inp.tenor_years, limit=mt, passed=not tenor_fail))
    if tenor_fail:
        exceptions.append("TENOR_ABOVE_MAX")

    covs, cov_exc = structure.covenants_for(final_rating, g, metrics, inp.edits, p) if final_rating <= 8 else ([], [])
    exceptions += [e for e in cov_exc if e not in exceptions]
    for c in covs:
        mid = {"max_total_leverage": "covenant_max_leverage", "min_interest_coverage": "covenant_min_coverage",
               "min_liquidity": "covenant_min_liquidity"}.get(c.type)
        if mid:
            metrics[mid] = MetricValue(id=mid, value=c.level, unit="usd" if c.unit == "usd" else "x",
                                       formula=f"covenant level ({c.type})", inputs=["leverage_pf", "coverage_pf", "cash"])
    for mid in ("covenant_max_leverage", "covenant_min_coverage", "covenant_min_liquidity"):
        metrics.setdefault(mid, MetricValue(id=mid, value=None, unit="usd" if "liquidity" in mid else "x",
                                            formula="covenant level", inputs=[], note="not_applicable"))

    # hard declines
    hard = []
    el = p["eligibility"]
    if inp.amount > el["hold_limit"]:
        hard.append("HOLD_LIMIT_EXCEEDED")
    if final_rating >= p["hard_declines"]["decline_rating_min"]:
        hard.append("RATING_9_OR_WORSE")
    if inp.assessment is not None and inp.assessment.going_concern == "confirmed_doubt":
        hard.append("GOING_CONCERN_CONFIRMED")
    if inel:
        hard.append("INELIGIBLE_FACILITY")
    for code, desc in [("HOLD_LIMIT_EXCEEDED", "amount <= hold limit"), ("RATING_9_OR_WORSE", "final rating <= 8"),
                       ("GOING_CONCERN_CONFIRMED", "no confirmed going-concern doubt"),
                       ("INELIGIBLE_FACILITY", "facility eligible")]:
        checks.append(PolicyCheck(code=code, kind="hard_decline", description=desc, passed=code not in hard))

    # refer rules
    refer = []
    age = _v(metrics, "financials_age_days")
    if age is not None and age > p["refer_rules"]["stale_financials_days"]:
        refer.append("STALE_FINANCIALS")
    if inp.missing_core:
        refer.append("MISSING_CORE_DATA")
    if inp.verification_failed:
        refer.append("VERIFICATION_FAILED")
    if inp.mandatory_unresolved:
        refer.append("MANDATORY_FLAG_UNRESOLVED")
    caution = inp.assessment.caution if inp.assessment else "none"
    if caution == "refer":
        refer.append("ANALYST_ESCALATION")
    for code in ("STALE_FINANCIALS", "MISSING_CORE_DATA", "VERIFICATION_FAILED", "MANDATORY_FLAG_UNRESOLVED",
                 "ANALYST_ESCALATION"):
        checks.append(PolicyCheck(code=code, kind="refer_rule", description=code.lower().replace("_", " "),
                                  passed=code not in refer))

    policy_rec = recommend(hard, refer, exceptions, final_rating, p)
    rec = apply_caution(policy_rec, caution)

    conditions: list[str] = []
    lo, hi = p["conditions_ratings"]
    if lo <= final_rating <= hi:
        conditions.append("Quarterly compliance certificate with covenant calculations.")
    if caution == "add_conditions":
        conditions.append("Enhanced monitoring: monthly management accounts until the next annual review.")
    if inp.edits is not None:
        conditions += list(inp.edits.add_conditions)

    reasons = routing.l2_reasons(
        amount=inp.amount, final_rating=final_rating, exceptions=exceptions, notch=notch, degraded=inp.degraded,
        risk_flags=inp.risk_flags, flag_codes=inp.flag_codes, verification_failed=inp.verification_failed,
        gc_disagreement=inp.gc_disagreement, l1_override=inp.l1_override, policy=p,
    )
    pricing = None
    if spread is not None and _v(metrics, "base_rate") is not None and inp.base_series and inp.base_date:
        pricing = Pricing(base_series=inp.base_series, base_date=inp.base_date, base_rate=_v(metrics, "base_rate"),
                          spread=spread, all_in_rate=_v(metrics, "all_in_rate"))
    d = Decision(
        base_rating=inp.base_rating, notch=notch, final_rating=final_rating, checks=checks, exceptions=exceptions,
        hard_declines=hard, refer_reasons=refer, policy_recommendation=policy_rec, recommendation=rec,
        covenants=covs, pricing=pricing, approval_levels=routing.approval_levels(reasons), l2_reasons=reasons,
        conditions=conditions,
    )
    return d, metrics
