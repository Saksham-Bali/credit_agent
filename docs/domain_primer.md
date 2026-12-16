# Domain primer: commercial credit in one page

**What the bank is deciding.** A company asks for a loan, here a *revolving credit facility* (a credit line it can
draw and repay) or a *term loan*, for an amount and a *tenor* (how many years). The bank asks two questions: will the
company be able to pay interest and repay, and if something goes wrong, how badly? The answer is a *risk rating*, a
*recommendation*, a price and a set of protective terms.

**The core numbers.**

- **EBITDA** = operating income + depreciation and amortisation: a rough measure of cash earnings before financing
  and tax. Measured over the *trailing twelve months (TTM)*: the latest fiscal year, plus this year to date, minus the
  same period last year.
- **Leverage** = total debt / EBITDA: how many years of earnings the debt represents. 2x is comfortable for most
  companies; above 4x is aggressive. *Pro forma* means "as if the new loan were already drawn".
- **Interest coverage** = EBITDA / interest expense: how many times earnings cover interest. Below 1.5x is dangerous.
- **Current ratio** = current assets / current liabilities: short-term liquidity. Large retailers often run near
  1.0 because suppliers finance their inventory.
- **Free cash flow** = operating cash flow - capital expenditure: cash left to repay debt.
- **Debt maturities**: when principal is due. A *maturity wall* is debt due within a year that exceeds cash on hand.
- **Altman Z''**: a classic distress score combining working capital, retained earnings, operating income and
  equity relative to assets and liabilities. Below 1.10 signals distress. It can be fooled: years of share buybacks
  can leave retained earnings high (as with Bed Bath & Beyond before its bankruptcy).

**Red flags.** A *going-concern* warning, where the auditor or management states there is "substantial doubt" the
company can continue for the next year, is the strongest public distress signal. Others are negative EBITDA, cash
burn, falling revenue and covenant breaches.

**Turning analysis into a decision.**

- **Rating**: a 1-10 scale (1 strongest). Here a scorecard of eight factors gives the base rating, and an analyst
  may adjust it by one notch with evidence.
- **Policy limits**: maximum leverage, minimum coverage and minimum current ratio, stricter for cyclical industries
  (retail, energy, airlines) than for stable ones (food, pharma, utilities).
- **Recommendation**: approve, approve with conditions, approve with exception (a limit is breached but may be
  justified), refer (needs a committee), or decline.
- **Pricing**: a floating *base rate* (SOFR, the US overnight benchmark) plus a *spread* that rises with risk.
- **Covenants**: promises in the loan agreement, for example "leverage will stay below 3.0x", tested quarterly.
  *Headroom* is the gap between today's figure and the limit; too little headroom means an early default trigger.

**Who approves.** A credit officer (L1) reviews every case. A senior officer (L2) must also approve large amounts,
weaker ratings, exceptions, upgrades, or anything unusual, and must be a different person (*four-eyes*).

**Where the data comes from.** US public companies file annual (10-K) and quarterly (10-Q) reports with the SEC,
including machine-readable XBRL financial data, and file an 8-K report within days of a bankruptcy (Item 1.03). That
makes it possible to test the system against what actually happened, using only information available at the time.
