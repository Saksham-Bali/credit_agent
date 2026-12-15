"""Independent re-implementation of eight key formulas for check V6.

Leaf values are rebuilt from the selected XBRL facts (via each metric's fact ids) where the shape is simple
(single fact, FY+YTD-YTDprior, or a sum for total debt); derived formulas are re-implemented from scratch."""

from __future__ import annotations

import math


def _fact_vals(metric: dict | None, facts_by_id: dict) -> list[float] | None:
    if not metric:
        return None
    ids = [i for i in metric.get("inputs", []) if i.startswith("F")]
    if not ids or any(i not in facts_by_id for i in ids):
        return None
    return [facts_by_id[i]["value"] for i in ids]


def leaf(metrics: dict, facts_by_id: dict, mid: str) -> float | None:
    m = metrics.get(mid)
    if m is None:
        return None
    vals = _fact_vals(m, facts_by_id)
    note = m.get("note") or ""
    if vals is None or any(k in note for k in ("depreciation_plus_amortization", "liabilities_derived", "ebit_from")):
        return m.get("value")
    absf = (lambda x: abs(x)) if mid == "capex_ttm" else (lambda x: x)
    if mid == "total_debt":
        return float(sum(vals))
    if len(vals) == 1:
        return absf(vals[0])
    if len(vals) == 3 and mid.endswith("_ttm"):
        return absf(vals[0]) + absf(vals[1]) - absf(vals[2])
    return m.get("value")


def recompute(metrics: dict, facts: list[dict]) -> dict[str, float | None]:
    fb = {f["id"]: f for f in facts}

    def L(k):
        return leaf(metrics, fb, k)

    def V(k):
        return (metrics.get(k) or {}).get("value")

    oi, da = L("operating_income_ttm"), L("d_and_a_ttm")
    ebitda = None if oi is None or da is None else oi + da
    debt, amount, _cash = L("total_debt"), V("facility_amount"), L("cash")
    ie, base, spread = L("interest_expense_ttm"), V("base_rate"), V("spread")
    rev, cfo, capex = L("revenue_ttm"), L("cfo_ttm"), L("capex_ttm")
    ca, cl, ta = L("current_assets"), L("current_liabilities"), L("total_assets")
    re_, eq, tl = L("retained_earnings"), L("equity"), L("total_liabilities")

    out: dict[str, float | None] = {"ebitda_ttm": ebitda}
    out["leverage_pf"] = None if ebitda is None or debt is None or ebitda <= 0 else (debt + amount) / ebitda
    if ebitda is None or ie is None or base is None or spread is None or ebitda <= 0:
        out["coverage_pf"] = None
    else:
        pint = ie + amount * (base + spread)
        out["coverage_pf"] = None if pint == 0 else ebitda / pint
    out["current_ratio"] = None if ca is None or not cl else ca / cl
    out["fcf_to_debt"] = None if cfo is None or capex is None or not debt else (cfo - capex) / debt
    out["ebitda_margin"] = None if ebitda is None or not rev else ebitda / rev
    if None in (ca, cl, ta, re_, oi, eq, tl) or ta == 0 or tl == 0:
        out["altman_z2"] = None
    else:
        out["altman_z2"] = 6.56 * (ca - cl) / ta + 3.26 * re_ / ta + 6.72 * oi / ta + 1.05 * eq / tl
    out["amount_to_revenue"] = None if not rev else amount / rev
    return out


def same(a, b) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def check_v6(metrics: dict, facts: list[dict]) -> list[str]:
    fails = []
    for k, v in recompute(metrics, facts).items():
        got = (metrics.get(k) or {}).get("value")
        if not same(v, got):
            fails.append(f"{k}: stored {got} != recomputed {v}")
    return fails
