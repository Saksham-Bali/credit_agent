"""Pricing, tenor limits and covenants. Pure functions."""

from __future__ import annotations

import math

from app.policy.loader import load_policy
from app.schemas import Covenant, MetricValue


def ceil_to(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step


def floor_to(x: float, step: float) -> float:
    return math.floor(x / step + 1e-9) * step


def _lookup(table, rating):
    for lo, hi, v in table:
        if lo <= rating <= hi:
            return v
    return None


def spread_for(rating: int, policy: dict | None = None) -> float | None:
    p = policy or load_policy()
    return _lookup(p["pricing"]["spreads"], rating)


def max_tenor_for(rating: int, policy: dict | None = None) -> int | None:
    p = policy or load_policy()
    return _lookup(p["tenor_limits"], rating)


def _v(metrics: dict[str, MetricValue], k: str):
    m = metrics.get(k)
    return None if m is None else m.value


def covenants_for(
    final_rating: int, group_limits: dict, metrics: dict[str, MetricValue], edits=None, policy: dict | None = None
) -> tuple[list[Covenant], list[str]]:
    """Returns (covenants, exceptions). Exceptions: COVENANT_NOT_SETTABLE, TIGHT_COVENANT_HEADROOM."""
    p = policy or load_policy()
    c = p["covenants"]
    hmin = p["exceptions"]["covenant_headroom_min"]
    out: list[Covenant] = []
    exc: list[str] = []
    lev = _v(metrics, "leverage_pf")
    cov = _v(metrics, "coverage_pf")
    ebitda = _v(metrics, "ebitda_ttm")
    cash = _v(metrics, "cash")

    lo, hi = c["max_total_leverage"]["ratings"]
    if lo <= final_rating <= hi:
        if ebitda is None or ebitda <= 0 or lev is None:
            exc.append("COVENANT_NOT_SETTABLE")
            out.append(Covenant(type="max_total_leverage", level=None, unit="x", pro_forma_actual=None, headroom=None,
                                text="Maximum total leverage: not settable (EBITDA not positive)"))
        else:
            cfg = c["max_total_leverage"]
            level = min(ceil_to(lev * cfg["multiplier"], cfg["step"]),
                        group_limits["max_leverage_pf"] + cfg["cap_over_group_max"])
            if edits is not None and edits.max_leverage_covenant is not None:
                level = edits.max_leverage_covenant
            head = (level - lev) / level if level else None
            if head is not None and head < hmin:
                exc.append("TIGHT_COVENANT_HEADROOM")
            out.append(Covenant(type="max_total_leverage", level=level, unit="x", pro_forma_actual=lev, headroom=head,
                                text="Maximum total debt to EBITDA, tested quarterly"))
    lo, hi = c["min_interest_coverage"]["ratings"]
    if lo <= final_rating <= hi:
        cfg = c["min_interest_coverage"]
        level = cfg["floor"] if cov is None else max(floor_to(cov * cfg["multiplier"], cfg["step"]), cfg["floor"])
        if edits is not None and edits.min_coverage_covenant is not None:
            level = edits.min_coverage_covenant
        head = None if cov is None or cov == 0 else (cov - level) / cov
        if head is not None and head < hmin and "TIGHT_COVENANT_HEADROOM" not in exc:
            exc.append("TIGHT_COVENANT_HEADROOM")
        out.append(Covenant(type="min_interest_coverage", level=level, unit="x", pro_forma_actual=cov, headroom=head,
                            text="Minimum EBITDA to interest expense, tested quarterly"))
    lo, hi = c["min_liquidity"]["ratings"]
    if lo <= final_rating <= hi and cash is not None:
        cfg = c["min_liquidity"]
        level = floor_to(cash * cfg["multiplier"], cfg["step"])
        out.append(Covenant(type="min_liquidity", level=level, unit="usd", pro_forma_actual=cash,
                            headroom=None if not cash else (cash - level) / cash,
                            text="Minimum unrestricted cash at all times"))
    if final_rating <= 8:
        out.append(Covenant(type="reporting", level=None, unit="text", text=c["reporting_text"]))
    return out, exc
