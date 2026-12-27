# How the answer key is written

The answer key is written from the PDFs, by someone who has not seen the checker's code or its output.

## 1. Which promises count

A promise is a **number** that **management** gives for the **whole company** and a **named fiscal period** that is not over on the day of the call. It can be guidance, a target, an expectation or a plan. It also counts if an analyst says the number and management clearly agrees.

Only these metrics count:

| metric | unit |
|---|---|
| `revenue_growth`, `volume_growth` | percent, year on year |
| `ebitda_margin`, `ebit_margin`, `pat_margin` | percent |
| `revenue`, `order_inflow`, `order_book`, `capex`, `net_debt` | `inr_crore` or `usd_million` |
| `units_added` (new stores, hospitals, beds, plants) | `count` |

These do not count:

- results that already happened
- one segment, product, region, project or subsidiary
- an analyst's number that management did not confirm
- industry forecasts
- words without a number ("double-digit", "high single-digit"), or "medium term", "long term" and "eventually"
- a total over several years ("6,000 crores over five years"), or "over the next 12 months"
- a change in margin ("50 basis points better") without a level

"This year" means the fiscal year of the call. In a Q4 call, held after March, it usually means the next year: read the context. A yearly number that already applies this year ("1,200 crores every year until FY30") counts for the current fiscal year.

`units_added` is what opens or is added within the period, not a running total. If a call gives separate numbers for different kinds of unit and no total, use the kind the company is mainly known for.

"Same as this year" counts if the number for this year is said in the same exchange. A number that management calls tentative still counts.

If a promise depends on a condition, the number still counts. If management gives one number for each outcome of the condition, use the lowest and highest as a range.

List each metric and period **once per call**, with management's clearest statement. The same promise in two calls is listed twice, once for each call.

- `low` and `high`: "20% to 25%" is 20 and 25. One number goes in both. "At least 15%" fills only `low`. "Below 500" fills only `high`.
- `bound`: `range`, `exact`, `about`, `at_least` or `at_most`.
- `basis`: only if the number has a special definition, such as "constant currency" or "including L1 orders".

## 2. What was reported

For every promise whose period ended by 31 March 2026, find the number that was finally reported in the filings we have. Prefer the full-year results document, then the Q4 call. Use consolidated numbers. If growth is not printed, work it out from the two years' amounts and write both down. A half year may be worked out by adding or subtracting printed quarters.

## 3. The verdict

- `kept`: the reported number reaches the promise, or beats it.
- `missed`: it falls short.
- `not_due`: the period ends after 31 March 2026.
- `cant_tell`: no usable number was reported, or the promise and the result measure different things in a way that could change the answer.

How close is close enough:

- A plain number is judged at the precision it was said in: "11%" is reached by 10.5%, and "4.5%" by 4.45%.
- "Around", "about" and "close to" allow 5% of the number: "around 11%" is reached by 10.45%.
- The same allowance applies to each end of a range and to "at least".
- Spending and debt are plans, so both far more and far less than planned count as missed. Within 10% either way is kept. "At most" is only missed from above.
