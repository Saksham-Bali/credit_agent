from datetime import date

import pytest

from app.finance.facts import FactSet, classify, compute_anchors
from app.finance.metrics import altman_z2, altman_zone, compute_base_metrics
from app.finance.normalize import CORE_DURATION_TAGS, normalize, total_debt_at
from tests.factsets import F, healthy_company

AS_OF = date(2024, 12, 1)


def test_classify_periods_including_52_53_week():
    d = date.fromisoformat
    assert classify(None, d("2024-01-01")) == "instant"
    assert classify(d("2024-01-01"), d("2024-03-31")) == "Q"
    assert classify(d("2024-01-01"), d("2024-04-07")) == "Q"  # 97-day 14-week quarter
    assert classify(d("2023-01-29"), d("2024-02-03")) == "FY"  # 370-day 53-week year
    assert classify(d("2024-01-01"), d("2024-06-30")) == "H1"
    assert classify(d("2024-01-01"), d("2024-09-30")) == "9M"
    assert classify(d("2024-01-01"), d("2024-02-15")) == "other"
    assert classify(d("2023-09-04"), d("2024-02-18")) == "H1"  # Costco 24-week half (168 days)
    assert classify(d("2023-09-04"), d("2024-05-12")) == "9M"  # Costco 36 weeks (251 days)


def test_lookahead_filter_and_restatement():
    facts = [
        F("Revenues", 100, "2023-12-31", "2023-01-01", "2024-02-01"),
        F("Revenues", 110, "2023-12-31", "2023-01-01", "2024-06-01"),  # restated later
        F("Revenues", 999, "2023-12-31", "2023-01-01", "2025-02-01"),  # after as_of
    ]
    fs = FactSet(facts, date(2024, 12, 1))
    assert fs.get("Revenues", date(2023, 1, 1), date(2023, 12, 31)).value == 110
    fs2 = FactSet(facts, date(2024, 3, 1))
    assert fs2.get("Revenues", date(2023, 1, 1), date(2023, 12, 31)).value == 100


def test_ttm_uses_ytd_not_standalone_quarter_with_same_end():
    facts = healthy_company()
    # standalone Q3 2024 with the same end date as the 9M YTD figure
    facts.append(F("Revenues", 280, "2024-09-30", "2024-07-01", "2024-10-30", "10-Q"))
    facts.append(F("Revenues", 250, "2023-09-30", "2023-07-01", "2024-10-30", "10-Q"))
    n = normalize(facts, AS_OF)
    assert n.anchors.ytd_kind == "9M"
    assert n.ttm["revenue"].value == pytest.approx(1000 + 800 - 700)


def test_ttm_falls_back_to_fy_without_ytd():
    facts = [f for f in healthy_company() if f.form != "10-Q"]
    n = normalize(facts, AS_OF)
    assert n.ttm["revenue"].value == 1000
    assert "ttm_is_fy" in n.ttm["revenue"].note


def test_tag_switch_between_years_gives_growth():
    facts = [
        F("SalesRevenueNet", 900, "2022-12-31", "2022-01-01", "2023-02-20"),
        F("RevenueFromContractWithCustomerExcludingAssessedTax", 1000, "2023-12-31", "2023-01-01", "2024-02-20"),
        F("OperatingIncomeLoss", 100, "2023-12-31", "2023-01-01", "2024-02-20"),
        F("OperatingIncomeLoss", 90, "2022-12-31", "2022-01-01", "2023-02-20"),
    ]
    n = normalize(facts, AS_OF)
    assert n.fy["revenue"].value == 1000 and n.fy_prior["revenue"].value == 900
    assert n.fy["revenue"].tags != n.fy_prior["revenue"].tags


def test_capex_negative_stored_positive():
    facts = healthy_company()
    facts = [f for f in facts if f.tag != "PaymentsToAcquirePropertyPlantAndEquipment"]
    facts.append(F("PaymentsToAcquirePropertyPlantAndEquipment", -60, "2023-12-31", "2023-01-01", "2024-02-20"))
    n = normalize(facts, AS_OF)
    assert n.ttm["capex"].value == 60


def test_balance_sheet_anchor_uses_latest_assets_date_and_annual_fallback():
    n = normalize(healthy_company(), AS_OF)
    assert n.anchors.bs_date == date(2024, 9, 30)
    assert n.bs["cash"].value == 120
    assert "from_annual_balance_sheet" in n.bs["maturities_y1"].note


