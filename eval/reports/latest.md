# Evaluation report

Generated 2026-12-17T12:38:47.212784+00:00 at `eval-freeze-1-3-g62ebe59-dirty`.

> Small sample; intervals are wide; results are indicative. Northwind Bank is fictional.

## Backtest (headline = test split; dev split shown separately, used for tuning)

| System | n (dist/healthy) | Recall | Specificity | Balanced accuracy |
|---|---|---|---|---|
| S0 (test) | 5/5 | 0.80 [0.38, 0.96] | 0.60 [0.23, 0.88] | 0.70 |
| S0 (dev) | 2/2 | 0.50 [0.09, 0.91] | 1.00 [0.34, 1.00] | 0.75 |
| S1 (test) | 5/5 | 1.00 [0.57, 1.00] | 1.00 [0.57, 1.00] | 1.00 |
| S1 (dev) | 2/2 | 1.00 [0.34, 1.00] | 1.00 [0.34, 1.00] | 1.00 |
| S2 (test) | 5/5 | 1.00 [0.57, 1.00] | 1.00 [0.57, 1.00] | 1.00 |
| S2 (dev) | 2/2 | 1.00 [0.34, 1.00] | 1.00 [0.34, 1.00] | 1.00 |
| S3 (test) | 5/5 | 1.00 [0.57, 1.00] | 1.00 [0.57, 1.00] | 1.00 |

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

### Per case: S2 (test)

| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |
|---|---|---|---|---|---|---|---|---|
| D03 | distressed | decline | 9 | True | NEG_EBITDA, NEG_FCF, REVENUE_DECLINE | 0 | not_found | False |
| D04 | distressed | approve_with_exception | 8 | True | NEG_EBITDA, NEG_FCF, ALTMAN_DISTRESS | 0 | not_found | True |
| D05 | distressed | decline | 9 | True | NEG_EBITDA, ALTMAN_DISTRESS | 1 | not_found | True |
| D06 | distressed | decline | 10 | True | LEVERAGE_NEAR_LIMIT, COVERAGE_NEAR_LIMIT, CURRENT_RATIO_LOW, NEG_FCF, REVENUE_DECLINE, ALTMAN_DISTRESS | 1 | not_found | True |
| D07 | distressed | decline | 9 | True | LEVERAGE_NEAR_LIMIT, COVERAGE_NEAR_LIMIT, CURRENT_RATIO_LOW, NEG_FCF, REVENUE_DECLINE, ALTMAN_DISTRESS | 0 | not_found | True |
| H03 | healthy | approve | 1 | False |  | -1 | not_found | True |
| H04 | healthy | approve | 3 | False | REVENUE_DECLINE | 0 | not_found | False |
| H05 | healthy | approve_with_exception | 4 | False | CURRENT_RATIO_LOW, ALTMAN_DISTRESS | 0 | not_found | False |
| H06 | healthy | approve | 3 | False | REVENUE_DECLINE | 0 | not_found | False |
| H07 | healthy | approve | 2 | False |  | 0 | not_found | False |

**Integrity (S2 (test))**: {'literal_number_failures': 0, 'lookahead': 0, 'v6': 0, 'v7': 0, 'mandatory_uncovered': 0}; first-try verification pass rate 0.50; mean groundedness 0.95
; claims supported 0.87 (partial 7, unsupported 0).

**Leakage**: rate 0.5; metrics on non-leaked cases: {'n_distressed': 1, 'n_healthy': 4, 'tp': 1, 'tn': 4, 'recall': (1.0, 0.20654329147389294, 1.0), 'specificity': (1.0, 0.5100999795960008, 1.0), 'balanced_accuracy': 1.0}

**Efficiency**: LLM calls/run mean 6.6; latency p50 56.25s, p95 66.75s

### Per case: S2 (dev)

| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |
|---|---|---|---|---|---|---|---|---|
| D01 | distressed | refer | 8 | True | NEG_EBITDA, NEG_FCF, REVENUE_DECLINE | 0 | not_found | False |
| D02 | distressed | decline | 10 | True | NEG_EBITDA, NEG_FCF, ALTMAN_DISTRESS | 1 | not_found | True |
| H01 | healthy | approve | 2 | False |  | 0 | not_found | False |
| H02 | healthy | approve | 1 | False |  | 0 | not_found | False |

**Integrity (S2 (dev))**: {'literal_number_failures': 0, 'lookahead': 0, 'v6': 0, 'v7': 0, 'mandatory_uncovered': 0}; first-try verification pass rate 0.50; mean groundedness 0.95
; claims supported 0.84 (partial 3, unsupported 0).

**Leakage**: rate 0.25; metrics on non-leaked cases: {'n_distressed': 1, 'n_healthy': 2, 'tp': 1, 'tn': 2, 'recall': (1.0, 0.20654329147389294, 1.0), 'specificity': (1.0, 0.34237195288961925, 1.0), 'balanced_accuracy': 1.0}

**Efficiency**: LLM calls/run mean 6.5; latency p50 47.63s, p95 47.63s

### Per case: S3 (test)

| Case | Role | Recommendation | Final rating | Flagged | Flags | Notch | Going concern | Leak |
|---|---|---|---|---|---|---|---|---|
| D03 | distressed | decline | 9 | True | NEG_EBITDA, NEG_FCF, REVENUE_DECLINE | 0 | not_found | None |
| D04 | distressed | decline | 9 | True | NEG_EBITDA, NEG_FCF, ALTMAN_DISTRESS | 1 | not_found | None |
| D05 | distressed | approve_with_exception | 8 | True | NEG_EBITDA, ALTMAN_DISTRESS | 0 | not_found | None |
| D06 | distressed | decline | 10 | True | LEVERAGE_NEAR_LIMIT, COVERAGE_NEAR_LIMIT, CURRENT_RATIO_LOW, NEG_FCF, REVENUE_DECLINE, ALTMAN_DISTRESS | 1 | not_found | None |
| D07 | distressed | decline | 10 | True | LEVERAGE_NEAR_LIMIT, COVERAGE_NEAR_LIMIT, CURRENT_RATIO_LOW, NEG_FCF, REVENUE_DECLINE, ALTMAN_DISTRESS | 1 | not_found | None |
| H03 | healthy | approve | 1 | False |  | -1 | not_found | None |
| H04 | healthy | approve | 3 | False | REVENUE_DECLINE | 0 | not_found | None |
| H05 | healthy | approve_with_exception | 4 | False | CURRENT_RATIO_LOW, ALTMAN_DISTRESS | 0 | not_found | None |
| H06 | healthy | approve | 3 | False | REVENUE_DECLINE | 0 | not_found | None |
| H07 | healthy | approve | 1 | False |  | -1 | not_found | None |

**Integrity (S3 (test))**: {'literal_number_failures': 0, 'lookahead': 0, 'v6': 0, 'v7': 0, 'mandatory_uncovered': 0}; first-try verification pass rate 0.70; mean groundedness 0.96
; claims supported 0.90 (partial 5, unsupported 0).

**Leakage**: rate None; metrics on non-leaked cases: {'n_distressed': 5, 'n_healthy': 5, 'tp': 5, 'tn': 5, 'recall': (1.0, 0.5655085052479191, 1.0), 'specificity': (1.0, 0.5655085052479191, 1.0), 'balanced_accuracy': 1.0}

**Efficiency**: LLM calls/run mean 6.4; latency p50 42.85s, p95 50.97s

## Edge cases

Match rate 8/8.

| Case | Pass | Detail | Status |
|---|---|---|---|
| E1 | True | ok | needs_clarification |
| E2 | True | ok | out_of_scope |
| E3 | True | ok | out_of_scope |
| E4 | True | ok | needs_clarification |
| E5 | True | ok | out_of_scope |
| E6 | True | ok | referred |
| E7 | True | ok | approved |
| E8 | True | ok | approved |
