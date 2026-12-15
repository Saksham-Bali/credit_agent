"""Filing text sections: edgartools first (pinned, wrapped), regex split of the primary document as fallback.

get_sections() returns {"1": text, "1A": ..., "7": ..., "7A": ..., "8": ..., "9A": ...} for a 10-K and
{"10Q_MDA": text} for a 10-Q, plus the key "_extraction" set to "edgartools" or "degraded".
"""

from __future__ import annotations

import os
import re

from app.observability import get_logger

log = get_logger(__name__)

TENK_ITEMS = ["1", "1A", "7", "7A", "8", "9A"]

_ITEM_RE = re.compile(r"(?im)^\s*item\s+(\d{1,2}[a-c]?)\s*[\.\:\-–—]?\s")


def html_to_text(html: str) -> str:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "lxml")
        for t in soup(["script", "style"]):
            t.decompose()
        # keep table text but mark it so the cleaner can drop it
        for tbl in soup.find_all("table"):
            tbl.insert_before("\n[[TABLE]]\n")
            tbl.insert_after("\n[[/TABLE]]\n")
        text = soup.get_text("\n")
    except Exception:  # pragma: no cover - bs4 missing
        text = re.sub(r"<[^>]+>", "\n", html)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def split_items_regex(text: str, form: str) -> dict[str, str]:
    """Split full filing text on 'Item N.' headings. Takes the longest body for each item, which skips
    the table of contents entries."""
    if form.startswith("10-Q"):
        m = re.search(r"(?is)item\s+2\.?\s*management.{0,5}s discussion and analysis", text)
        if not m:
            return {}
        rest = text[m.start():]
        end = re.search(r"(?im)^\s*item\s+3\.?\s", rest[200:])
        body = rest[: (end.start() + 200) if end else len(rest)]
        return {"10Q_MDA": body.strip()}
    marks = [(m.start(), m.group(1).upper()) for m in _ITEM_RE.finditer(text)]
    best: dict[str, str] = {}
    for i, (pos, item) in enumerate(marks):
        nxt = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        body = text[pos:nxt].strip()
        if item in TENK_ITEMS and len(body) > len(best.get(item, "")):
            best[item] = body
    return best


def _edgartools_sections(cik: int, accession: str, form: str, identity: str) -> dict[str, str]:
    import edgar  # type: ignore

    if identity:
        os.environ.setdefault("EDGAR_IDENTITY", identity)
        edgar.set_identity(identity)
    filing = edgar.find(accession)
    obj = filing.obj()
    out: dict[str, str] = {}
    if form.startswith("10-K"):
        for item in TENK_ITEMS:
            txt = None
            for key in (f"Item {item}", item):
                try:
                    txt = obj[key]
                except Exception:
                    txt = None
                if txt:
                    break
            if txt:
                out[item] = str(txt)
    else:
        for key in ("Item 2", "Part I, Item 2"):
            try:
                txt = obj[key]
            except Exception:
                txt = None
            if txt:
                out["10Q_MDA"] = str(txt)
                break
    return out


def get_sections(
    cik: int, accession: str, form: str, primary_html_fetcher, identity: str = "", use_edgartools: bool = True
) -> dict[str, str]:
    """primary_html_fetcher() -> str returns the primary document HTML (used for the fallback)."""
    if use_edgartools:
        try:
            secs = _edgartools_sections(cik, accession, form, identity)
            core = ["7"] if form.startswith("10-K") else ["10Q_MDA"]
            if all(len(secs.get(k, "")) > 500 for k in core):
                secs["_extraction"] = "edgartools"
                return secs
            log.warning("edgartools_incomplete", accession=accession, got=list(secs))
        except Exception as e:  # never debug the library on the critical path
            log.warning("edgartools_failed", accession=accession, error=type(e).__name__)
    html = primary_html_fetcher()
    text = html_to_text(html)
    secs = split_items_regex(text, form)
    secs["_extraction"] = "degraded"
    return secs
