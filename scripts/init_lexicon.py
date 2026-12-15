"""Draft eval/lexicons/{case_id}.yaml for blind-mode scrubbing.

python -m scripts.init_lexicon CASE_ID          (reads eval/cases/backtest.yaml for cik and as_of)
Names, former names and tickers come from submissions; CEO/CFO names from the 10-K signature block.
Then add 3-5 brands and the main subsidiaries by hand."""

from __future__ import annotations

import argparse
import re
from datetime import date

import yaml

from app.config import project_root
from app.data.tickers import normalize_name
from scripts._common import provider

_ROLE = re.compile(r"([A-Z][a-zA-Z\.\-']+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][a-zA-Z\.\-']+){1,2})\s*[\n,|]*\s*"
                   r"(?:President and )?(Chief Executive Officer|Chief Financial Officer)")


def officers(text: str) -> list[str]:
    names = []
    for m in _ROLE.finditer(text or ""):
        n = m.group(1).strip()
        if n not in names and len(n.split()) >= 2 and not n.lower().startswith(("our", "the", "and")):
            names.append(n)
    return names[:4]


def load_case(case_id: str) -> dict:
    cases = yaml.safe_load((project_root() / "eval" / "cases" / "backtest.yaml").read_text())["cases"]
    for c in cases:
        if c["case_id"] == case_id:
            return c
    raise SystemExit(f"case {case_id} not in backtest.yaml")


def draft(p, cik: int, as_of: date) -> dict:
    sub = p.submissions(cik)
    ent = sub["entity"]
    names = [ent["name"]] + ent["former_names"]
    short = {normalize_name(n).title() for n in names}
    lex = {"names": sorted(set(names) | short, key=len, reverse=True), "tickers": ent["tickers"],
           "subsidiaries": [], "brands": [], "people": [], "places": []}
    tenk = p.filings(cik, as_of, {"10-K", "10-K/A"})
    if tenk:
        try:
            from app.data.filing_text import html_to_text
            from app.data.submissions import document_url

            html = p.sec.get_text(document_url(cik, tenk[0].accession, tenk[0].primary_document))
            text = html_to_text(html)
            sig = text[text.lower().rfind("signatures"):] if "signatures" in text.lower() else text[-20000:]
            lex["people"] = officers(sig)
        except Exception as e:
            print("could not read signatures:", e)
    return lex


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case_id")
    a = ap.parse_args()
    c = load_case(a.case_id)
    lex = draft(provider(), int(c["cik"]), date.fromisoformat(str(c["as_of"])))
    out = project_root() / "eval" / "lexicons" / f"{a.case_id}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise SystemExit(f"{out} exists; edit it by hand or delete it first")
    out.write_text("# Drafted by init_lexicon.py; add 3-5 brands and the main subsidiaries by hand.\n" +
                   yaml.safe_dump(lex, sort_keys=False), encoding="utf-8")
    print("wrote", out)
    print(yaml.safe_dump(lex, sort_keys=False))


if __name__ == "__main__":
    main()
