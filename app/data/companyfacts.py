"""Parsing of SEC companyfacts JSON into Fact objects (us-gaap, USD only)."""

from __future__ import annotations

from datetime import date

from app.schemas import Fact


def companyfacts_url(cik: int) -> str:
    return f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"


def parse_companyfacts(raw: dict, tags: set[str] | None = None, as_of: date | None = None) -> list[Fact]:
    """Return us-gaap USD facts, optionally restricted to `tags` and to filed <= as_of.

    Ids (F1, F2, ...) are assigned in a deterministic order (tag, end, start, filed, accn).
    """
    usgaap = (raw.get("facts") or {}).get("us-gaap") or {}
    rows = []
    for tag, body in usgaap.items():
        if tags is not None and tag not in tags:
            continue
        for e in (body.get("units") or {}).get("USD", []) or []:
            try:
                filed = date.fromisoformat(e["filed"])
                end = date.fromisoformat(e["end"])
                start = date.fromisoformat(e["start"]) if e.get("start") else None
                val = float(e["val"])
            except (KeyError, ValueError, TypeError):
                continue
            if as_of is not None and filed > as_of:
                continue
            rows.append((tag, end, start or date.min, filed, e.get("accn", ""), start, val, e))
    rows.sort(key=lambda r: (r[0], r[1], r[2], r[3], r[4]))
    facts = []
    for i, (tag, end, _s, filed, accn, start, val, e) in enumerate(rows, start=1):
        facts.append(
            Fact(
                id=f"F{i}", tag=tag, value=val, unit="USD", start=start, end=end,
                fy=e.get("fy"), fp=e.get("fp"), form=e.get("form", ""), accn=accn, filed=filed,
            )
        )
    return facts


def has_usgaap(raw: dict) -> bool:
    return bool((raw.get("facts") or {}).get("us-gaap"))


def facts_to_raw(facts: list[Fact]) -> dict:
    """Serialise facts back to a companyfacts-shaped dict (used for snapshots)."""
    out: dict = {"facts": {"us-gaap": {}}}
    g = out["facts"]["us-gaap"]
    for f in facts:
        entry = {"end": f.end.isoformat(), "val": f.value, "accn": f.accn, "fy": f.fy, "fp": f.fp,
                 "form": f.form, "filed": f.filed.isoformat()}
        if f.start:
            entry["start"] = f.start.isoformat()
        g.setdefault(f.tag, {"units": {"USD": []}})["units"]["USD"].append(entry)
    return out
