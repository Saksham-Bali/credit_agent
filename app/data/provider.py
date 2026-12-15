"""DataProvider interface and implementations: Live, Snapshot, Faulty."""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path
from typing import Protocol

from app.data import companyfacts as cf
from app.data import filing_text
from app.data import submissions as subs
from app.data.fred import FredClient, RateObs
from app.data.sec_client import TTL_FACTS, TTL_SUBMISSIONS, TTL_TICKERS, SecClient
from app.data.submissions import FilingRef
from app.data.tickers import TICKERS_URL, ResolveResult, TickerIndex
from app.resilience import RateUnavailable, RunFailure, SecUnavailable
from app.schemas import Fact


class DataProvider(Protocol):
    degraded: list[str]

    def resolve(self, query: str | None, ticker: str | None) -> ResolveResult: ...
    def submissions(self, cik: int) -> dict: ...
    def facts(self, cik: int, as_of: date) -> list[Fact]: ...
    def has_usgaap(self, cik: int) -> bool: ...
    def filings(self, cik: int, as_of: date, forms: set[str]) -> list[FilingRef]: ...
    def sections(self, cik: int, accession: str, form: str) -> dict[str, str]: ...
    def base_rate(self, as_of: date) -> RateObs: ...


def _filter_filings(all_filings: list[FilingRef], as_of: date, forms: set[str]) -> list[FilingRef]:
    out = [f for f in all_filings if f.filing_date <= as_of and f.form in forms]
    return sorted(out, key=lambda f: f.filing_date, reverse=True)


class LiveProvider:
    def __init__(self, sec: SecClient, fred: FredClient, identity: str = "", use_edgartools: bool = True):
        self.sec = sec
        self.fred = fred
        self.identity = identity
        self.use_edgartools = use_edgartools
        self.degraded: list[str] = []
        self._tickers: TickerIndex | None = None
        self._subs: dict[int, dict] = {}
        self._facts_raw: dict[int, dict] = {}

    def _mark(self, item: str) -> None:
        if item not in self.degraded:
            self.degraded.append(item)

    def tickers_raw(self) -> dict:
        data, stale = self.sec.get_json(TICKERS_URL, TTL_TICKERS, "tickers")
        if stale:
            self._mark("sec_cache")
        return data

    def resolve(self, query, ticker):
        if self._tickers is None:
            self._tickers = TickerIndex(self.tickers_raw())
        return self._tickers.resolve(query, ticker)

    def submissions(self, cik: int) -> dict:
        if cik in self._subs:
            return self._subs[cik]
        main, stale = self.sec.get_json(subs.submissions_url(cik), TTL_SUBMISSIONS, "submissions")
        if stale:
            self._mark("sec_cache")
        filings = subs.parse_filing_block((main.get("filings") or {}).get("recent") or {})
        for extra in (main.get("filings") or {}).get("files", []) or []:
            try:
                page, st = self.sec.get_json(subs.page_url(extra["name"]), TTL_SUBMISSIONS, "submissions_page")
                if st:
                    self._mark("sec_cache")
                filings.extend(subs.parse_filing_block(page))
            except SecUnavailable:
                self._mark("sec_submissions_partial")
        out = {"entity": subs.entity_summary(main), "filings": filings}
        self._subs[cik] = out
        return out

    def _facts_raw_for(self, cik: int) -> dict:
        if cik not in self._facts_raw:
            try:
                raw, stale = self.sec.get_json(cf.companyfacts_url(cik), TTL_FACTS, "companyfacts")
            except SecUnavailable as e:
                if "not found" in str(e):
                    raw, stale = {"facts": {}}, False
                else:
                    raise
            if stale:
                self._mark("sec_cache")
            self._facts_raw[cik] = raw
        return self._facts_raw[cik]

    def has_usgaap(self, cik: int) -> bool:
        return cf.has_usgaap(self._facts_raw_for(cik))

    def facts(self, cik: int, as_of: date) -> list[Fact]:
        from app.finance.normalize import ALL_TAGS

        return cf.parse_companyfacts(self._facts_raw_for(cik), ALL_TAGS, as_of)

    def filings(self, cik: int, as_of: date, forms: set[str]) -> list[FilingRef]:
        return _filter_filings(self.submissions(cik)["filings"], as_of, forms)

    def sections(self, cik: int, accession: str, form: str) -> dict[str, str]:
        f = next((x for x in self.submissions(cik)["filings"] if x.accession == accession), None)
        primary = f.primary_document if f else ""

        def fetch_html() -> str:
            if not primary:
                raise SecUnavailable("no primary document")
            return self.sec.get_text(subs.document_url(cik, accession, primary), "archive")

        cache = self.sec.cache_dir / f"sections_{accession}.json"
        if cache.exists():
            secs = json.loads(cache.read_text(encoding="utf-8"))
        else:
            secs = filing_text.get_sections(cik, accession, form, fetch_html, self.identity, self.use_edgartools)
            cache.write_text(json.dumps(secs), encoding="utf-8")
        if secs.get("_extraction") == "degraded":
            self._mark("text_extraction")
        return secs

    def base_rate(self, as_of: date) -> RateObs:
        obs = self.fred.base_rate(as_of)
        if obs.degraded:
            self._mark("fred_cache")
        return obs


