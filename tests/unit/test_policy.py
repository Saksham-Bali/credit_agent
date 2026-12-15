from datetime import date

import pytest

from app.policy import routing, structure
from app.policy.engine import (
    DecideInputs,
    apply_caution,
    borrower_ineligible_reason,
    decide,
    effective_notch,
    facility_ineligible,
    rating_from_points,
    recommend,
    score_factor,
    scorecard,
)
from app.policy.loader import sector_group
from app.schemas import Assessment, Edits, MetricValue


def mv(id_, v, unit="x", note=None):
    return MetricValue(id=id_, value=v, unit=unit, formula="t", inputs=[], note=note)


@pytest.mark.parametrize("factor,value,note,points", [
    ("leverage_pf", 0.99, None, 0), ("leverage_pf", 1.0, None, 1), ("leverage_pf", 2.0, None, 2),
    ("leverage_pf", 3.99, None, 3), ("leverage_pf", 4.0, None, 4), ("leverage_pf", 5.0, None, 5),
    ("leverage_pf", None, "nm_negative_ebitda", 5),
    ("coverage_ref", 12.0, None, 0), ("coverage_ref", 11.99, None, 1), ("coverage_ref", 8.0, None, 1),
    ("coverage_ref", 5.0, None, 2), ("coverage_ref", 3.0, None, 3), ("coverage_ref", 1.5, None, 4),
    ("coverage_ref", 1.49, None, 5), ("coverage_ref", None, "no_interest", 0),
    ("current_ratio", 2.0, None, 0), ("current_ratio", 1.5, None, 1), ("current_ratio", 1.0, None, 2),
    ("current_ratio", 0.8, None, 3), ("current_ratio", 0.79, None, 4),
    ("fcf_to_debt", 0.30, None, 0), ("fcf_to_debt", 0.15, None, 1), ("fcf_to_debt", 0.05, None, 2),
    ("fcf_to_debt", 0.0, None, 3), ("fcf_to_debt", -0.01, None, 4), ("fcf_to_debt", None, "no_debt", 0),
    ("ebitda_margin", 0.25, None, 0), ("ebitda_margin", 0.15, None, 1), ("ebitda_margin", 0.08, None, 2),
    ("ebitda_margin", 0.03, None, 3), ("ebitda_margin", 0.0, None, 4),
    ("revenue_growth", 0.05, None, 0), ("revenue_growth", 0.0, None, 1), ("revenue_growth", -0.10, None, 2),
    ("revenue_growth", -0.11, None, 3),
    ("altman_z2", 2.61, None, 0), ("altman_z2", 1.10, None, 2), ("altman_z2", 1.09, None, 4),
    ("revenue_ttm", 1e10, None, 0), ("revenue_ttm", 1e9, None, 1), ("revenue_ttm", 2.5e8, None, 2),
    ("revenue_ttm", 1e8, None, 3),
])
def test_score_buckets(factor, value, note, points):
    p, missing = score_factor(factor, mv(factor, value, note=note))
    assert p == points and not missing


def test_missing_factor_gets_worst_and_flag():
    p, missing = score_factor("current_ratio", mv("current_ratio", None, note="missing_input"))
    assert p == 4 and missing


@pytest.mark.parametrize("points,rating", [(0, 1), (3, 1), (4, 2), (9, 3), (12, 4), (15, 5), (18, 6), (21, 7),
                                           (24, 8), (27, 9), (28, 10), (32, 10)])
def test_rating_map(points, rating):
    assert rating_from_points(points) == rating


@pytest.mark.parametrize("sic,group", [(2000, "S"), (2834, "S"), (4911, "S"), (5331, "C"), (4512, "C"),
                                       (1311, "C"), (3571, "G"), (7372, "G"), (8062, "S")])
def test_sector_groups(sic, group):
    assert sector_group(sic) == group


