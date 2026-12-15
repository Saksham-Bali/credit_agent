"""Metric computation. Every number in the memo comes from here."""

from __future__ import annotations

from datetime import date

from app.finance.normalize import NV, Normalized
from app.schemas import MetricValue

MISSING = "missing_input"
NM = "nm_negative_ebitda"


def altman_z2(ca, cl, ta, re, oi, eq, tl) -> float | None:
    if None in (ca, cl, ta, re, oi, eq, tl) or ta == 0 or tl == 0:
        return None
    x1 = (ca - cl) / ta
    x2 = re / ta
    x3 = oi / ta
    x4 = eq / tl
    return 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4


def altman_zone(z: float | None) -> str:
    if z is None:
        return "unknown"
    if z >= 2.60:
        return "safe"
    if z >= 1.10:
        return "grey"
    return "distress"


class MetricBook:
    def __init__(self):
        self.m: dict[str, MetricValue] = {}

    def add(self, id_, value, unit, formula, inputs=None, note=None) -> MetricValue:
        mv = MetricValue(id=id_, value=None if value is None else float(value), unit=unit, formula=formula,
                         inputs=list(inputs or []), note=note)
        self.m[id_] = mv
        return mv

    def v(self, id_) -> float | None:
        x = self.m.get(id_)
        return None if x is None else x.value

    def from_nv(self, id_, nv: NV | None, unit="usd", formula=None) -> None:
        if nv is None:
            self.add(id_, None, unit, formula or id_, [], MISSING)
        else:
            self.add(id_, nv.value, unit, formula or "+".join(nv.tags) or id_, nv.fact_ids, nv.note)

    def ratio(self, id_, num_id, den_id, unit="x", formula=None, zero_note=None, nm_if_den_nonpos=False):
        n, d = self.v(num_id), self.v(den_id)
        f = formula or f"{num_id} / {den_id}"
        if n is None or d is None:
            return self.add(id_, None, unit, f, [num_id, den_id], MISSING)
        if nm_if_den_nonpos and d <= 0:
            return self.add(id_, None, unit, f, [num_id, den_id], NM)
        if d == 0:
            return self.add(id_, None, unit, f, [num_id, den_id], zero_note or "zero_denominator")
        return self.add(id_, n / d, unit, f, [num_id, den_id])


def _add(a, b):
    return None if a is None or b is None else a + b


def _sub(a, b):
    return None if a is None or b is None else a - b


