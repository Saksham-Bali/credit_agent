"""Filter candidate healthy peers for a distressed case.

python -m scripts.suggest_peers --cik 886158 --as-of 2022-04-24 --candidates TGT,WMT,DG,DLTR,BJ
Rules: same 2-digit SIC; TTM revenue 0.33x-3x the distressed company's; no 8-K Item 1.03 between as_of and
min(as_of+36m, today); a 10-K within 450 days before as_of; still filing 10-Ks at min(as_of+24m, today)."""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from app.finance.metrics import compute_base_metrics
from app.finance.normalize import normalize
from scripts._common import provider, resolve_cik


def revenue_ttm(p, cik, as_of):
    m = compute_base_metrics(normalize(p.facts(cik, as_of), as_of), 10e6, 3, None, 0.02, as_of)
    return m["revenue_ttm"].value


def survival_windows(as_of: date, today: date | None = None) -> tuple[date, date]:
    today = today or date.today()
    return min(as_of + timedelta(days=36 * 30), today), min(as_of + timedelta(days=24 * 30), today)


def check_peer(p, cik: int, as_of: date, sic2: int, rev: float, today: date | None = None) -> tuple[bool, str]:
    sub = p.submissions(cik)
    ent = sub["entity"]
    if ent["sic"] // 100 != sic2:
        return False, f"SIC {ent['sic']} not in {sic2}xx"
    bk_end, alive_at = survival_windows(as_of, today)
    if any(f.form.startswith("8-K") and "1.03" in (f.items or "") and as_of < f.filing_date <= bk_end
           for f in sub["filings"]):
        return False, "has 8-K Item 1.03 in window"
    tenks = [f for f in sub["filings"] if f.form in ("10-K", "10-K/A")]
    if not any(as_of - timedelta(days=450) <= f.filing_date <= as_of for f in tenks):
        return False, "no 10-K within 450 days before as_of"
    if not any(f.filing_date >= alive_at - timedelta(days=450) for f in tenks):
        return False, f"not filing 10-Ks around {alive_at}"
    r = revenue_ttm(p, cik, as_of)
    if r is None or not (0.33 * rev <= r <= 3 * rev):
        return False, f"revenue {r} outside 0.33x-3x of {rev:,.0f}"
    return True, f"ok, revenue {r:,.0f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cik", type=int)
    ap.add_argument("--ticker")
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--candidates", required=True, help="comma-separated tickers, or a file with one per line")
    a = ap.parse_args()
    p = provider()
    cik, name = resolve_cik(p, a.ticker, a.cik)
    as_of = date.fromisoformat(a.as_of)
    sic2 = p.submissions(cik)["entity"]["sic"] // 100
    rev = revenue_ttm(p, cik, as_of)
    print(f"distressed: {name} SIC2 {sic2} revenue_ttm {rev:,.0f} as of {as_of}")
    cands = a.candidates.split(",") if "," in a.candidates or len(a.candidates) <= 6 else \
        open(a.candidates).read().split()
    for t in cands:
        try:
            c, n = resolve_cik(p, t.strip())
            ok, why = check_peer(p, c, as_of, sic2, rev)
            print(f"{'PASS' if ok else 'fail'} {t:6s} {n[:40]:40s} {why}")
        except SystemExit as e:
            print(f"fail {t}: {e}")
        except Exception as e:
            print(f"fail {t}: {type(e).__name__} {e}")


if __name__ == "__main__":
    main()
