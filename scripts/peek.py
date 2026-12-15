"""Day-1 checkpoint: python -m scripts.peek TGT 2024-06-30
Prints facts count, latest 10-K, Item 7 length and the base rate."""

from __future__ import annotations

import argparse

from scripts._common import parse_date, provider, resolve_cik


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("as_of", nargs="?")
    a = ap.parse_args()
    as_of = parse_date(a.as_of)
    p = provider()
    cik, name = resolve_cik(p, a.ticker)
    ent = p.submissions(cik)["entity"]
    facts = p.facts(cik, as_of)
    tenk = p.filings(cik, as_of, {"10-K", "10-K/A"})
    print(f"{name} (CIK {cik}) SIC {ent['sic']} {ent['sic_description']}")
    print(f"facts usable at {as_of}: {len(facts)}")
    if tenk:
        k = tenk[0]
        print(f"latest 10-K: {k.accession} filed {k.filing_date} (period {k.report_date})")
        secs = p.sections(cik, k.accession, k.form)
        print(f"extraction: {secs.get('_extraction')}; " +
              ", ".join(f"Item {i}: {len(secs.get(i, '')):,} chars" for i in ("1", "1A", "7", "7A", "8")))
    else:
        print("no 10-K on or before as_of")
    try:
        r = p.base_rate(as_of)
        print(f"base rate: {r.series} {r.obs_date} = {r.value * 100:.2f}%{' (degraded)' if r.degraded else ''}")
    except Exception as e:
        print(f"base rate unavailable: {e}")
    if p.degraded:
        print("degraded:", p.degraded)


if __name__ == "__main__":
    main()
