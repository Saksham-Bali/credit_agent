"""Prepare hand-check templates for gold financials.

python -m scripts.gold_sheet D01 H01 D03 H03
Writes eval/gold/{case}.json (values left null for you to fill) and eval/gold/CHECKLIST.md with filing links and the
exact periods to read. Our computed values are deliberately NOT shown, so the check stays independent."""

from __future__ import annotations

import json
import sys
from datetime import date

import yaml

from app.config import get_settings, project_root
from app.data.provider import SnapshotProvider
from app.data.submissions import filing_index_url
from app.finance.normalize import normalize
from eval.gold_check import FIELDS

HOW = {
    "revenue": "Income statement: total revenue / net sales",
    "operating_income": "Income statement: operating income (if not shown: pre-tax income + interest expense)",
    "d_and_a": "Cash flow statement: depreciation and amortization",
    "interest_expense": "Income statement or notes: interest expense",
    "total_debt": "Balance sheet: short-term borrowings + current portion of long-term debt + long-term debt "
                  "(+ finance lease liabilities; EXCLUDE operating lease liabilities)",
    "cash": "Balance sheet: cash and cash equivalents",
    "current_assets": "Balance sheet: total current assets",
    "current_liabilities": "Balance sheet: total current liabilities",
    "total_assets": "Balance sheet: total assets",
    "cfo": "Cash flow statement: net cash provided by operating activities",
}


def main() -> None:
    s = get_settings()
    cases = {c["case_id"]: c for c in yaml.safe_load((project_root() / "eval/cases/backtest.yaml").read_text())["cases"]}
    out_dir = project_root() / "eval" / "gold"
    out_dir.mkdir(parents=True, exist_ok=True)
    md = ["# Gold financials checklist", "",
          "Fill each `value` in `eval/gold/<case>.json` in **US dollars** (not millions) from the filing, and the `source` "
          "with the page/statement. TTM = latest fiscal year + current year-to-date - prior year-to-date. "
          "Then run `python -m eval.gold_check`.", ""]
    for cid in sys.argv[1:]:
        c = cases[cid]
        as_of = date.fromisoformat(str(c["as_of"]))
        p = SnapshotProvider(s.snapshot_dir / cid, s.snapshot_dir / "_shared")
        n = normalize(p.facts(int(c["cik"]), as_of), as_of)
        a = n.anchors
        tenk = p.filings(int(c["cik"]), as_of, {"10-K", "10-K/A"})
        tenq = p.filings(int(c["cik"]), as_of, {"10-Q", "10-Q/A"})
        k = tenk[0] if tenk else None
        q = tenq[0] if tenq and k and tenq[0].filing_date > k.filing_date else None
        md += [f"## {cid}: {c['name']} (as of {as_of})", "",
               f"- 10-K: {filing_index_url(int(c['cik']), k.accession) if k else 'n/a'} (fiscal year {a.fy[0]} to {a.fy[1]})"
               if a.fy else "- 10-K: n/a",
               f"- 10-Q: {filing_index_url(int(c['cik']), q.accession)} (year-to-date {a.ytd[0]} to {a.ytd[1]}, prior "
               f"year-to-date {a.ytd_prior[0]} to {a.ytd_prior[1]})" if q and a.ytd and a.ytd_prior else
               "- TTM = latest fiscal year only (no usable 10-Q year-to-date)",
               f"- Balance sheet date: {a.bs_date}", "", "| Field | Where to look |", "|---|---|"]
        md += [f"| {f} | {HOW[f]} |" for f in FIELDS]
        md.append("")
        path = out_dir / f"{cid}.json"
        if not path.exists():
            path.write_text(json.dumps({"case_id": cid, "cik": int(c["cik"]), "as_of": as_of.isoformat(),
                                        "values": {f: {"value": None, "source": ""} for f in FIELDS}}, indent=1),
                            encoding="utf-8")
    (out_dir / "CHECKLIST.md").write_text("\n".join(md), encoding="utf-8")
    print("wrote", out_dir / "CHECKLIST.md")


if __name__ == "__main__":
    main()
