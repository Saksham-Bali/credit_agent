<!-- Rendered from app/policy/policy.yaml version 2026-12-15; do not edit by hand. -->
# Northwind Bank credit policy: data standards and red flags

## Point in time
Only information filed or published on or before the as-of date may be used. Financial statements older than 450 days at the as-of date are stale and the case must be referred.

## Missing data
If a core financial field is missing the case is referred (MISSING_CORE_DATA). Figures are never taken from narrative text.

## Going concern
A going-concern red flag is raised when "substantial doubt" appears within 300 characters of "going concern" in the latest annual report. Confirmed substantial doubt (stated by the auditor or management as existing) is a hard decline; a risk factor saying doubt could arise is a hypothetical mention.

## Anomaly flags
Mandatory flags (must be investigated with evidence): going-concern keyword, negative EBITDA, debt maturing within twelve months above cash (maturity wall), missing core data. Advisory flags: leverage within 90% of the maximum, coverage within 10% of the minimum, current ratio below minimum, negative free cash flow, revenue decline worse than 10%, Altman Z'' below 1.1.
