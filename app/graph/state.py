"""Graph state and per-run dependencies."""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, TypedDict


class State(TypedDict, total=False):
    run_id: str
    request_text: str
    requester_id: str
    as_of_override: str | None
    cik_hint: int | None
    mode: str                       # live | backtest
    blind: bool
    as_of: str                      # ISO date
    status: str
    status_reason: str | None
    request: dict | None            # CreditRequest
    borrower: dict | None           # Borrower
    clarification: dict | None      # {"questions": [...], "candidates": [...]}
    facts: list[dict]
    filing_refs: dict               # {"10-K": FilingRef dict, "10-Q": ...}
    quarantined: list[str]          # chunk keys "accession:item:idx"
    gc_hits: list[dict]             # {item, excerpt, passage_id}
    evidence: dict[str, dict]       # id -> Evidence
    next_ids: dict[str, int]        # counters for P/Q/T
    metrics: dict[str, dict]        # id -> MetricValue
    scorecard: dict
    base_rating: int
    missing_core: list[str]
    debt_method: str | None
    flags: list[dict]
    risk_flags: list[str]
    degraded: list[str]
    assessment: dict | None
    decision: dict | None
    memo_draft: dict | None
    verification: dict
    verify_feedback: list[str]
    revision_attempts: int
    verification_failed: bool
    post_edit: bool
    prev_recommendation: str | None
    redraft_after_edit: bool
    revise_to: str | None
    l1_override: bool
    edits: dict | None
    edit_cycles: int
    reviews: list[dict]
    last_review: dict | None
    final_decision: str | None
    booking: dict | None
    memo_markdown: str | None
    usage: dict
    trace: Annotated[list[dict], operator.add]
    tool_log: Annotated[list[dict], operator.add]


@dataclass
class Deps:
    provider: Any                         # DataProvider
    llm: Any                              # generator gateway (or fake)
    judge: Any                            # judge gateway (or fake)
    policy_index: Any                     # search(query, k) -> list[dict]
    index_cache_dir: Path | None = None
    scrubber: Any = None                  # blind mode only
    book_fn: Any = None                   # callable(payload, idempotency_key) -> dict
    dry_run_booking: bool = False
    max_llm_calls: int = 12
    probe: Any = None
    extra: dict = field(default_factory=dict)


def deps_of(config) -> Deps:
    return config["configurable"]["deps"]
