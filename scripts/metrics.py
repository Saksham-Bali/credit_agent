"""Print the metric table for a company at a date: python -m scripts.metrics TGT 2024-06-30 [--amount 50e6]"""

from __future__ import annotations

import argparse

from app.finance.metrics import compute_base_metrics
from app.finance.normalize import normalize
from app.memo.numbers import fmt_value
from app.policy.engine import scorecard
from scripts._common import parse_date, provider, resolve_cik


def compute_for(p, cik: int, as_of, amount: float = 50e6):
    norm = normalize(p.facts(cik, as_of), as_of)
    try:
        rate = p.base_rate(as_of).value
    except Exception:
        rate = None
    m = compute_base_metrics(norm, amount, 3, rate, 0.02, as_of)
    return norm, m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker", help="ticker, or a CIK number for delisted companies")
    ap.add_argument("as_of", nargs="?")
    ap.add_argument("--amount", type=float, default=50e6)
    a = ap.parse_args()
    as_of = parse_date(a.as_of)
    p = provider()
    cik, name = resolve_cik(p, None, int(a.ticker)) if a.ticker.isdigit() else resolve_cik(p, a.ticker)
    norm, m = compute_for(p, cik, as_of, a.amount)
    an = norm.anchors
    print(f"{name} as of {as_of}: FY {an.fy}, YTD {an.ytd_kind} {an.ytd}, balance sheet {an.bs_date}, "
          f"debt method {norm.debt_method}")
    if norm.missing_core:
        print("MISSING core fields:", norm.missing_core)
    for k, v in m.items():
        print(f"  {k:28s} {fmt_value(v):>18s}  {v.note or ''}")
    sc = scorecard(m)
    print(f"scorecard points {sc.total} -> base rating {sc.base_rating}; factor points {sc.points}")


if __name__ == "__main__":
    main()
