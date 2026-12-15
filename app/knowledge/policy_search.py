"""Policy knowledge-base index: Chroma + fastembed (bge-small), with an in-memory BM25 backend used by tests
and as a fallback when the embedding model cannot be loaded."""

from __future__ import annotations

from pathlib import Path

from app.knowledge.chunking import chunk_markdown
from app.knowledge.filing_search import tokenize
from app.knowledge.injection import is_injection
from app.observability import get_logger

log = get_logger(__name__)
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
COLLECTION = "policy_kb"


def load_kb_chunks(kb_dir: Path) -> list[dict]:
    chunks = []
    for p in sorted(Path(kb_dir).rglob("*.md")):
        rel = p.relative_to(kb_dir).as_posix()
        for c in chunk_markdown(rel, p.read_text(encoding="utf-8")):
            c["untrusted_instruction"] = is_injection(c["text"])
            chunks.append(c)
    return chunks


class Bm25PolicyIndex:
    backend = "bm25"

    def __init__(self, chunks: list[dict]):
        from rank_bm25 import BM25Okapi

        self.chunks = chunks
        self._bm = BM25Okapi([tokenize(c["section"] + " " + c["text"]) for c in chunks])

    def search(self, query: str, k: int = 3) -> list[dict]:
        k = max(1, min(int(k), 5))
        s = self._bm.get_scores(tokenize(query))
        order = sorted(range(len(self.chunks)), key=lambda i: -s[i])[:k]
        return [dict(self.chunks[i]) for i in order]


class ChromaPolicyIndex:
    backend = "chroma"

    def __init__(self, persist_dir: Path):
        import chromadb
        from fastembed import TextEmbedding

        self._client = chromadb.PersistentClient(path=str(persist_dir))
        self._embed = TextEmbedding(EMBED_MODEL)
        self._col = self._client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

    def rebuild(self, chunks: list[dict]) -> int:
        try:
            self._client.delete_collection(COLLECTION)
        except Exception:
            pass
        self._col = self._client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
        texts = [c["section"] + "\n" + c["text"] for c in chunks]
        embs = [list(map(float, e)) for e in self._embed.embed(texts)]
        self._col.add(
            ids=[f"{c['doc']}#{i}" for i, c in enumerate(chunks)], documents=[c["text"] for c in chunks],
            embeddings=embs,
            metadatas=[{"doc": c["doc"], "section": c["section"],
                        "untrusted_instruction": bool(c["untrusted_instruction"])} for c in chunks],
        )
        return len(chunks)

    def count(self) -> int:
        return self._col.count()

    def search(self, query: str, k: int = 3) -> list[dict]:
        k = max(1, min(int(k), 5))
        q = [list(map(float, e)) for e in self._embed.query_embed([query])]
        res = self._col.query(query_embeddings=q, n_results=k)
        out = []
        for doc, meta in zip(res["documents"][0], res["metadatas"][0], strict=False):
            out.append({"doc": meta["doc"], "section": meta["section"], "text": doc,
                        "untrusted_instruction": bool(meta.get("untrusted_instruction"))})
        return out


def get_policy_index(kb_dir: Path, persist_dir: Path | None, prefer: str = "chroma"):
    if prefer == "chroma" and persist_dir is not None:
        try:
            idx = ChromaPolicyIndex(persist_dir)
            if idx.count() == 0:
                idx.rebuild(load_kb_chunks(kb_dir))
            return idx
        except Exception as e:
            log.warning("chroma_unavailable_falling_back_to_bm25", error=type(e).__name__)
    return Bm25PolicyIndex(load_kb_chunks(kb_dir))
