"""Going-concern keyword scan over FULL, uncleaned section text."""

from __future__ import annotations

import re

_GC = re.compile(r"going\s+concern", re.I)
_SD = re.compile(r"substantial\s+doubt", re.I)


def scan(sections: dict[str, str], items=("1A", "7", "8"), window: int = 300) -> list[dict]:
    """Returns hits {item, excerpt, start}; a hit is 'substantial doubt' within `window` chars of 'going concern'."""
    hits = []
    for item in items:
        text = sections.get(item) or ""
        if not text:
            continue
        sd_pos = [m.start() for m in _SD.finditer(text)]
        if not sd_pos:
            continue
        seen = set()
        for m in _GC.finditer(text):
            near = [p for p in sd_pos if abs(p - m.start()) <= window]
            if not near:
                continue
            start = max(0, min(m.start(), near[0]) - 250)
            bucket = start // 600
            if bucket in seen:
                continue
            seen.add(bucket)
            excerpt = re.sub(r"\s+", " ", text[start:start + 850]).strip()
            hits.append({"item": item, "excerpt": excerpt, "start": start})
    return hits
