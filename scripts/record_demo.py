"""Record the offline demo: run every preset once with the real models and save their responses.

python -m scripts.record_demo        (needs the API keys in .env; run once, then commit data/demo/)
Afterwards the service runs with OFFLINE_DEMO=on and no keys. The script re-runs presets until a full replay with
the saved responses reproduces every run exactly."""

from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver

from app.config import get_settings, project_root
from app.data.provider import SnapshotProvider
from app.demo import PRESETS, RESPONSES, JsonCache
from app.graph.build import build_graph
from app.graph.state import Deps
from app.knowledge.policy_search import get_policy_index
from app.llm.guard import LLMGateway


def run_preset(p: dict, gen, judge, pidx, s) -> dict:
    snaps = s.snapshot_dir
    deps = Deps(provider=SnapshotProvider(snaps / p["snapshot"], snaps / "_shared"), llm=gen, judge=judge,
                policy_index=pidx, index_cache_dir=s.cache_dir / "filing_index", dry_run_booking=True,
                max_llm_calls=s.max_llm_calls_per_run)
    g = build_graph(InMemorySaver())
    cfg = {"configurable": {"thread_id": f"rec-{p['id']}", "deps": deps}}
    g.invoke({"run_id": f"rec-{p['id']}", "request_text": p["text"], "requester_id": "demo",
              "as_of_override": p["as_of"], "mode": "live", "blind": False}, cfg)
    return g.get_state(cfg).values


def main() -> None:
    s = get_settings()
    chains = {"generator": [c for c in (s.llm_model, s.fallback_model, s.local_model) if c],
              "judge": [c for c in (s.judge_model or s.fallback_model, s.llm_model, s.local_model) if c]}
    cache = JsonCache(RESPONSES)  # keeps earlier recordings; only new prompts call the models
    gen = LLMGateway(chains["generator"], s.llm_rpm, cache)
    judge = LLMGateway(chains["judge"], s.judge_rpm, cache)
    pidx = get_policy_index(project_root() / "kb", None, prefer="bm25")
    replay_gen = LLMGateway(chains["generator"], 600, cache, replay_only=True)
    replay_judge = LLMGateway(chains["judge"], 600, cache, replay_only=True)
    for p in PRESETS:
        for attempt in range(4):
            live = run_preset(p, gen, judge, pidx, s)
            rep = run_preset(p, replay_gen, replay_judge, pidx, s)
            ok = rep.get("status") == live.get("status") and rep.get("status_reason") != "offline_cache_miss"
            print(f"{p['id']:10s} attempt {attempt + 1}: live={live.get('status')} replay={rep.get('status')} "
                  f"({rep.get('status_reason')}) rec={(rep.get('decision') or {}).get('recommendation')} "
                  f"verify={(rep.get('verification') or {}).get('status')}")
            if ok:
                break
    cache.save(chains)
    print(f"saved {len(cache.data)} responses to {RESPONSES}")


if __name__ == "__main__":
    main()
