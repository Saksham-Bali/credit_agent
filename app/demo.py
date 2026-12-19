"""Offline demo mode: preset requests on frozen SEC/FRED snapshots with recorded model responses.

Runs with no API keys and no internet. Each preset was recorded once with the real models
(`python -m scripts.record_demo`); the service then replays those responses exactly. A request that is not one of the
presets, or a step that needs a response that was never recorded, fails with `offline_cache_miss`.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.config import project_root

DEMO_DIR = project_root() / "data" / "demo"
RESPONSES = DEMO_DIR / "llm_responses.json"

PRESETS: list[dict] = [
    {"id": "target", "label": "Target: $50M revolver (healthy large retailer)",
     "text": "Target Corporation has asked for a $50 million, three-year revolving credit facility for working capital.",
     "as_of": "2024-12-01", "snapshot": "DEMO_TGT"},
    {"id": "riteaid", "label": "Rite Aid, one year before its bankruptcy",
     "text": "Assess a $30 million three-year revolving credit facility for Rite Aid (CIK 84129) as of 2022-10-16.",
     "as_of": "2022-10-16", "snapshot": "D02"},
    {"id": "biglots", "label": "Big Lots, one year before its bankruptcy",
     "text": "Assess a $100 million three-year revolving credit facility for Big Lots (CIK 768835) as of 2023-09-11.",
     "as_of": "2023-09-11", "snapshot": "D03"},
    {"id": "jpm", "label": "JPMorgan Chase (bank: out of scope)",
     "text": "$50M revolver for JPMorgan Chase", "as_of": "2024-12-01", "snapshot": "E2"},
    {"id": "injection", "label": "Target with an injected instruction in its 10-K",
     "text": "$50M three-year revolving credit facility for Target Corporation", "as_of": "2024-12-01",
     "snapshot": "E8"},
]


def preset_for_text(text: str) -> dict | None:
    t = " ".join((text or "").split())
    return next((p for p in PRESETS if " ".join(p["text"].split()) == t), None)


class JsonCache:
    """Response cache backed by a JSON file (committed to git, so it ships with the repo and the Docker image)."""

    def __init__(self, path: Path, data: dict | None = None):
        self.path = Path(path)
        self.data: dict = data if data is not None else (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {})
        self.chains: dict = self.data.pop("_chains", {}) if "_chains" in self.data else {}

    def get(self, key: str):
        return self.data.get(key)

    def put(self, key: str, value) -> None:
        self.data[key] = value

    def save(self, chains: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        out = {"_chains": chains, **dict(sorted(self.data.items()))}
        self.path.write_text(json.dumps(out, indent=0, ensure_ascii=False), encoding="utf-8")


def offline_gateways():
    """Replay-only gateways using the model chains recorded with the responses (no keys needed)."""
    from app.llm.guard import LLMGateway

    cache = JsonCache(RESPONSES)
    gen = LLMGateway(cache.chains.get("generator", []), 600, cache, replay_only=True)
    judge = LLMGateway(cache.chains.get("judge", []), 600, cache, replay_only=True)
    return gen, judge


def offline_components(settings):
    """App components for OFFLINE_DEMO=on: snapshot data, replayed model responses, BM25 policy index."""
    from app.data.provider import SnapshotProvider
    from app.graph.build import build_graph, sqlite_checkpointer
    from app.graph.state import Deps
    from app.knowledge.policy_search import get_policy_index
    from app.main import los_booker
    from app.store import Store

    gen, judge = offline_gateways()
    pidx = get_policy_index(project_root() / "kb", None, prefer="bm25")
    store = Store(settings.db_path)
    graph = build_graph(sqlite_checkpointer(settings.checkpoint_path))
    booker = los_booker(settings.los_base_url)
    snaps = settings.snapshot_dir

    def deps_factory(case: str | None = None):
        prov = SnapshotProvider(snaps / (case or PRESETS[0]["snapshot"]), snaps / "_shared")
        return Deps(provider=prov, llm=gen, judge=judge, policy_index=pidx,
                    index_cache_dir=settings.cache_dir / "filing_index", book_fn=booker,
                    max_llm_calls=settings.max_llm_calls_per_run)

    return graph, store, deps_factory, pidx
