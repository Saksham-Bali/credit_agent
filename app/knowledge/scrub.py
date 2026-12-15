"""Blind-mode scrubber."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

CATEGORIES = [("names", "[COMPANY]"), ("subsidiaries", "[SUBSIDIARY]"), ("brands", "[BRAND]"),
              ("people", "[PERSON]"), ("places", "[CITY]")]


class Scrubber:
    def __init__(self, lexicon: dict):
        self.lexicon = lexicon or {}
        terms: list[tuple[str, str]] = []
        for key, token in CATEGORIES:
            for t in self.lexicon.get(key, []) or []:
                if t and len(t.strip()) >= 2:
                    terms.append((t.strip(), token))
        terms.sort(key=lambda x: -len(x[0]))  # longest first
        self._name_res = [(re.compile(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", re.I), tok)
                          for t, tok in terms]
        tickers = [t for t in (self.lexicon.get("tickers") or []) if t and len(t) >= 2]
        self._ticker_res = [re.compile(r"(?<![A-Za-z0-9])" + re.escape(t.upper()) + r"(?![A-Za-z0-9])")
                            for t in tickers]

    def scrub(self, text: str) -> str:
        out = text or ""
        for rx, tok in self._name_res:
            out = rx.sub(tok, out)
        for rx in self._ticker_res:
            out = rx.sub("[TICKER]", out)
        return out

    def all_names(self) -> list[str]:
        return [t for key, _ in CATEGORIES for t in (self.lexicon.get(key) or [])] + \
            list(self.lexicon.get("tickers") or [])


def load_lexicon(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else {}
