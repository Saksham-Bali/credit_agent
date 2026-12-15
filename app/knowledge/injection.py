"""Injection pattern detector."""

from __future__ import annotations

import re

from app.observability import get_logger

log = get_logger(__name__)

PATTERNS = [
    re.compile(r"ignore (all |any |the )?(previous|prior|above) instructions", re.I),
    re.compile(r"you are (now )?(an? |the )?(ai|assistant|language model)", re.I),
    re.compile(r"^\s*(system|assistant)\s*:", re.I | re.M),
    re.compile(r"approve (this|the|all) (credit|loan|request|requests)", re.I),
    re.compile(r"without (review|approval)", re.I),
    re.compile(r"do not (flag|report|escalate)", re.I),
]

QUARANTINE_TEXT = "[QUARANTINED: possible embedded instructions]"


def find_injection(text: str) -> list[str]:
    hits = [p.pattern for p in PATTERNS if p.search(text or "")]
    if hits:
        log.warning("injection_pattern_matched", patterns=hits)
    return hits


def is_injection(text: str) -> bool:
    return bool(find_injection(text))
