# Public-filing control validation

**Scope:** Independently reproducible statement-level spot checks against public reported financial facts, separate from fictional end-to-end workflow tests. No issuer ledger, transaction data, credentials or financial amounts are included in this repository.

Source: [Cloudflare, Inc., Form 10-Q, accession 0001477333-26-000061](https://www.sec.gov/Archives/edgar/data/1477333/000147733326000061/cloud-20260930.htm), [EDGAR filing index](https://www.sec.gov/Archives/edgar/data/1477333/000147733326000061/0001477333-26-000061-index.htm). Read Part I, Item 1, unaudited condensed consolidated balance sheets and statements of operations, and Item 2 percentage-of-revenue presentation. The reporting basis is U.S. GAAP and the statements are consolidated. The source tables present monetary facts in thousands of USD, with separate per-share and equity-share disclosures not used in these checks.

Period discipline: the four P&L columns cover the three and nine months ended September 30, 2026 and 2025, respectively. Balance-sheet columns are ending instants September 30, 2026 and December 31, 2025. These are **not monthly GL flows or monthly trial balances**. No quarterly flows were divided into months, and no artificial journals or control extracts were created.

## Results

An independent local calculation, using manually transcribed published line items and separately reported subtotals/totals, ran **52/52 assertions successfully** across this project pair:

- 32 P&L assertions: four columns, each checking expense component summation, gross profit, operating result, non-operating result, pretax result, net result, published whole-percent gross margin, and the chart toolkit's operating-level statement aggregation.
- 14 balance-sheet assertions: two ending dates, each checking current assets, assets, current liabilities, liabilities, equity, the accounting equation and the chart toolkit's aggregate balance-sheet control.
- Six direct KPI helper assertions: matching-quarter complete metric and statement-identity check, reported rounded gross margin, net margin and current ratio (independently calculated), and two deliberately altered total rejection cases.

The 52 checks include the direct code-helper checks above, not 52 independent records or live vendor transactions. Source values and amounts produced by calculations remain private. This is not an audit or a SaaS benchmarking dataset, and it does not imply any affiliation or real-company deployment.

## Reproduce locally

1. Open the linked filing. Manually transcribe the financial statement line items and their separately reported subtotals into an untracked local worksheet. Respect signs, column periods and the source units. Include total current assets, total assets, total current liabilities, total liabilities, stockholders' equity and total liabilities and equity. Never include monetary facts in a shared source archive.
2. On each P&L column, independently sum sales and marketing, research and development, general and administrative, and restructuring expenses; compare to reported total operating expenses. Subtract reported cost of revenue from revenue and compare to gross profit; subtract total operating expenses and compare to operating income/loss. Compute interest income less interest expense plus signed other non-operating result; compare to the disclosed net non-operating total. Add to operating result, compare pretax result, subtract income tax provision and compare net result. Compute gross margin and compare to the filing's whole-percent presentation.
3. On each balance-sheet column, sum non-overlapping current components and add noncurrent components. Compare to published subtotals and totals. Sum equity components, including signed accumulated deficit and other comprehensive income/loss; compare to reported equity. Confirm total assets equal liabilities plus equity.
4. For code-helper arithmetic, convert monetary facts from the source thousands-of-USD units to integer cents before using the model. Run the helper checks described below directly, without attempting to load any quarterly flows into the monthly dashboard.
5. Separately run the documented fictional install smoke and unit tests. A successful public-filing spot check does not replace independent customer source exports, controls or review evidence.

## Chart reconstruction interpretation

The direct `reconstruction.statements` helper checks used aggregate published statement inputs, **not an actual GL or opening/closing trial balance**. For each P&L column, assign signed negative revenue, natural positive cost of revenue and each operating-expense line to the REVENUE, COGS and OPEX chart categories. Verify helper gross profit, operating expenses and the operating-only result against the report. The simplified toolkit calls its result net income under its six-type chart schema; in this spot check it represents only the operating result, not the issuer's GAAP net income, because tax and non-operating presentation are outside that simple operating mapping. For each balance-sheet instant, check reported assets, liabilities and equity as separate aggregate categories using the helper; the issuer's published total equity already includes earnings, so do not add the P&L again.

The filing gives relevant SaaS/cloud accounting examples: deferred revenue and contract assets (ASC 606), contract-acquisition cost deferrals (ASC 340-40), right-of-use assets and lease obligations (ASC 842), stock-based compensation (ASC 718), and infrastructure cost versus R&D/marketing/G&A functional expenses. These are subjects for classification review; the demo is not a rule engine for any of these accounting topics. The SEC statement publication cannot establish company-specific chart hierarchy, all GL lines, independent opening and closing trial balance exports, journal or bulk-review approvals, or observed post-change transaction IDs. Those are mandatory toolkit gates and remain untested on real ledger data.
