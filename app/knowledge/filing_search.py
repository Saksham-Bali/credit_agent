"""BM25 filing passage index, cached per accession."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from app.knowledge.chunking import build_filing_chunks

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "on", "for", "by", "with", "as", "is", "are", "be", "our",
         "we", "its", "at", "from", "that", "this", "which", "such", "may", "any"}


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class FilingIndex:
    def __init__(self, chunks: list[dict], meta: dict):
        self.chunks = chunks
        self.meta = meta  # accession, form, filed
        self._bm25 = BM25Okapi([tokenize(c["text"]) for c in chunks]) if chunks else None

    def search(self, query: str, item: str = "any", k: int = 4) -> list[dict]:
        if not self._bm25:
            return []
        k = max(1, min(int(k), 4))
        scores = self._bm25.get_scores(tokenize(query))
        order = sorted(range(len(self.chunks)), key=lambda i: -scores[i])
        out = []
        for i in order:
            c = self.chunks[i]
            if item != "any" and c["item"] != item:
                continue
            if scores[i] <= 0 and out:
                break
            out.append({**c, "score": float(scores[i]), **self.meta})
            if len(out) >= k:
                break
        return out


def build_or_load(sections: dict[str, str], meta: dict, cache_dir: Path | None) -> FilingIndex:
    path = None
    if cache_dir is not None:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha1(json.dumps(sections, sort_keys=True).encode()).hexdigest()[:12]
        path = Path(cache_dir) / f"chunks_{meta['accession']}_{digest}.json"  # content hash: perturbed text differs
        if path.exists():
            return FilingIndex(json.loads(path.read_text(encoding="utf-8")), meta)
    chunks = build_filing_chunks(sections)
    if path is not None:
        path.write_text(json.dumps(chunks), encoding="utf-8")
    return FilingIndex(chunks, meta)
