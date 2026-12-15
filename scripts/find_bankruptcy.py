"""Find the 8-K Item 1.03 (Bankruptcy or Receivership) for a company and propose the backtest as-of date.

python -m scripts.find_bankruptcy --ticker BBBY      (or --cik 886158)
Checks: as_of = event_date - 365 days; a 10-K filed within 450 days before as_of; us-gaap facts; eligible SIC."""

from __future__ import annotations

import argparse
from datetime import timedelta

from app.data.submissions import filing_index_url
from app.policy.engine import borrower_ineligible_reason
from scripts._common import provider, resolve_cik


def find(p, cik: int) -> dict | None:
    sub = p.submissions(cik)
    hits = [f for f in sub["filings"] if f.form.startswith("8-K") and "1.03" in (f.items or "")]
    if not hits:
        return None
    first = min(hits, key=lambda f: f.filing_date)
    as_of = first.filing_date - timedelta(days=365)
    tenk = [f for f in sub["filings"] if f.form in ("10-K", "10-K/A") and as_of - timedelta(days=450) <= f.filing_date
            <= as_of]
    ent = sub["entity"]
    has_gaap = p.has_usgaap(cik)
    reason = borrower_ineligible_reason(ent["sic"], bool(tenk), has_gaap)
    return {"cik": cik, "name": ent["name"], "tickers": ent["tickers"], "sic": ent["sic"],
            "event_date": first.filing_date.isoformat(), "accession": first.accession,
            "url": filing_index_url(cik, first.accession), "as_of": as_of.isoformat(),
            "tenk_before_as_of": tenk[0].filing_date.isoformat() if tenk else None, "usgaap": has_gaap,
            "eligible": reason is None, "reject_reason": reason}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker")
    ap.add_argument("--cik", type=int)
    a = ap.parse_args()
    p = provider()
    cik, name = resolve_cik(p, a.ticker, a.cik)
    res = find(p, cik)
    if res is None:
        print(f"{name}: no 8-K with Item 1.03 found - reject candidate")
        return
    for k, v in res.items():
        print(f"{k:18s} {v}")
    print("ACCEPT" if res["eligible"] else f"REJECT ({res['reject_reason']})")


if __name__ == "__main__":
    main()
