<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: financial standards

## Sector groups and thresholds
| Group | SIC ranges | Max pro forma leverage | Min pro forma interest coverage | Min current ratio |
|---|---|---|---|---|
| S (stable) | 2000-2099, 2830-2836, 4900-4999, 8000-8099 | 4.0x | 3.0x | 0.8 |
| C (cyclical) | 1000-1099, 1300-1399, 1500-1799, 4200-4299, 4500-4599, 5200-5999, 7000-7099, 7900-7999 | 3.0x | 5.0x | 1.1 |
| G (general) | all other eligible codes | 3.5x | 4.0x | 1.0 |

## Boundary rule
A value exactly at a limit passes: at most the maximum, at least the minimum.

## Leverage and coverage definitions
Pro forma leverage is total debt plus the new facility divided by trailing twelve month EBITDA. Leverage is not meaningful when EBITDA is zero or negative, and is then treated as above the maximum. Pro forma interest coverage is EBITDA divided by interest expense plus interest on the new facility at the all-in rate.