def test_eligibility():
    assert borrower_ineligible_reason(6021, True, True) == "excluded_sector"
    assert borrower_ineligible_reason(9995, True, True) == "excluded_sector"
    assert borrower_ineligible_reason(3711, False, True) == "not_10k_filer"
    assert borrower_ineligible_reason(5331, True, True) is None
    assert facility_ineligible(4_999_999, 3, "USD") == ["amount_below_minimum"]
    assert facility_ineligible(5_000_000, 3, "USD") == []
    assert "tenor_out_of_range" in facility_ineligible(10e6, 6, "USD")
    assert "currency_not_usd" in facility_ineligible(10e6, 3, "EUR")


@pytest.mark.parametrize("hard,refer,exc,rating,expected", [
    (["HOLD_LIMIT_EXCEEDED"], ["STALE_FINANCIALS"], ["X"], 3, "decline"),
    ([], ["STALE_FINANCIALS"], ["X"], 3, "refer"),
    ([], ["ANALYST_ESCALATION"], [], 3, "approve"),
    ([], [], ["CURRENT_RATIO_BELOW_MIN"], 3, "approve_with_exception"),
    ([], [], [], 6, "approve_with_conditions"),
    ([], [], [], 8, "approve_with_conditions"),
    ([], [], [], 5, "approve"),
])
def test_recommend(hard, refer, exc, rating, expected):
    assert recommend(hard, refer, exc, rating) == expected


@pytest.mark.parametrize("rec,caution,out", [
    ("approve", "add_conditions", "approve_with_conditions"), ("approve", "refer", "refer"),
    ("decline", "refer", "decline"), ("approve_with_exception", "add_conditions", "approve_with_exception"),
    ("refer", "none", "refer"),
])
def test_caution_only_moves_towards_caution(rec, caution, out):
    assert apply_caution(rec, caution) == out


def test_pricing_tenor_rounding():
    assert structure.spread_for(1) == 0.01 and structure.spread_for(5) == 0.02 and structure.spread_for(9) is None
    assert structure.max_tenor_for(5) == 5 and structure.max_tenor_for(6) == 3
    assert structure.ceil_to(2.01, 0.25) == 2.25 and structure.ceil_to(2.25, 0.25) == 2.25
    assert structure.floor_to(3.49, 0.25) == 3.25 and structure.floor_to(12_345_678, 5e6) == 10e6


def _metrics(**over):
    base = dict(leverage_pf=2.0, coverage_pf=8.0, current_ratio=1.5, amount_to_revenue=0.05, ebitda_ttm=500e6,
                cash=200e6, financials_age_days=100, base_rate=0.05, interest_expense_ttm=50e6,
                facility_amount=50e6, coverage_ref=8.0)
    base.update(over)
    return {k: mv(k, v) for k, v in base.items()}


def _inputs(**over):
    d = dict(metrics=_metrics(), base_rating=4, sector_group="G", amount=50e6, tenor_years=3, currency="USD",
             assessment=None, evidence_ids=set(), missing_core=[], flag_codes=[], mandatory_unresolved=[],
             verification_failed=False, degraded=[], risk_flags=[], gc_disagreement=False, base_series="SOFR",
             base_date=date(2024, 1, 2))
    d.update(over)
    return DecideInputs(**d)


def test_decide_clean_approve_and_l2_for_amount():
    d, m = decide(_inputs())
    assert d.recommendation == "approve" and d.final_rating == 4
    assert d.l2_reasons == ["AMOUNT_OVER_25M"] and d.approval_levels == ["L1", "L2"]
    assert d.pricing.spread == 0.015 and m["coverage_pf"].value == pytest.approx(500e6 / (50e6 + 50e6 * 0.065))
    types = {c.type for c in d.covenants}
    assert {"max_total_leverage", "min_interest_coverage", "reporting"} <= types


def test_leverage_exactly_at_limit_passes():
    d, _ = decide(_inputs(metrics=_metrics(leverage_pf=3.5)))
    assert "LEVERAGE_ABOVE_MAX" not in d.exceptions
    d2, _ = decide(_inputs(metrics=_metrics(leverage_pf=3.51)))
    assert "LEVERAGE_ABOVE_MAX" in d2.exceptions and d2.recommendation == "approve_with_exception"


