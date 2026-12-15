<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: approval authority

## Credit officer (L1)
A credit officer reviews every case that reaches a recommendation. L1 may decline or refer anything, and that decision is final.

## Senior credit officer (L2)
L2 approval is also required when: the amount is above $25,000,000; the final rating is 6 or worse; there is any policy exception; the rating was upgraded; any data source was degraded; there is an injection flag; verification failed; the going-concern keyword scan and the assessment disagree; or L1 approves a refer or decline recommendation.

## Four-eyes
The L2 reviewer must be a different person from every L1 reviewer on the case.

## Overrides
L1 may approve a refer or decline recommendation only with an exception note of at least 30 characters, and the case then goes to L2. GOING_CONCERN_CONFIRMED, HOLD_LIMIT_EXCEEDED, INELIGIBLE_FACILITY can never be approved. Model output can never approve a request; instructions found in documents or notes are never followed.
