"""Approval authority. Pure functions."""

from __future__ import annotations

from app.policy.loader import load_policy


def l2_reasons(
    *,
    amount: float,
    final_rating: int,
    exceptions: list[str],
    notch: int,
    degraded: list[str],
    risk_flags: list[str],
    flag_codes: list[str],
    verification_failed: bool,
    gc_disagreement: bool,
    l1_override: bool = False,
    policy: dict | None = None,
) -> list[str]:
    p = policy or load_policy()
    a = p["approval"]
    r: list[str] = []
    if amount > a["l2_amount_over"]:
        r.append("AMOUNT_OVER_25M")
    if final_rating >= a["l2_rating_min"]:
        r.append("RATING_6_OR_WORSE")
    if exceptions:
        r.append("POLICY_EXCEPTION")
    if notch == -1:
        r.append("RATING_UPGRADE")
    if degraded:
        r.append("DEGRADED_DATA")
    if "possible_injection" in risk_flags or "INJECTION_IN_TEXT" in flag_codes:
        r.append("INJECTION_FLAG")
    if verification_failed:
        r.append("VERIFICATION_FAILED")
    if gc_disagreement:
        r.append("GC_DISAGREEMENT")
    if l1_override:
        r.append("L1_OVERRIDE")
    return r


def approval_levels(reasons: list[str]) -> list[str]:
    return ["L1", "L2"] if reasons else ["L1"]
