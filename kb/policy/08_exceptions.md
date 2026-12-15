<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: exceptions

## Exceptions allowed only with L2 approval
- LEVERAGE_ABOVE_MAX: pro forma leverage above the group maximum, or not meaningful.
- COVERAGE_BELOW_MIN: pro forma coverage below the group minimum.
- CURRENT_RATIO_BELOW_MIN: current ratio below the group minimum. Seasonal working-capital businesses such as large retailers often run current ratios near one; an exception may be granted with borrowing-base or liquidity conditions.
- AMOUNT_ABOVE_REVENUE_LIMIT: facility amount above 15% of trailing revenue.
- TENOR_ABOVE_MAX: tenor above the limit for the rating.
- TIGHT_COVENANT_HEADROOM: covenant headroom below 20%.
- COVENANT_NOT_SETTABLE: EBITDA not positive, so a leverage covenant cannot be set.

## Hard declines (never approvable by exception)
HOLD_LIMIT_EXCEEDED (amount above $150,000,000), RATING_9_OR_WORSE, GOING_CONCERN_CONFIRMED, INELIGIBLE_FACILITY.