class SnapshotProvider:
    """Reads data/snapshots/{case_id}/; never touches the network."""

    def __init__(self, case_dir: Path, shared_dir: Path | None = None):
        self.case_dir = Path(case_dir)
        self.shared_dir = Path(shared_dir) if shared_dir else self.case_dir.parent / "_shared"
        self.degraded: list[str] = []
        self._tickers: TickerIndex | None = None

    def _load(self, name: str) -> dict:
        p = self.case_dir / name
        if not p.exists():
            raise SecUnavailable(f"snapshot file missing: {p}")
        return json.loads(p.read_text(encoding="utf-8"))

    def resolve(self, query, ticker):
        if self._tickers is None:
            p = self.shared_dir / "company_tickers.json"
            raw = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
            self._tickers = TickerIndex(raw)
        return self._tickers.resolve(query, ticker)

    def _entity(self) -> dict:
        return self._load("entity.json")

    def submissions(self, cik: int) -> dict:
        e = self._entity()
        if int(e["entity"]["cik"]) != int(cik):
            raise SecUnavailable(f"snapshot has no submissions for CIK {cik}")
        return {"entity": e["entity"], "filings": [FilingRef.from_dict(d) for d in e["filings"]]}

    def has_usgaap(self, cik: int) -> bool:
        return cf.has_usgaap(self._load("facts.json"))

    def facts(self, cik: int, as_of: date) -> list[Fact]:
        from app.finance.normalize import ALL_TAGS

        return cf.parse_companyfacts(self._load("facts.json"), ALL_TAGS, as_of)

    def filings(self, cik: int, as_of: date, forms: set[str]) -> list[FilingRef]:
        return _filter_filings(self.submissions(cik)["filings"], as_of, forms)

    def sections(self, cik: int, accession: str, form: str) -> dict[str, str]:
        secs = self._load("sections.json")
        s = secs.get(accession, {})
        if s.get("_extraction") == "degraded" and "text_extraction" not in self.degraded:
            self.degraded.append("text_extraction")
        return s

    def base_rate(self, as_of: date) -> RateObs:
        return RateObs.from_dict(self._load("rates.json"))


class FaultyProvider:
    """Wraps a provider to inject sec_down / fred_down / slow (tests and edge cases E9-E10).

    With sec_down the wrapped provider plays the role of the stale cache, so calls succeed but are
    marked degraded; with fred_down the base rate comes "from cache" and is marked degraded.
    """

    def __init__(self, inner, faults: set[str], slow_seconds: float = 0.0, cache_available: bool = True):
        self.inner = inner
        self.faults = set(faults)
        self.slow_seconds = slow_seconds
        self.cache_available = cache_available

    @property
    def degraded(self) -> list[str]:
        return self.inner.degraded

    def _sec(self):
        if "slow" in self.faults and self.slow_seconds:
            time.sleep(self.slow_seconds)
        if "sec_down" in self.faults:
            if not self.cache_available:
                raise SecUnavailable("SEC down (fault injected) and no cache")
            if "sec_cache" not in self.inner.degraded:
                self.inner.degraded.append("sec_cache")

    def resolve(self, query, ticker):
        self._sec()
        return self.inner.resolve(query, ticker)

    def submissions(self, cik):
        self._sec()
        return self.inner.submissions(cik)

    def has_usgaap(self, cik):
        self._sec()
        return self.inner.has_usgaap(cik)

    def facts(self, cik, as_of):
        self._sec()
        return self.inner.facts(cik, as_of)

    def filings(self, cik, as_of, forms):
        self._sec()
        return self.inner.filings(cik, as_of, forms)

    def sections(self, cik, accession, form):
        self._sec()
        return self.inner.sections(cik, accession, form)

    def base_rate(self, as_of):
        if "fred_down" in self.faults:
            if not self.cache_available:
                raise RateUnavailable("FRED down (fault injected) and no cache")
            obs = self.inner.base_rate(as_of)
            obs.degraded = True
            if "fred_cache" not in self.inner.degraded:
                self.inner.degraded.append("fred_cache")
            return obs
        return self.inner.base_rate(as_of)


def build_live_provider(settings=None) -> LiveProvider:
    from app.config import get_settings

    s = settings or get_settings()
    if not sec_identity_ok(s.sec_user_agent):
        raise RunFailure("sec_not_configured", "SEC_USER_AGENT must be set to a real name and contact email")
    sec = SecClient(s.sec_user_agent, s.cache_dir)
    fred = FredClient(s.fred_api_key, s.cache_dir)
    return LiveProvider(sec, fred, identity=s.edgar_identity or s.sec_user_agent)


def sec_identity_ok(ua: str) -> bool:
    ua = (ua or "").strip()
    return "@" in ua and "example.com" not in ua.lower() and not ua.lower().startswith("your name")
