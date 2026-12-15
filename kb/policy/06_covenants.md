<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: covenants

## Maximum total leverage
Applies to ratings 3-8. Level: pro forma leverage times 1.3, rounded up to the nearest 0.25x, capped at the group maximum plus 1.0x. If EBITDA is not positive the covenant cannot be set (exception COVENANT_NOT_SETTABLE).

## Minimum interest coverage
Applies to ratings 3-8. Level: pro forma coverage times 0.7, rounded down to the nearest 0.25x, with a floor of 1.5x.

## Minimum liquidity
Applies to ratings 6-8. Level: cash times 0.5, rounded down to the nearest $5,000,000.

## Reporting
All ratings: Quarterly financials within 60 days of quarter end; audited annual financials within 120 days of year end.

## Headroom
Covenant headroom below 20% is a policy exception (TIGHT_COVENANT_HEADROOM). Ratings 1-2 get reporting covenants only.
