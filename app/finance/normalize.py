"""Normalisation map, per-period tag resolution, TTM and total debt."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.finance.facts import Anchors, FactSet, Period, compute_anchors

DURATION_TAGS: dict[str, list[str]] = {
    "revenue": [
        "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "SalesRevenueGoodsNet",
    ],
    "operating_income": ["OperatingIncomeLoss"],
    "d_and_a": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                "DepreciationAmortizationAndAccretionNet"],
    "interest_expense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestPaidNet"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "cfo": ["NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}
DA_COMPOSITE = ("Depreciation", "AmortizationOfIntangibleAssets")
PRETAX_TAGS = ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]

INSTANT_TAGS: dict[str, list[str]] = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "current_assets": ["AssetsCurrent"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "total_assets": ["Assets"],
    "total_liabilities": ["Liabilities"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "retained_earnings": ["RetainedEarningsAccumulatedDeficit"],
    "maturities_y1": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"],
    "maturities_y2": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo"],
    "maturities_y3": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearThree"],
    "maturities_y4": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFour"],
    "maturities_y5": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFive"],
    "maturities_after_y5": ["LongTermDebtMaturitiesRepaymentsOfPrincipalAfterYearFive"],
}
LIAB_COMPOSITE = ("LiabilitiesAndStockholdersEquity",
                  "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "StockholdersEquity")

DEBT_TAGS = [
    "LongTermDebt", "ShortTermBorrowings", "LongTermDebtNoncurrent", "LongTermDebtCurrent", "DebtCurrent",
    "LongTermDebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsCurrent",
]
LEASE_TAGS = ["FinanceLeaseLiability", "FinanceLeaseLiabilityCurrent", "FinanceLeaseLiabilityNoncurrent"]
# P6 (decisions log D-017): instrument-level tags. Long-term instruments are summed; current/short-term tags are
# often duplicates of each other, so only the largest is taken.
P6_LONG = ["ConvertibleDebtNoncurrent", "ConvertibleNotesPayable", "ConvertibleLongTermNotesPayable", "UnsecuredDebt",
           "UnsecuredLongTermDebt", "SecuredDebt", "SecuredLongTermDebt", "SeniorNotes", "LongTermNotesPayable",
           "OtherLongTermDebtNoncurrent", "LongTermLineOfCredit", "LongTermDebtNoncurrent"]
P6_SHORT = ["DebtCurrent", "LongTermDebtCurrent", "ShortTermBorrowings", "ShortTermBankLoansAndNotesPayable",
            "LineOfCredit", "CommercialPaper", "NotesPayableCurrent", "ConvertibleDebtCurrent"]

CORE_FIELDS = ["revenue", "operating_income", "d_and_a", "interest_expense", "total_debt", "cash",
               "current_assets", "current_liabilities", "total_assets", "cfo"]
CORE_DURATION_TAGS = DURATION_TAGS["revenue"] + DURATION_TAGS["operating_income"] + DURATION_TAGS["net_income"] \
    + DURATION_TAGS["cfo"] + PRETAX_TAGS

ALL_TAGS: set[str] = (
    {t for v in DURATION_TAGS.values() for t in v} | {t for v in INSTANT_TAGS.values() for t in v}
    | set(DA_COMPOSITE) | set(LIAB_COMPOSITE) | set(DEBT_TAGS) | set(LEASE_TAGS) | set(PRETAX_TAGS)
    | set(P6_LONG) | set(P6_SHORT)
)


@dataclass
class NV:
    value: float | None
    fact_ids: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    note: str | None = None
    method: str | None = None


@dataclass
class Normalized:
    as_of: date
    anchors: Anchors
    ttm: dict[str, NV]
    fy: dict[str, NV]
    fy_prior: dict[str, NV]
    fy_prior2: dict[str, NV]
    bs: dict[str, NV]
    annual_bs: dict[Period, dict[str, NV]]
    missing_core: list[str]
    debt_method: str | None
    used_fact_ids: set[str]


def _abs_if(field_name: str, v: float) -> float:
    return abs(v) if field_name == "capex" else v


def resolve_duration(fs: FactSet, field_name: str, period: Period | None) -> NV | None:
    if period is None:
        return None
    s, e = period
    for tag in DURATION_TAGS[field_name]:
        f = fs.get(tag, s, e)
        if f is not None:
            note = "interest_cash_basis" if tag == "InterestPaidNet" else None
            return NV(_abs_if(field_name, f.value), [f.id], [tag], note)
    if field_name == "operating_income":
        # Filers without OperatingIncomeLoss (e.g. JNJ): EBIT = pre-tax income + interest expense (decisions log)
        for tag in PRETAX_TAGS:
            pt = fs.get(tag, s, e)
            if pt is not None:
                ie = resolve_duration(fs, "interest_expense", period)
                if ie is not None:
                    return NV(pt.value + ie.value, [pt.id] + ie.fact_ids, [tag] + ie.tags, "ebit_from_pretax_plus_interest")
                return NV(pt.value, [pt.id], [tag], "ebit_from_pretax_no_interest")
    if field_name == "d_and_a":
        dep = fs.get(DA_COMPOSITE[0], s, e)
        if dep is not None:
            amort = fs.get(DA_COMPOSITE[1], s, e)
            ids = [dep.id] + ([amort.id] if amort else [])
            return NV(dep.value + (amort.value if amort else 0.0), ids, [DA_COMPOSITE[0], DA_COMPOSITE[1]],
                      "depreciation_plus_amortization")
    return None


def resolve_instant(fs: FactSet, field_name: str, d: date | None) -> NV | None:
    if d is None:
        return None
    for tag in INSTANT_TAGS[field_name]:
        f = fs.get(tag, None, d, tol=0)
        if f is not None:
            note = "cash_includes_restricted" if tag.startswith("CashCashEquivalentsRestricted") else None
            return NV(f.value, [f.id], [tag], note)
    if field_name == "total_liabilities":
        tot = fs.get(LIAB_COMPOSITE[0], None, d, tol=0)
        eq = fs.get(LIAB_COMPOSITE[1], None, d, tol=0) or fs.get(LIAB_COMPOSITE[2], None, d, tol=0)
        if tot is not None and eq is not None:
            return NV(tot.value - eq.value, [tot.id, eq.id], [tot.tag, eq.tag], "liabilities_derived")
    return None


def _v(fs: FactSet, tag: str, d: date):
    return fs.get(tag, None, d, tol=0)


def total_debt_at(fs: FactSet, d: date | None) -> NV | None:
    if d is None:
        return None
    stb = _v(fs, "ShortTermBorrowings", d)
    paths = []
    ltd = _v(fs, "LongTermDebt", d)
    if ltd is not None:
        paths.append(("P1", [ltd] + ([stb] if stb else []), None))
    nc, cur = _v(fs, "LongTermDebtNoncurrent", d), _v(fs, "LongTermDebtCurrent", d)
    if nc is not None and cur is not None:
        paths.append(("P2", [nc, cur] + ([stb] if stb else []), None))
    dc = _v(fs, "DebtCurrent", d)
    if nc is not None and dc is not None:
        paths.append(("P3", [nc, dc], None))
    cl = _v(fs, "LongTermDebtAndCapitalLeaseObligations", d)
    if cl is not None:
        clc = _v(fs, "LongTermDebtAndCapitalLeaseObligationsCurrent", d)
        paths.append(("P4", [cl] + ([clc] if clc else []) + ([stb] if stb else []), None))
    if nc is not None:
        # P5: noncurrent debt plus short-term borrowings when reported (decisions log); partial otherwise
        paths.append(("P5", [nc] + ([stb] if stb else []), None if stb else "debt_partial"))
    longs = [f for t in P6_LONG if (f := _v(fs, t, d)) is not None]
    shorts = [f for t in P6_SHORT if (f := _v(fs, t, d)) is not None]
    if longs or shorts:
        p6 = longs + ([max(shorts, key=lambda f: f.value)] if shorts else [])
        paths.append(("P6", p6, "debt_from_instrument_tags"))
    if not paths:
        fl = _v(fs, "FinanceLeaseLiability", d)
        lease = [fl] if fl else [x for x in (_v(fs, "FinanceLeaseLiabilityCurrent", d),
                                             _v(fs, "FinanceLeaseLiabilityNoncurrent", d)) if x]
        if lease:
            return NV(sum(f.value for f in lease), [f.id for f in lease], [f.tag for f in lease], "finance_leases_only",
                      "LEASES")
        return None
    method, facts, note = paths[0]
    value = sum(f.value for f in facts)
    if method != "P4":
        fl = _v(fs, "FinanceLeaseLiability", d)
        lease = [fl] if fl else [x for x in (_v(fs, "FinanceLeaseLiabilityCurrent", d),
                                             _v(fs, "FinanceLeaseLiabilityNoncurrent", d)) if x]
        if lease:
            value += sum(f.value for f in lease)
            facts = facts + lease
    return NV(value, [f.id for f in facts], [f.tag for f in facts], note, method)


def _ttm(fs: FactSet, a: Anchors, field_name: str) -> NV | None:
    fy = resolve_duration(fs, field_name, a.fy)
    if fy is None:
        return None
    if a.ytd and a.ytd_prior:
        yl = resolve_duration(fs, field_name, a.ytd)
        yp = resolve_duration(fs, field_name, a.ytd_prior)
        if yl is not None and yp is not None:
            note = fy.note or yl.note
            return NV(fy.value + yl.value - yp.value, fy.fact_ids + yl.fact_ids + yp.fact_ids,
                      fy.tags + yl.tags + yp.tags, note, "fy_plus_ytd_minus_prior_ytd")  # type: ignore[operator]
    return NV(fy.value, fy.fact_ids, fy.tags, "ttm_is_fy" if not fy.note else f"{fy.note};ttm_is_fy", "fy_only")


def _instants_at(fs: FactSet, d: date | None, annual: date | None) -> tuple[dict[str, NV], str | None]:
    out: dict[str, NV] = {}
    for f in INSTANT_TAGS:
        nv = resolve_instant(fs, f, d)
        if nv is None and annual is not None and annual != d:
            nv = resolve_instant(fs, f, annual)
            if nv is not None:
                nv.note = "from_annual_balance_sheet" if not nv.note else nv.note + ";from_annual_balance_sheet"
        if nv is not None:
            out[f] = nv
    debt = total_debt_at(fs, d)
    if debt is None and annual is not None and annual != d:
        debt = total_debt_at(fs, annual)
        if debt is not None:
            debt.note = "from_annual_balance_sheet" if not debt.note else debt.note + ";from_annual_balance_sheet"
    method = None
    if debt is not None:
        out["total_debt"] = debt
        method = debt.method
    return out, method


def normalize(facts, as_of: date) -> Normalized:
    fs = FactSet(facts, as_of)
    a = compute_anchors(fs, CORE_DURATION_TAGS)
    ttm = {f: nv for f in DURATION_TAGS if (nv := _ttm(fs, a, f)) is not None}
    fy = {f: nv for f in DURATION_TAGS if (nv := resolve_duration(fs, f, a.fy)) is not None}
    fyp = {f: nv for f in DURATION_TAGS if (nv := resolve_duration(fs, f, a.fy_prior)) is not None}
    fyp2 = {f: nv for f in DURATION_TAGS if (nv := resolve_duration(fs, f, a.fy_prior2)) is not None}
    bs, method = _instants_at(fs, a.bs_date, a.annual_bs_date)

    # Debt-free companies (decisions log D-004, D-017): no debt tag at all, or none at the balance-sheet dates
    if "total_debt" not in bs:
        tags = DEBT_TAGS + LEASE_TAGS + P6_LONG + P6_SHORT
        dates = [x for x in (a.bs_date, a.annual_bs_date) if x is not None]
        if not fs.has_any(tags):
            bs["total_debt"] = NV(0.0, [], [], "no_debt_reported", "none")
            method = "none"
        elif dates and not any(_v(fs, t, x) is not None for t in tags for x in dates):
            bs["total_debt"] = NV(0.0, [], [], "no_debt_tags_at_balance_sheet_date", "none")
            method = "none"
    debt0 = "total_debt" in bs and (bs["total_debt"].value or 0) == 0
    if "interest_expense" not in ttm and debt0:
        ttm["interest_expense"] = NV(0.0, [], [], "no_debt_reported")
    elif "interest_expense" not in ttm and "total_debt" in bs and "total_assets" in bs:
        ta = bs["total_assets"].value or 0
        if ta > 0 and (bs["total_debt"].value or 0) <= 0.005 * ta:
            ttm["interest_expense"] = NV(0.0, [], [], "interest_not_reported_negligible_debt")

    annual_bs = {}
    for p in (a.fy, a.fy_prior, a.fy_prior2):
        if p is not None:
            annual_bs[p], _ = _instants_at(fs, p[1], None)

    present = set(ttm) | set(bs)
    missing = [c for c in CORE_FIELDS if c not in present]
    used = set()
    for d in (ttm, fy, fyp, bs):
        for nv in d.values():
            used.update(nv.fact_ids)
    return Normalized(as_of, a, ttm, fy, fyp, fyp2, bs, annual_bs, missing, method, used)
