"""Data contracts. Field names are part of the specification."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Recommendation = Literal["approve", "approve_with_conditions", "approve_with_exception", "refer", "decline"]
RunStatus = Literal[
    "running", "awaiting_l1", "awaiting_l2", "booked", "declined", "referred",
    "needs_clarification", "out_of_scope", "booking_failed", "failed", "approved",
]


class CreditRequest(BaseModel):
    borrower_query: str | None = None
    ticker: str | None = None
    amount_usd: float | None = None
    tenor_years: int = 3
    facility_type: Literal["revolving_credit_facility", "term_loan"] = "revolving_credit_facility"
    purpose: str | None = None
    currency: str = "USD"
    as_of: date
    mode: Literal["live", "backtest"] = "live"
    blind: bool = False
    missing_fields: list[str] = []
    clarifying_questions: list[str] = []
    confidence: float = 1.0
    notes: list[str] = []


class Borrower(BaseModel):
    cik: int
    name: str
    alias: str
    ticker: str | None = None
    sic: int
    sic_description: str
    sector_group: Literal["S", "C", "G"]


class Fact(BaseModel):
    id: str
    tag: str
    value: float
    unit: str
    start: date | None = None
    end: date
    fy: int | None = None
    fp: str | None = None
    form: str
    accn: str
    filed: date


class Evidence(BaseModel):
    id: str
    kind: Literal["xbrl_fact", "filing_passage", "policy_passage", "rate", "trend_point"]
    event_date: date | None = None
    source_url: str | None = None
    content: str
    data: dict = {}


class MetricValue(BaseModel):
    id: str
    value: float | None
    unit: Literal["usd", "x", "pct", "score", "days", "years", "rating"]
    formula: str
    inputs: list[str] = []
    note: str | None = None


class Flag(BaseModel):
    code: str
    kind: Literal["mandatory", "advisory", "control"]
    message: str
    metric_ids: list[str] = []
    evidence_ids: list[str] = []


class Finding(BaseModel):
    flag_code: str | None = None
    summary: str
    direction: Literal["negative", "positive", "neutral"]
    evidence_ids: list[str] = []


NotchReason = Literal[
    "none", "liquidity_stress", "near_term_maturities", "covenant_or_default_disclosure",
    "litigation_or_regulatory", "concentration", "refinancing_completed", "strong_liquidity",
    "one_off_charges",
]


class Assessment(BaseModel):
    findings: list[Finding] = []
    going_concern: Literal["confirmed_doubt", "hypothetical_mention", "not_found", "not_applicable"]
    going_concern_evidence_ids: list[str] = []
    notch: Literal[-1, 0, 1] = 0
    notch_reason_code: NotchReason = "none"
    notch_rationale: str = ""
    notch_evidence_ids: list[str] = []
    caution: Literal["none", "add_conditions", "refer"] = "none"
    caution_rationale: str = ""
    caution_evidence_ids: list[str] = []
    risks: list[Finding] = []
    mitigants: list[Finding] = []


class PolicyCheck(BaseModel):
    code: str
    kind: Literal["eligibility", "threshold", "hard_decline", "refer_rule"]
    description: str
    metric_id: str | None = None
    actual: float | None = None
    limit: float | None = None
    passed: bool


class Covenant(BaseModel):
    type: Literal["max_total_leverage", "min_interest_coverage", "min_liquidity", "reporting"]
    level: float | None = None
    unit: Literal["x", "usd", "text"]
    pro_forma_actual: float | None = None
    headroom: float | None = None
    text: str


class Pricing(BaseModel):
    base_series: str
    base_date: date
    base_rate: float
    spread: float
    all_in_rate: float
    evidence_id: str = "R1"


class Decision(BaseModel):
    base_rating: int
    notch: int
    final_rating: int
    checks: list[PolicyCheck]
    exceptions: list[str]
    hard_declines: list[str]
    refer_reasons: list[str]
    policy_recommendation: Recommendation
    recommendation: Recommendation
    covenants: list[Covenant]
    pricing: Pricing | None
    approval_levels: list[Literal["L1", "L2"]]
    l2_reasons: list[str]
    conditions: list[str] = []
    recommendation_changed: bool = False


class MemoDraft(BaseModel):
    """Placeholders + [ID] citations, no literal numbers. Word limits are prompt guidance only."""

    executive_summary: str
    business_overview: str
    financial_analysis: str
    risks_and_mitigants: str
    structure_rationale: str
    recommendation_rationale: str


class Verification(BaseModel):
    status: Literal["passed", "failed", "skipped"] = "skipped"
    failures: dict[str, list[str]] = {}
    groundedness: float | None = None
    judge_verdicts: list[dict] = []
    revision_attempts: int = 0


class Edits(BaseModel):
    amount_usd: float | None = None
    tenor_years: int | None = None
    add_conditions: list[str] = []
    max_leverage_covenant: float | None = None
    min_coverage_covenant: float | None = None


class ReviewDecision(BaseModel):
    level: Literal["L1", "L2"]
    decision: Literal["approve", "decline", "refer", "edit", "send_back"]
    reviewer_id: str = Field(min_length=1, max_length=64)
    comment: str = Field(default="", max_length=2000)
    exception_note: str | None = Field(default=None, max_length=2000)
    edits: Edits | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class TraceEvent(BaseModel):
    node: str
    started_at: datetime
    duration_ms: int
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    model: str | None = None
    error: str | None = None


class CreditDecision(BaseModel):
    run_id: str
    status: RunStatus
    mode: Literal["live", "backtest"]
    as_of: date
    borrower: Borrower | None
    request: CreditRequest | None
    metrics: dict[str, MetricValue] = {}
    flags: list[Flag] = []
    assessment: Assessment | None = None
    decision: Decision | None = None
    memo_markdown: str | None = None
    evidence: list[Evidence] = []
    verification: Verification = Verification()
    reviews: list[ReviewDecision] = []
    final_decision: Literal["approve", "decline", "refer"] | None = None
    booking: dict | None = None
    degraded: list[str] = []
    usage: dict = {}
    status_reason: str | None = None