def test_hard_declines():
    d, _ = decide(_inputs(amount=200e6))
    assert "HOLD_LIMIT_EXCEEDED" in d.hard_declines and d.recommendation == "decline"
    d, _ = decide(_inputs(amount=4e6))
    assert "INELIGIBLE_FACILITY" in d.hard_declines
    d, _ = decide(_inputs(base_rating=9))
    assert "RATING_9_OR_WORSE" in d.hard_declines and d.pricing is None
    a = Assessment(going_concern="confirmed_doubt", findings=[], risks=[], mitigants=[])
    d, _ = decide(_inputs(assessment=a))
    assert "GOING_CONCERN_CONFIRMED" in d.hard_declines


def test_refer_rules():
    d, _ = decide(_inputs(metrics=_metrics(financials_age_days=451)))
    assert d.recommendation == "refer" and "STALE_FINANCIALS" in d.refer_reasons
    d, _ = decide(_inputs(verification_failed=True))
    assert d.recommendation == "refer" and "VERIFICATION_FAILED" in d.l2_reasons


def test_notch_requires_evidence_and_allowed_reason():
    a = Assessment(going_concern="not_applicable", notch=1, notch_reason_code="liquidity_stress",
                   notch_evidence_ids=["P1"])
    assert effective_notch(a, {"P1"}) == (1, None)
    assert effective_notch(a, set())[0] == 0
    a2 = a.model_copy(update={"notch_reason_code": "strong_liquidity"})
    assert effective_notch(a2, {"P1"})[0] == 0
    up = Assessment(going_concern="not_applicable", notch=-1, notch_reason_code="strong_liquidity",
                    notch_evidence_ids=["P1"])
    d, _ = decide(_inputs(assessment=up, evidence_ids={"P1"}))
    assert d.final_rating == 3 and "RATING_UPGRADE" in d.l2_reasons


def test_covenants_rating_6_add_liquidity_and_conditions():
    d, m = decide(_inputs(base_rating=6))
    assert any(c.type == "min_liquidity" and c.level == 100e6 for c in d.covenants)
    assert d.recommendation == "approve_with_conditions" and "RATING_6_OR_WORSE" in d.l2_reasons
    assert m["covenant_min_liquidity"].value == 100e6


def test_covenant_not_settable_and_tenor():
    d, _ = decide(_inputs(metrics=_metrics(ebitda_ttm=-1.0, leverage_pf=None), base_rating=5))
    assert "COVENANT_NOT_SETTABLE" in d.exceptions
    d, _ = decide(_inputs(base_rating=6, tenor_years=5))
    assert "TENOR_ABOVE_MAX" in d.exceptions


def test_edits_tighten_covenant():
    d, _ = decide(_inputs(edits=Edits(max_leverage_covenant=2.5, add_conditions=["Monthly borrowing base."])))
    lev = next(c for c in d.covenants if c.type == "max_total_leverage")
    assert lev.level == 2.5 and "Monthly borrowing base." in d.conditions


def test_routing_reasons():
    r = routing.l2_reasons(amount=10e6, final_rating=3, exceptions=[], notch=0, degraded=["fred_cache"],
                           risk_flags=["possible_injection"], flag_codes=[], verification_failed=False,
                           gc_disagreement=True, l1_override=True)
    assert r == ["DEGRADED_DATA", "INJECTION_FLAG", "GC_DISAGREEMENT", "L1_OVERRIDE"]
    assert routing.approval_levels([]) == ["L1"]


def test_scorecard_total():
    m = {k: mv(k, v) for k, v in dict(leverage_pf=0.5, coverage_ref=20, current_ratio=2.5, fcf_to_debt=0.5,
                                       ebitda_margin=0.3, revenue_growth=0.1, altman_z2=3, revenue_ttm=2e10).items()}
    sc = scorecard(m)
    assert sc.total == 0 and sc.base_rating == 1 and not sc.missing
