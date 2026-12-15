"""Rebuild the Chroma policy index from kb/ (idempotent).  Usage: python -m scripts.ingest_kb"""

from __future__ import annotations

from app.config import get_settings, project_root
from app.knowledge.policy_search import ChromaPolicyIndex, load_kb_chunks


def main() -> None:
    s = get_settings()
    s.chroma_dir.mkdir(parents=True, exist_ok=True)
    idx = ChromaPolicyIndex(s.chroma_dir)
    n = idx.rebuild(load_kb_chunks(project_root() / "kb"))
    print(f"indexed {n} chunks into {s.chroma_dir}")


if __name__ == "__main__":
    main()
