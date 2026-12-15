"""Shared helpers for research scripts (live SEC/FRED access with the project's client and cache)."""

from __future__ import annotations

import sys
from datetime import date

from app.config import get_settings
from app.data.provider import LiveProvider, build_live_provider


def provider() -> LiveProvider:
    try:
        return build_live_provider(get_settings())
    except RuntimeError as e:
        sys.exit(f"error: {e}. Put SEC_USER_AGENT=\"Your Name your.email@example.com\" in .env")


def resolve_cik(p: LiveProvider, ticker: str | None = None, cik: int | None = None) -> tuple[int, str]:
    if cik:
        sub = p.submissions(int(cik))
        return int(cik), sub["entity"]["name"]
    r = p.resolve(ticker, ticker)
    if r.status != "resolved":
        sys.exit(f"could not resolve {ticker}: {r.status} {[c.name for c in r.candidates]}")
    return r.cik, r.name


def parse_date(s: str | None) -> date:
    return date.fromisoformat(s) if s else date.today()
