<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: pricing and tenor

## Base rate
The base rate is SOFR for as-of dates on or after 2018-04-03, otherwise the 3-month Treasury bill rate (DGS3MO), taking the last observation on or before the as-of date from FRED.

## Spread by final rating
| Final rating | Spread over base |
|---|---|
| 1-2 | 1.00% |
| 3-4 | 1.50% |
| 5-5 | 2.00% |
| 6-6 | 2.50% |
| 7-7 | 3.25% |
| 8-8 | 4.00% |
| 9-10 | Not priced; decline |

The reference spread used for the scorecard coverage figure is 2.00%.

## Tenor limits
| Final rating | Maximum tenor |
|---|---|
| 1-5 | 5 years |
| 6-8 | 3 years |