@pytest.mark.parametrize(
    "tags,expected_method,expected_value",
    [
        ({"LongTermDebt": 100, "ShortTermBorrowings": 10}, "P1", 110),
        ({"LongTermDebtNoncurrent": 90, "LongTermDebtCurrent": 10, "ShortTermBorrowings": 5}, "P2", 105),
        ({"LongTermDebtNoncurrent": 90, "DebtCurrent": 15}, "P3", 105),
        ({"LongTermDebtAndCapitalLeaseObligations": 80, "LongTermDebtAndCapitalLeaseObligationsCurrent": 5}, "P4", 85),
        ({"LongTermDebtNoncurrent": 70}, "P5", 70),
        ({"LongTermDebtNoncurrent": 70, "ShortTermBorrowings": 9}, "P5", 79),
        ({"UnsecuredDebt": 1482, "ConvertibleDebtNoncurrent": 368}, "P6", 1850),
        ({"DebtCurrent": 558, "ShortTermBankLoansAndNotesPayable": 558}, "P6", 558),
        ({"SecuredLongTermDebt": 2632, "ConvertibleLongTermNotesPayable": 3033, "FinanceLeaseLiability": 10}, "P6", 5675),
        ({"LongTermDebt": 100, "FinanceLeaseLiability": 7}, "P1", 107),
        ({"LongTermDebtAndCapitalLeaseObligations": 80, "FinanceLeaseLiability": 7}, "P4", 80),
    ],
)
def test_debt_paths(tags, expected_method, expected_value):
    facts = [F(t, v, "2024-06-30", None, "2024-08-01", "10-Q") for t, v in tags.items()]
    fs = FactSet(facts, AS_OF)
    nv = total_debt_at(fs, date(2024, 6, 30))
    assert nv.method == expected_method and nv.value == expected_value


def test_debt_free_company():
    facts = [f for f in healthy_company() if f.tag not in ("LongTermDebt", "InterestExpense")]
    n = normalize(facts, AS_OF)
    assert n.bs["total_debt"].value == 0 and n.ttm["interest_expense"].value == 0
    assert "interest_expense" not in n.missing_core


def test_fy_anchor_and_prior():
    fs = FactSet(healthy_company(), AS_OF)
    a = compute_anchors(fs, CORE_DURATION_TAGS)
    assert a.fy == (date(2023, 1, 1), date(2023, 12, 31))
    assert a.fy_prior == (date(2022, 1, 1), date(2022, 12, 31))
    assert a.fy_prior2 == (date(2021, 1, 1), date(2021, 12, 31))


def test_metrics_hand_computed():
    n = normalize(healthy_company(), AS_OF)
    m = compute_base_metrics(n, 50.0, 3, 0.05, 0.02, AS_OF)
    v = {k: x.value for k, x in m.items()}
    assert v["revenue_ttm"] == 1100
    assert v["operating_income_ttm"] == 175
    assert v["ebitda_ttm"] == 175 + 54
    assert v["total_debt"] == 300
    assert v["leverage"] == pytest.approx(300 / 229)
    assert v["leverage_pf"] == pytest.approx(350 / 229)
    assert v["pro_forma_interest_ref"] == pytest.approx(20 + 50 * 0.07)
    assert v["coverage_ref"] == pytest.approx(229 / 23.5)
    assert v["current_ratio"] == pytest.approx(400 / 250)
    assert v["revenue_growth"] == pytest.approx(1000 / 900 - 1)
    assert v["fcf_ttm"] == pytest.approx(180 - 65)
    assert v["financials_age_days"] == (AS_OF - date(2024, 9, 30)).days
    assert v["amount_to_revenue"] == pytest.approx(50 / 1100)


def test_nm_cases():
    facts = [f for f in healthy_company() if f.tag != "OperatingIncomeLoss"]
    for end, start, val, filed, form in [("2023-12-31", "2023-01-01", -100, "2024-02-20", "10-K"),
                                         ("2022-12-31", "2022-01-01", 10, "2024-02-20", "10-K")]:
        facts.append(F("OperatingIncomeLoss", val, end, start, filed, form))
    n = normalize(facts, AS_OF)
    m = compute_base_metrics(n, 50.0, 3, 0.05, 0.02, AS_OF)
    assert m["leverage_pf"].value is None and m["leverage_pf"].note == "nm_negative_ebitda"


def test_altman():
    z = altman_z2(400, 250, 1500, 500, 175, 700, 800)
    exp = 6.56 * 150 / 1500 + 3.26 * 500 / 1500 + 6.72 * 175 / 1500 + 1.05 * 700 / 800
    assert z == pytest.approx(exp)
    assert altman_zone(2.61) == "safe" and altman_zone(1.5) == "grey" and altman_zone(1.0) == "distress"
    assert altman_z2(None, 1, 1, 1, 1, 1, 1) is None


def test_operating_income_fallback_from_pretax():
    facts = [f for f in healthy_company() if f.tag != "OperatingIncomeLoss"]
    for end, start, v, filed, form in [("2023-12-31", "2023-01-01", 130, "2024-02-20", "10-K"),
                                       ("2024-09-30", "2024-01-01", 110, "2024-10-30", "10-Q"),
                                       ("2023-09-30", "2023-01-01", 85, "2024-10-30", "10-Q")]:
        facts.append(F("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                       v, end, start, filed, form))
    n = normalize(facts, AS_OF)
    assert n.ttm["operating_income"].value == (130 + 20) + (110 + 15) - (85 + 15)
    assert "operating_income" not in n.missing_core
