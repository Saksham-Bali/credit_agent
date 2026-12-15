"""Graph wiring."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import pipeline as n
from app.graph.state import State

TERMINAL_EARLY = ("failed", "needs_clarification", "out_of_scope")


def _ok(next_node: str):
    def router(state) -> str:
        return "finalize" if state.get("status") in TERMINAL_EARLY else next_node

    return router


def after_compute(state) -> str:
    if state.get("status") == "failed":
        return "finalize"
    return "decide" if state.get("post_edit") else "investigate"


def after_decide(state) -> str:
    if state.get("status") == "failed":
        return "finalize"
    if state.get("post_edit"):
        return "draft_memo" if state.get("redraft_after_edit") else "verify"
    return "draft_memo"


def after_verify(state) -> str:
    if state.get("status") == "failed":
        return "finalize"
    return state.get("revise_to") or "route"


def after_review_l1(state) -> str:
    s = state.get("status")
    if s == "running":
        return "compute"  # edit
    if s == "awaiting_l2":
        return "review_l2"
    if s == "approved":
        return "book"
    return "finalize"


def after_review_l2(state) -> str:
    s = state.get("status")
    if s == "awaiting_l1":
        return "review_l1"
    if s == "approved":
        return "book"
    return "finalize"


def build_graph(checkpointer=None):
    g = StateGraph(State)
    g.add_node("intake", n.intake)
    g.add_node("interpret", n.interpret)
    g.add_node("resolve_entity", n.resolve_entity)
    g.add_node("fetch_data", n.fetch_data)
    g.add_node("compute", n.compute)
    g.add_node("investigate", n.investigate)
    g.add_node("assess", n.assess)
    g.add_node("decide", n.decide_node)
    g.add_node("draft_memo", n.draft_memo)
    g.add_node("verify", n.verify)
    g.add_node("route", n.route)
    g.add_node("review_l1", n.review_l1)
    g.add_node("review_l2", n.review_l2)
    g.add_node("book", n.book)
    g.add_node("finalize", n.finalize)

    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", _ok("interpret"), ["interpret", "finalize"])
    g.add_conditional_edges("interpret", _ok("resolve_entity"), ["resolve_entity", "finalize"])
    g.add_conditional_edges("resolve_entity", _ok("fetch_data"), ["fetch_data", "finalize"])
    g.add_conditional_edges("fetch_data", _ok("compute"), ["compute", "finalize"])
    g.add_conditional_edges("compute", after_compute, ["investigate", "decide", "finalize"])
    g.add_conditional_edges("investigate", _ok("assess"), ["assess", "finalize"])
    g.add_conditional_edges("assess", _ok("decide"), ["decide", "finalize"])
    g.add_conditional_edges("decide", after_decide, ["draft_memo", "verify", "finalize"])
    g.add_conditional_edges("draft_memo", _ok("verify"), ["verify", "finalize"])
    g.add_conditional_edges("verify", after_verify, ["assess", "draft_memo", "route", "finalize"])
    g.add_conditional_edges("route", _ok("review_l1"), ["review_l1", "finalize"])
    g.add_conditional_edges("review_l1", after_review_l1, ["compute", "review_l2", "book", "finalize"])
    g.add_conditional_edges("review_l2", after_review_l2, ["review_l1", "book", "finalize"])
    g.add_edge("book", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


def sqlite_checkpointer(path: Path):
    from langgraph.checkpoint.sqlite import SqliteSaver

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return SqliteSaver(conn)
