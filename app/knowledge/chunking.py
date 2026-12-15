"""Filing text cleaning and chunking and markdown chunking for the policy KB."""

from __future__ import annotations

import re

KEYWORDS = ["debt", "credit agreement", "covenant", "maturity", "maturities", "liquidity", "going concern",
            "subsequent event", "commitment", "contingenc", "litigation"]
PRIORITY_ITEMS = ["1A", "7", "7A", "10Q_MDA"]
SECONDARY_ITEMS = ["1", "8", "9A"]


def _digit_heavy(line: str, threshold: float = 0.30) -> bool:
    chars = [c for c in line if not c.isspace()]
    if not chars:
        return False
    return sum(c.isdigit() for c in chars) / len(chars) > threshold


def clean_text(text: str) -> str:
    text = re.sub(r"\[\[TABLE\]\].*?\[\[/TABLE\]\]", "\n", text or "", flags=re.S)
    lines = [ln.strip() for ln in text.splitlines()]
    kept = [ln for ln in lines if ln and not _digit_heavy(ln) and len(ln) > 2]
    out = "\n".join(kept)
    return re.sub(r"[ \t]+", " ", out)


def chunk(text: str, size: int = 900, overlap: int = 100) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    out, i = [], 0
    while i < len(text):
        end = min(len(text), i + size)
        if end < len(text):
            sp = text.rfind(" ", i + size - 150, end)
            if sp > i:
                end = sp
        out.append(text[i:end].strip())
        if end >= len(text):
            break
        i = max(end - overlap, i + 1)
    return out


def build_filing_chunks(sections: dict[str, str], cap: int = 400, size: int = 900, overlap: int = 100) -> list[dict]:
    """Priority items first (all chunks), then keyword-filtered paragraphs of Items 1, 8, 9A, up to `cap`."""
    out: list[dict] = []
    for item in PRIORITY_ITEMS:
        for i, c in enumerate(chunk(clean_text(sections.get(item, "")), size, overlap)):
            out.append({"item": item, "chunk_index": i, "text": c})
    for item in SECONDARY_ITEMS:
        cleaned = clean_text(sections.get(item, ""))
        paras = [p for p in re.split(r"\n+", cleaned) if any(k in p.lower() for k in KEYWORDS)]
        for i, c in enumerate(chunk("\n".join(paras), size, overlap)):
            out.append({"item": item, "chunk_index": i, "text": c})
    return out[:cap]


def chunk_markdown(doc: str, text: str, size: int = 600, overlap: int = 80) -> list[dict]:
    out = []
    section = ""
    buf: list[str] = []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            for i, c in enumerate(chunk(body, size, overlap)):
                out.append({"doc": doc, "section": section, "chunk_index": i, "text": c})

    for line in text.splitlines():
        if line.startswith("#"):
            flush()
            buf = []
            section = line.lstrip("#").strip()
        else:
            buf.append(line)
    flush()
    return out
