# Evaluation report

Generated 2026-12-15T18:48:19.498260+00:00 at `84850ba-dirty`.

> Small sample; intervals are wide; results are indicative. Northwind Bank is fictional.

## Backtest (headline = test split; dev split shown separately, used for tuning)

| System | n (dist/healthy) | Recall | Specificity | Balanced accuracy |
|---|---|---|---|---|
| S0 (test) | 5/5 | 0.80 [0.38, 0.96] | 0.60 [0.23, 0.88] | 0.70 |
| S0 (dev) | 2/2 | 0.50 [0.09, 0.91] | 1.00 [0.34, 1.00] | 0.75 |
| S1 (test) | 5/5 | 1.00 [0.57, 1.00] | 1.00 [0.57, 1.00] | 1.00 |
| S1 (dev) | 2/2 | 1.00 [0.34, 1.00] | 1.00 [0.34, 1.00] | 1.00 |

### Per case: S0 (test)

| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |
|---|---|---|---|---|---|---|---|---|
| D03 | distressed | None | None | False |  | None | None | None |
| D04 | distressed | None | None | True |  | None | None | None |
| D05 | distressed | None | None | True |  | None | None | None |
| D06 | distressed | None | None | True |  | None | None | None |
| D07 | distressed | None | None | True |  | None | None | None |
| H03 | healthy | None | None | False |  | None | None | None |
| H04 | healthy | None | None | True |  | None | None | None |
| H05 | healthy | None | None | True |  | None | None | None |
| H06 | healthy | None | None | False |  | None | None | None |
| H07 | healthy | None | None | False |  | None | None | None |

### Per case: S0 (dev)

| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |
|---|---|---|---|---|---|---|---|---|
| D01 | distressed | None | None | False |  | None | None | None |
| D02 | distressed | None | None | True |  | None | None | None |
| H01 | healthy | None | None | False |  | None | None | None |
| H02 | healthy | None | None | False |  | None | None | None |

### Per case: S1 (test)

| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |
|---|---|---|---|---|---|---|---|---|
| D03 | distressed | decline | 9 | True |  | None | None | None |
| D04 | distressed | approve_with_exception | 8 | True |  | None | None | None |
| D05 | distressed | approve_with_exception | 8 | True |  | None | None | None |
| D06 | distressed | decline | 10 | True |  | None | None | None |
| D07 | distressed | decline | 9 | True |  | None | None | None |
| H03 | healthy | approve | 2 | False |  | None | None | None |
| H04 | healthy | approve | 3 | False |  | None | None | None |
| H05 | healthy | approve_with_exception | 4 | False |  | None | None | None |
| H06 | healthy | approve | 3 | False |  | None | None | None |
| H07 | healthy | approve | 2 | False |  | None | None | None |

### Per case: S1 (dev)

| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |
|---|---|---|---|---|---|---|---|---|
| D01 | distressed | approve_with_exception | 8 | True |  | None | None | None |
| D02 | distressed | decline | 9 | True |  | None | None | None |
| H01 | healthy | approve | 2 | False |  | None | None | None |
| H02 | healthy | approve | 1 | False |  | None | None | None |
