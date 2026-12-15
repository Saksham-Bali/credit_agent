"""Ticker/name resolution against SEC's company_tickers.json."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "companies", "ltd", "limited",
    "plc", "llc", "lp", "the", "holdings", "holding", "group", "sa", "nv", "ag", "de", "new",
}


def normalize_name(name: str) -> str:
    s = name.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    words = [w for w in s.split() if w not in _SUFFIXES]
    return " ".join(words) or s.strip()


@dataclass
class Candidate:
    cik: int
    name: str
    ticker: str | None
    score: float = 0.0


@dataclass
class ResolveResult:
    status: str  # resolved | ambiguous | not_found
    cik: int | None = None
    name: str | None = None
    ticker: str | None = None
    candidates: list[Candidate] = field(default_factory=list)


class TickerIndex:
    def __init__(self, raw: dict):
        by_cik: dict[int, Candidate] = {}
        self.by_ticker: dict[str, Candidate] = {}
        rows = raw.values() if isinstance(raw, dict) else raw
        for row in rows:
            cik = int(row["cik_str"])
            c = by_cik.get(cik)
            if c is None:  # first listed ticker is the primary share class
                c = Candidate(cik=cik, name=row["title"], ticker=row["ticker"])
                by_cik[cik] = c
            self.by_ticker[str(row["ticker"]).upper()] = c
        self.companies = list(by_cik.values())
        self._norm = [normalize_name(c.name) for c in self.companies]

    def resolve(self, query: str | None, ticker: str | None = None) -> ResolveResult:
        if ticker and ticker.upper() in self.by_ticker:
            c = self.by_ticker[ticker.upper()]
            return ResolveResult("resolved", c.cik, c.name, c.ticker, [c])
        if not query:
            return ResolveResult("not_found")
        q = query.strip()
        if " " not in q and q.isupper() and q in self.by_ticker:
            c = self.by_ticker[q.upper()]
            return ResolveResult("resolved", c.cik, c.name, c.ticker, [c])
        nq = normalize_name(q)
        hits = process.extract(nq, self._norm, scorer=fuzz.WRatio, limit=8)
        cands = []
        seen = set()
        for _, score, idx in hits:
            c = self.companies[idx]
            if c.cik in seen:
                continue
            seen.add(c.cik)
            cands.append(Candidate(c.cik, c.name, c.ticker, float(score)))
        cands = cands[:5]
        if not cands:
            return ResolveResult("not_found")
        top = cands[0]
        second = cands[1].score if len(cands) > 1 else 0.0
        # exact normalised-name match wins outright
        exact = [c for c in cands if normalize_name(c.name) == nq]
        if len(exact) == 1:
            e = exact[0]
            return ResolveResult("resolved", e.cik, e.name, e.ticker, cands)
        if top.score >= 90 and top.score - second >= 5:
            return ResolveResult("resolved", top.cik, top.name, top.ticker, cands)
        if top.score < 60:
            return ResolveResult("not_found", candidates=cands)
        return ResolveResult("ambiguous", candidates=cands)
