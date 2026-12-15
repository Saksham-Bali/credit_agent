"""Synthetic fact builders for finance tests."""

from __future__ import annotations

from datetime import date

from app.schemas import Fact

_n = [0]


def F(tag, val, end, start=None, filed=None, form="10-K", accn=None) -> Fact:
    _n[0] += 1
    end_d = date.fromisoformat(end)
    st = date.fromisoformat(start) if start else None
    fd = date.fromisoformat(filed) if filed else end_d.replace(year=end_d.year + (1 if end_d.month > 10 else 0),
                                                              month=((end_d.month + 1) % 12) + 1, day=15)
    return Fact(id=f"F{_n[0]}", tag=tag, value=float(val), unit="USD", start=st, end=end_d, fy=None, fp=None,
                form=form, accn=accn or f"0000-{_n[0]:06d}", filed=fd)


def healthy_company(scale: float = 1.0) -> list[Fact]:
    """FY ends 2023-12-31 (10-K filed 2024-02-20), 9M YTD to 2024-09-30 (10-Q filed 2024-10-30)."""
    s = scale
    k23, _k22, q24 = "2024-02-20", "2023-02-20", "2024-10-30"
    out = []
    for tag, fy23, fy22, fy21, ytd24, ytd23 in [
        ("Revenues", 1000, 900, 850, 800, 700),
        ("OperatingIncomeLoss", 150, 130, 120, 125, 100),
        ("DepreciationDepletionAndAmortization", 50, 45, 40, 40, 36),
        ("InterestExpense", 20, 18, 17, 15, 15),
        ("NetIncomeLoss", 90, 80, 75, 75, 60),
        ("NetCashProvidedByUsedInOperatingActivities", 170, 150, 140, 130, 120),
        ("PaymentsToAcquirePropertyPlantAndEquipment", 60, 55, 50, 45, 40),
    ]:
        out += [
            F(tag, fy23 * s, "2023-12-31", "2023-01-01", k23),
            F(tag, fy22 * s, "2022-12-31", "2022-01-01", k23),
            F(tag, fy21 * s, "2021-12-31", "2021-01-01", k23),
            F(tag, ytd24 * s, "2024-09-30", "2024-01-01", q24, "10-Q"),
            F(tag, ytd23 * s, "2023-09-30", "2023-01-01", q24, "10-Q"),
        ]
    for tag, v24, v23 in [
        ("CashAndCashEquivalentsAtCarryingValue", 120, 100),
        ("AssetsCurrent", 400, 380),
        ("LiabilitiesCurrent", 250, 240),
        ("Assets", 1500, 1400),
        ("Liabilities", 800, 760),
        ("StockholdersEquity", 700, 640),
        ("RetainedEarningsAccumulatedDeficit", 500, 450),
        ("LongTermDebt", 300, 320),
    ]:
        out += [F(tag, v24 * s, "2024-09-30", None, q24, "10-Q"), F(tag, v23 * s, "2023-12-31", None, k23)]
    out.append(F("LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths", 30 * s, "2023-12-31", None, k23))
    return out
