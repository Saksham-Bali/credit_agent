<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: risk rating

## Scorecard factors
Each factor scores points; ranges include the lower bound and exclude the upper bound.
- **leverage_pf**: below 1 scores 0; 1 to below 2 scores 1; 2 to below 3 scores 2; 3 to below 4 scores 3; 4 to below 5 scores 4; 5 or above scores 5. Missing input scores 5.
- **coverage_ref**: below 1.5 scores 5; 1.5 to below 3 scores 4; 3 to below 5 scores 3; 5 to below 8 scores 2; 8 to below 12 scores 1; 12 or above scores 0. Missing input scores 5.
- **current_ratio**: below 0.8 scores 4; 0.8 to below 1 scores 3; 1 to below 1.5 scores 2; 1.5 to below 2 scores 1; 2 or above scores 0. Missing input scores 4.
- **fcf_to_debt**: below 0 scores 4; 0 to below 0.05 scores 3; 0.05 to below 0.15 scores 2; 0.15 to below 0.3 scores 1; 0.3 or above scores 0. Missing input scores 4.
- **ebitda_margin**: below 0.03 scores 4; 0.03 to below 0.08 scores 3; 0.08 to below 0.15 scores 2; 0.15 to below 0.25 scores 1; 0.25 or above scores 0. Missing input scores 4.
- **revenue_growth**: below -0.1 scores 3; -0.1 to below 0 scores 2; 0 to below 0.05 scores 1; 0.05 or above scores 0. Missing input scores 3.
- **altman_z2**: below 1.1 scores 4; 1.1 to below 2.6 scores 2; 2.6 or above scores 0. Missing input scores 4.
- **revenue_ttm**: below 2.5e+08 scores 3; 2.5e+08 to below 1e+09 scores 2; 1e+09 to below 1e+10 scores 1; 1e+10 or above scores 0. Missing input scores 3.

## Points to base rating
Ratings run from 1 (strongest) to 10 (weakest). 0-3 points: rating 1, 4-6 points: rating 2, 7-9 points: rating 3, 10-12 points: rating 4, 13-15 points: rating 5, 16-18 points: rating 6, 19-21 points: rating 7, 22-24 points: rating 8, 25-27 points: rating 9, 28-32 points: rating 10.