def compute_base_metrics(
    norm: Normalized, facility_amount: float, tenor_years: int, base_rate: float | None, spread_ref: float,
    as_of: date,
) -> dict[str, MetricValue]:
    b = MetricBook()
    for f in ["revenue", "operating_income", "d_and_a", "interest_expense", "net_income", "cfo", "capex"]:
        b.from_nv(f"{f}_ttm", norm.ttm.get(f), formula=f"TTM({f})")
    b.from_nv("revenue_fy", norm.fy.get("revenue"), formula="revenue, latest fiscal year")
    b.from_nv("revenue_fy_prior", norm.fy_prior.get("revenue"), formula="revenue, prior fiscal year")
    rf, rp = b.v("revenue_fy"), b.v("revenue_fy_prior")
    if rf is None or rp is None or rp == 0:
        b.add("revenue_growth", None, "pct", "revenue_fy / revenue_fy_prior - 1", ["revenue_fy", "revenue_fy_prior"],
              MISSING)
    else:
        b.add("revenue_growth", rf / rp - 1, "pct", "revenue_fy / revenue_fy_prior - 1",
              ["revenue_fy", "revenue_fy_prior"])
    b.add("ebitda_ttm", _add(b.v("operating_income_ttm"), b.v("d_and_a_ttm")), "usd",
          "operating_income_ttm + d_and_a_ttm", ["operating_income_ttm", "d_and_a_ttm"],
          None if _add(b.v("operating_income_ttm"), b.v("d_and_a_ttm")) is not None else MISSING)
    b.ratio("ebitda_margin", "ebitda_ttm", "revenue_ttm", unit="pct")
    fcf = _sub(b.v("cfo_ttm"), b.v("capex_ttm"))
    b.add("fcf_ttm", fcf, "usd", "cfo_ttm - capex_ttm", ["cfo_ttm", "capex_ttm"], None if fcf is not None else MISSING)

    for f in ["cash", "current_assets", "current_liabilities", "total_assets", "total_liabilities", "equity",
              "retained_earnings", "total_debt"]:
        b.from_nv(f, norm.bs.get(f), formula=f"{f} at balance-sheet date")
    if "total_debt" in norm.bs and norm.bs["total_debt"].method:
        b.m["total_debt"].formula = f"total debt, method {norm.bs['total_debt'].method}"
    nd = _sub(b.v("total_debt"), b.v("cash"))
    b.add("net_debt", nd, "usd", "total_debt - cash", ["total_debt", "cash"], None if nd is not None else MISSING)
    b.ratio("leverage", "total_debt", "ebitda_ttm", nm_if_den_nonpos=True)
    b.ratio("net_leverage", "net_debt", "ebitda_ttm", nm_if_den_nonpos=True)
    b.ratio("interest_coverage", "ebitda_ttm", "interest_expense_ttm", zero_note="no_interest")
    b.ratio("current_ratio", "current_assets", "current_liabilities")
    b.ratio("fcf_to_debt", "fcf_ttm", "total_debt", unit="pct", zero_note="no_debt")

    z = altman_z2(b.v("current_assets"), b.v("current_liabilities"), b.v("total_assets"),
                  b.v("retained_earnings"), b.v("operating_income_ttm"), b.v("equity"), b.v("total_liabilities"))
    b.add("altman_z2", z, "score", "6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4",
          ["current_assets", "current_liabilities", "total_assets", "retained_earnings", "operating_income_ttm",
           "equity", "total_liabilities"], None if z is not None else MISSING)

    for i, f in enumerate(["maturities_y1", "maturities_y2", "maturities_y3", "maturities_y4", "maturities_y5",
                           "maturities_after_y5"]):
        nv = norm.bs.get(f)
        if nv is not None:
            b.from_nv(f, nv, formula=f"debt maturities bucket {i + 1}")
    m12 = norm.bs.get("maturities_y1")
    b.add("maturities_next_12m", m12.value if m12 else None, "usd", "maturities_y1",
          m12.fact_ids if m12 else [], None if m12 else MISSING)
    gap = _sub(b.v("maturities_next_12m"), b.v("cash"))
    b.add("maturity_gap", gap, "usd", "maturities_next_12m - cash", ["maturities_next_12m", "cash"],
          None if gap is not None else MISSING)
    bsd = norm.anchors.bs_date
    b.add("financials_age_days", (as_of - bsd).days if bsd else None, "days", "as_of - balance-sheet date", [],
          None if bsd else MISSING)

    b.add("facility_amount", facility_amount, "usd", "from request")
    b.add("tenor_years", tenor_years, "years", "from request")
    b.add("base_rate", base_rate, "pct", "FRED base rate (R1)", ["R1"], None if base_rate is not None else MISSING)
    b.add("spread_ref", spread_ref, "pct", "policy reference spread")
    b.add("pro_forma_debt", _add(b.v("total_debt"), facility_amount), "usd", "total_debt + facility_amount",
          ["total_debt", "facility_amount"])
    ie = b.v("interest_expense_ttm")
    pir = None if ie is None or base_rate is None else ie + facility_amount * (base_rate + spread_ref)
    b.add("pro_forma_interest_ref", pir, "usd", "interest_expense_ttm + facility_amount * (base_rate + spread_ref)",
          ["interest_expense_ttm", "facility_amount", "base_rate", "spread_ref"], None if pir is not None else MISSING)
    e = b.v("ebitda_ttm")
    if e is not None and e <= 0:
        b.add("coverage_ref", None, "x", "ebitda_ttm / pro_forma_interest_ref", ["ebitda_ttm", "pro_forma_interest_ref"],
              NM)
    else:
        b.ratio("coverage_ref", "ebitda_ttm", "pro_forma_interest_ref", zero_note="no_interest")
    b.ratio("leverage_pf", "pro_forma_debt", "ebitda_ttm", nm_if_den_nonpos=True)
    b.ratio("amount_to_revenue", "facility_amount", "revenue_ttm", unit="pct")
    return b.m


def finalize_pricing_metrics(metrics: dict[str, MetricValue], spread: float | None) -> dict[str, MetricValue]:
    """Adds spread, all-in rate, pro forma interest and coverage_pf once the final rating is known."""
    b = MetricBook()
    b.m = dict(metrics)
    base = b.v("base_rate")
    if spread is None:
        b.add("spread", None, "pct", "spread by final rating", ["final_rating"], "not_priced")
        b.add("all_in_rate", None, "pct", "base_rate + spread", ["base_rate", "spread"], "not_priced")
        pi = None
        b.add("pro_forma_interest", None, "usd", "interest_expense_ttm + facility_amount * all_in_rate",
              ["interest_expense_ttm", "facility_amount", "all_in_rate"], "not_priced")
        b.add("coverage_pf", None, "x", "ebitda_ttm / pro_forma_interest", ["ebitda_ttm", "pro_forma_interest"],
              "not_priced")
        return b.m
    b.add("spread", spread, "pct", "spread by final rating", ["final_rating"])
    air = None if base is None else base + spread
    b.add("all_in_rate", air, "pct", "base_rate + spread", ["base_rate", "spread"], None if air is not None else MISSING)
    ie = b.v("interest_expense_ttm")
    pi = None if ie is None or air is None else ie + b.v("facility_amount") * air  # type: ignore[operator]
    b.add("pro_forma_interest", pi, "usd", "interest_expense_ttm + facility_amount * all_in_rate",
          ["interest_expense_ttm", "facility_amount", "all_in_rate"], None if pi is not None else MISSING)
    e = b.v("ebitda_ttm")
    if e is not None and e <= 0:
        b.add("coverage_pf", None, "x", "ebitda_ttm / pro_forma_interest", ["ebitda_ttm", "pro_forma_interest"], NM)
    else:
        b.ratio("coverage_pf", "ebitda_ttm", "pro_forma_interest", zero_note="no_interest")
    return b.m
