"""Review validation. Used by the API before resuming, and defensively by the node."""

from __future__ import annotations

from app.policy.loader import load_policy


class ReviewError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def validate_review(state: dict, rd: dict) -> None:
    p = load_policy()["approval"]
    status = state.get("status")
    level, dec = rd["level"], rd["decision"]
    expected = {"awaiting_l1": "L1", "awaiting_l2": "L2"}.get(status)
    if expected != level:
        raise ReviewError(409, f"run is {status}, not awaiting {level}")
    if level == "L2" and dec == "edit":
        raise ReviewError(422, "edit is only allowed at L1")
    if level == "L1" and dec == "send_back":
        raise ReviewError(422, "send_back is only allowed at L2")
    l1_ids = {r["reviewer_id"] for r in state.get("reviews") or [] if r["level"] == "L1"}
    if level == "L2" and rd["reviewer_id"] in l1_ids:
        raise ReviewError(422, "four-eyes: the L2 reviewer must differ from every L1 reviewer on this run")
    d = state.get("decision") or {}
    if dec == "approve":
        blocked = [c for c in d.get("hard_declines", []) if c in p["never_approvable"]]
        if blocked:
            raise ReviewError(422, f"cannot be approved under policy: {', '.join(blocked)}")
        if level == "L1" and d.get("recommendation") in ("refer", "decline"):
            note = (rd.get("exception_note") or "").strip()
            if len(note) < p["override_note_min_chars"]:
                raise ReviewError(422, f"approving a {d.get('recommendation')} recommendation needs an exception_note "
                                       f"of at least {p['override_note_min_chars']} characters")
    if dec == "edit":
        e = rd.get("edits") or {}
        if not any(e.get(k) for k in ("amount_usd", "tenor_years", "add_conditions", "max_leverage_covenant",
                                       "min_coverage_covenant")):
            raise ReviewError(422, "edit decision needs at least one edit")
        if (state.get("edit_cycles") or 0) >= p["max_edit_cycles"]:
            raise ReviewError(422, f"at most {p['max_edit_cycles']} edit cycles per run")
        orig = (state.get("request") or {}).get("amount_usd") or 0
        amt = e.get("amount_usd")
        if amt is not None and not (5_000_000 <= amt <= orig):
            raise ReviewError(422, "edited amount must be between $5,000,000 and the requested amount")
        t = e.get("tenor_years")
        if t is not None and not (1 <= t <= 5):
            raise ReviewError(422, "edited tenor must be 1 to 5 years")
        conds = e.get("add_conditions") or []
        if len(conds) > 5 or any(len(c) > 200 for c in conds):
            raise ReviewError(422, "at most 5 added conditions, each at most 200 characters")
        m = state.get("metrics") or {}
        covs = {c["type"]: c for c in d.get("covenants", [])}
        ml = e.get("max_leverage_covenant")
        if ml is not None:
            cur = (covs.get("max_total_leverage") or {}).get("level")
            lev = (m.get("leverage_pf") or {}).get("value")
            if cur is None or lev is None or not (lev < ml < cur):
                raise ReviewError(422, "leverage covenant edit must be tighter than the current level and above "
                                       "pro forma leverage")
        mc = e.get("min_coverage_covenant")
        if mc is not None:
            cur = (covs.get("min_interest_coverage") or {}).get("level")
            cov = (m.get("coverage_pf") or {}).get("value")
            if cur is None or cov is None or not (cur < mc < cov):
                raise ReviewError(422, "coverage covenant edit must be tighter than the current level and below "
                                       "pro forma coverage")
