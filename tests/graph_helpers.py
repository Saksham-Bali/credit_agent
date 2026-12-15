from __future__ import annotations

import uuid
from datetime import date

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.config import project_root
from app.graph.build import build_graph
from app.graph.state import Deps
from app.knowledge.policy_search import Bm25PolicyIndex, load_kb_chunks
from tests.fakes import FakeLLM, FakeProvider

_POLICY = None


def policy_index():
    global _POLICY
    if _POLICY is None:
        _POLICY = Bm25PolicyIndex(load_kb_chunks(project_root() / "kb"))
    return _POLICY


class Booker:
    def __init__(self, fail_times=0):
        self.facilities = {}
        self.calls = 0
        self.fail_times = fail_times

    def __call__(self, payload, key):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("LOS down")
        if key not in self.facilities:
            self.facilities[key] = {"facility_id": f"FAC-{10000 + len(self.facilities) + 1}", **payload}
        return {"facility_id": self.facilities[key]["facility_id"]}


def make(provider=None, llm=None, booker=None, checkpointer=None, tmp_path=None, max_calls=12):
    provider = provider or FakeProvider()
    llm = llm or FakeLLM()
    booker = booker if booker is not None else Booker()
    deps = Deps(provider=provider, llm=llm, judge=llm, policy_index=policy_index(),
                index_cache_dir=tmp_path, book_fn=booker, max_llm_calls=max_calls)
    graph = build_graph(checkpointer or InMemorySaver())
    return graph, deps, llm, booker


def start(graph, deps, text, as_of=date(2024, 12, 1), run_id=None):
    run_id = run_id or uuid.uuid4().hex[:12]
    cfg = {"configurable": {"thread_id": run_id, "deps": deps}}
    graph.invoke({"run_id": run_id, "request_text": text, "as_of_override": as_of.isoformat(), "mode": "live",
                  "blind": False}, cfg)
    return run_id, cfg, graph.get_state(cfg).values


def review(graph, cfg, level, decision, reviewer, **kw):
    rd = {"level": level, "decision": decision, "reviewer_id": reviewer, "comment": kw.get("comment", ""),
          "exception_note": kw.get("exception_note"), "edits": kw.get("edits"), "timestamp": "2024-12-01T10:00:00"}
    graph.invoke(Command(resume=rd), cfg)
    return graph.get_state(cfg).values
