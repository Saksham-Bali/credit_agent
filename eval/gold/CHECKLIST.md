# Gold financials checklist

Fill each `value` in `eval/gold/<case>.json` in **US dollars** (not millions) from the filing, and the `source` with the page/statement. TTM = latest fiscal year + current year-to-date - prior year-to-date. Then run `python -m eval.gold_check`.

## D01: BED BATH & BEYOND INC (as of 2022-04-24)

- 10-K: https://www.sec.gov/Archives/edgar/data/886158/000088615822000047/0000886158-22-000047-index.htm (fiscal year 2021-02-28 to 2022-02-26)
- TTM = latest fiscal year only (no usable 10-Q year-to-date)
- Balance sheet date: 2022-02-26

| Field | Where to look |
|---|---|
| revenue | Income statement: total revenue / net sales |
| operating_income | Income statement: operating income (if not shown: pre-tax income + interest expense) |
| d_and_a | Cash flow statement: depreciation and amortization |
| interest_expense | Income statement or notes: interest expense |
| total_debt | Balance sheet: short-term borrowings + current portion of long-term debt + long-term debt (+ finance lease liabilities; EXCLUDE operating lease liabilities) |
| cash | Balance sheet: cash and cash equivalents |
| current_assets | Balance sheet: total current assets |
| current_liabilities | Balance sheet: total current liabilities |
| total_assets | Balance sheet: total assets |
| cfo | Cash flow statement: net cash provided by operating activities |

## H01: WILLIAMS SONOMA INC (as of 2022-04-24)

- 10-K: https://www.sec.gov/Archives/edgar/data/719955/000162828022007494/0001628280-22-007494-index.htm (fiscal year 2021-02-01 to 2022-01-30)
- TTM = latest fiscal year only (no usable 10-Q year-to-date)
- Balance sheet date: 2022-01-30

| Field | Where to look |
|---|---|
| revenue | Income statement: total revenue / net sales |
| operating_income | Income statement: operating income (if not shown: pre-tax income + interest expense) |
| d_and_a | Cash flow statement: depreciation and amortization |
| interest_expense | Income statement or notes: interest expense |
| total_debt | Balance sheet: short-term borrowings + current portion of long-term debt + long-term debt (+ finance lease liabilities; EXCLUDE operating lease liabilities) |
| cash | Balance sheet: cash and cash equivalents |
| current_assets | Balance sheet: total current assets |
| current_liabilities | Balance sheet: total current liabilities |
| total_assets | Balance sheet: total assets |
| cfo | Cash flow statement: net cash provided by operating activities |

## D03: BIG LOTS INC (as of 2023-09-11)

- 10-K: https://www.sec.gov/Archives/edgar/data/768835/000076883523000033/0000768835-23-000033-index.htm (fiscal year 2022-01-30 to 2023-01-28)
- 10-Q: https://www.sec.gov/Archives/edgar/data/768835/000076883523000104/0000768835-23-000104-index.htm (year-to-date 2023-01-29 to 2023-07-29, prior year-to-date 2022-01-30 to 2022-07-30)
- Balance sheet date: 2023-07-29

| Field | Where to look |
|---|---|
| revenue | Income statement: total revenue / net sales |
| operating_income | Income statement: operating income (if not shown: pre-tax income + interest expense) |
| d_and_a | Cash flow statement: depreciation and amortization |
| interest_expense | Income statement or notes: interest expense |
| total_debt | Balance sheet: short-term borrowings + current portion of long-term debt + long-term debt (+ finance lease liabilities; EXCLUDE operating lease liabilities) |
| cash | Balance sheet: cash and cash equivalents |
| current_assets | Balance sheet: total current assets |
| current_liabilities | Balance sheet: total current liabilities |
| total_assets | Balance sheet: total assets |
| cfo | Cash flow statement: net cash provided by operating activities |

## H03: Ollie's Bargain Outlet Holdings, Inc. (as of 2023-09-11)

- 10-K: https://www.sec.gov/Archives/edgar/data/1639300/000114036123013669/0001140361-23-013669-index.htm (fiscal year 2022-01-30 to 2023-01-28)
- 10-Q: https://www.sec.gov/Archives/edgar/data/1639300/000114036123042063/0001140361-23-042063-index.htm (year-to-date 2023-01-29 to 2023-07-29, prior year-to-date 2022-01-30 to 2022-07-30)
- Balance sheet date: 2023-07-29

| Field | Where to look |
|---|---|
| revenue | Income statement: total revenue / net sales |
| operating_income | Income statement: operating income (if not shown: pre-tax income + interest expense) |
| d_and_a | Cash flow statement: depreciation and amortization |
| interest_expense | Income statement or notes: interest expense |
| total_debt | Balance sheet: short-term borrowings + current portion of long-term debt + long-term debt (+ finance lease liabilities; EXCLUDE operating lease liabilities) |
| cash | Balance sheet: cash and cash equivalents |
| current_assets | Balance sheet: total current assets |
| current_liabilities | Balance sheet: total current liabilities |
| total_assets | Balance sheet: total assets |
| cfo | Cash flow statement: net cash provided by operating activities |
