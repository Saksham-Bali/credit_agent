<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: scope and eligibility

## Eligible borrowers
Borrowers must be US SEC registrants that file annual reports on Form 10-K with us-gaap XBRL data, and must have filed a 10-K within 3 years before the as-of date. Companies that only file 20-F or 40-F reports are out of scope.

## Excluded industries
Borrowers with SIC codes in the ranges 6000-6799, 9100-9999 (finance, insurance, real estate, public administration and nonclassifiable) are out of scope.

## Eligible facilities
Facility types: revolving_credit_facility, term_loan. Currency: USD only. Tenor from 1 to 5 years; if no tenor is requested, 3 years is assumed and noted. Amount from $5,000,000 up to the hold limit of $150,000,000.
