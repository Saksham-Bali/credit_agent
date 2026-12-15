"""Find distressed backtest candidates with EDGAR full-text search (8-K Item 1.03), then verify each one.

python -m scripts.find_candidates --start 2020-01-01 --end 2026-12-15 --min-revenue 500e6
Writes eval/cases/candidates.csv. Checks per company: first 8-K Item 1.03 date, as_of = event - 365 days,
a 10-K within 450 days before as_of, us-gaap facts, eligible SIC, US business address, TTM revenue at as_of."""

from __future__ import annotations

import argparse
import csv
import re
from datetime import date

from app.config import project_root
from app.policy.engine import borrower_ineligible_reason
from scripts._common import provider
from scripts.find_bankruptcy import find
from scripts.suggest_peers import revenue_ttm

US = {"AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA",
      "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR",
      "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "PR"}


def fts_hits(p, start: str, end: str, max_pages: int = 30) -> list[dict]:
    out = []
    for page in range(max_pages):
        url = ("https://efts.sec.gov/LATEST/search-index?q=%22Item%201.03%22&forms=8-K&dateRange=custom"
               f"&startdt={start}&enddt={end}&from={page * 100}")
        data, _ = p.sec.get_json(url, ttl=24 * 3600, endpoint="fts")
        hits = (data.get("hits") or {}).get("hits") or []
        if not hits:
            break
        out += [h["_source"] for h in hits]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2020-01-01")
    ap.add_argument("--end", default=date.today().isoformat())
    ap.add_argument("--min-revenue", type=float, default=500e6)
    ap.add_argument("--out", default="eval/cases/candidates.csv")
    a = ap.parse_args()
    p = provider()
    seen: dict[int, dict] = {}
    for s in fts_hits(p, a.start, a.end):
        if "1.03" not in (s.get("items") or []):
            continue
        try:
            cik = int(s["ciks"][0])
            sic = int((s.get("sics") or ["0"])[0] or 0)
        except (ValueError, IndexError):
            continue
        state = (s.get("biz_states") or [""])[0]
        if cik in seen or state not in US or not sic or borrower_ineligible_reason(sic, True, True):
            continue
        seen[cik] = {"cik": cik, "display": re.sub(r"\s+\(CIK.*", "", s["display_names"][0]), "sic": sic}
    print(f"{len(seen)} unique eligible-looking companies; verifying...")
    rows = []
    for cik, info in seen.items():
        try:
            res = find(p, cik)
            if not res or not res["eligible"] or not res["tenk_before_as_of"]:
                continue
            as_of = date.fromisoformat(res["as_of"])
            rev = revenue_ttm(p, cik, as_of)
            if rev is None or rev < a.min_revenue:
                continue
            row = {**res, "display": info["display"], "revenue_ttm": round(rev)}
            row["tickers"] = ",".join(res["tickers"])
            rows.append(row)
            print(f"OK {info['display'][:45]:45s} event {res['event_date']} rev {rev / 1e9:.2f}B SIC {res['sic']}")
        except Exception as e:
            print(f"skip {cik}: {type(e).__name__} {str(e)[:80]}")
    rows.sort(key=lambda r: r["event_date"])
    out = project_root() / a.out
    with out.open("w", newline="", encoding="utf-8") as f:
        cols = ["display", "name", "cik", "tickers", "sic", "event_date", "as_of", "tenk_before_as_of", "revenue_ttm",
                "accession", "url"]
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} candidates to {out}")


if __name__ == "__main__":
    main()
