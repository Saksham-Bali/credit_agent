"""Placeholder parsing, value formatting, and the literal-number scanner."""

from __future__ import annotations

import re

from app.schemas import MetricValue

PLACEHOLDER = re.compile(r"\{\{\s*([mt])\s*:\s*([A-Za-z0-9_]+)\s*\}\}")
CITATION = re.compile(r"\[([FPQRT]\d+)\]")
CITATION_GROUP = re.compile(r"\[((?:[FPQRT]\d+)(?:\s*,\s*[FPQRT]\d+)*)\]")

_ALLOWED = [
    r"\b(?:19[9]\d|20[0-2]\d|203[0-5])\b",            # years 1990-2035
    r"\b(?:Q[1-4]|H[12]|L[12])\b",
    r"\bItem\s+\d+(?:\.\d+)?[A-Za-z]?\b",
    r"\b10-K/A\b", r"\b10-K\b", r"\b10-Q\b", r"\b8-K\b", r"\b20-F\b",
    r"\bChapter\s+(?:7|11)\b",
    r"\bASC\s+\d{3}(?:-\d+)*\b",
    r"\bCOVID-19\b",
]
_ALLOWED_RE = re.compile("|".join(_ALLOWED), re.I)
_DIGITS = re.compile(r"\d[\d,\.]*")


def strip_refs(text: str) -> str:
    text = PLACEHOLDER.sub(" ", text or "")
    return CITATION_GROUP.sub(" ", text)


def literal_numbers(text: str) -> list[str]:
    """Disallowed digit sequences in LLM text (check V2)."""
    rest = _ALLOWED_RE.sub(" ", strip_refs(text))
    return _DIGITS.findall(rest)


def placeholders(text: str) -> list[tuple[str, str]]:
    return PLACEHOLDER.findall(text or "")


def citations(text: str) -> list[str]:
    out = []
    for g in CITATION_GROUP.findall(text or ""):
        out += [x.strip() for x in g.split(",")]
    return out


def fmt_value(m: MetricValue | None) -> str:
    if m is None:
        return "NM"
    v = m.value
    if v is None:
        return f"NM ({m.note})" if m.note else "NM"
    u = m.unit
    if u == "usd":
        return f"${v / 1e6:,.1f}M"
    if u == "x":
        return f"{v:.2f}x"
    if u == "pct":
        return f"{v * 100:.1f}%"
    if u == "score":
        return f"{v:.2f}"
    if u == "rating":
        return f"{int(round(v))}"
    if u == "days":
        return f"{int(round(v))} days"
    if u == "years":
        n = int(round(v))
        return f"{n} year" + ("" if n == 1 else "s")
    return str(v)


def render_placeholders(text: str, metrics: dict[str, MetricValue], trend: dict[str, str] | None = None) -> str:
    def rep(m):
        kind, ident = m.group(1), m.group(2)
        if kind == "m":
            return fmt_value(metrics.get(ident)) if ident in metrics else f"[unknown metric {ident}]"
        return (trend or {}).get(ident, f"[unknown trend {ident}]")

    return PLACEHOLDER.sub(rep, text or "")
