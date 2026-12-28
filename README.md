# Chart of Accounts Reclassify and Reconstruction Toolkit

**Verification:** 26/26 local automated tests passed; the initial private GitHub Actions workflow completed successfully. Check Actions for the current workflow status.

[Design & code walkthrough](docs/PROJECT_GUIDE.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) · [Public-filing validation](docs/PUBLIC_VALIDATION.md)

Plan a chart-of-accounts redesign while protecting the integrity of the underlying books. This local Python toolkit reconciles the complete opening trial balance and journal population to the closing trial balance, applies documented account mappings, tracks human review, separates journal-entry versus bulk-reclassification candidates, and verifies a simulated after-state against the approved target.

**Preview and reconciliation only. No system connection, live posting, vendor-file import, financial advice or CPA approval. No financial amounts or generated reports are checked into the repository.**

## Install and start (release candidate 1.0.0)

Supported Python: **3.11–3.12**; no runtime third-party dependencies. Install the wheel from an approved release archive, or build one from the source as described in [developer release and backup notes](docs/DEVELOPER.md). No package has been published to a registry.

Create an isolated virtual environment, activate it (PowerShell: ` .venv\Scripts\Activate.ps1`; macOS/Linux: `source .venv/bin/activate`), then install the local artifact:

```bash
python -m venv .venv
# Activate the environment before the next commands.
python -m pip install --no-index --no-deps /path/to/chart_of_accounts_reconstruction-1.0.0-py3-none-any.whl
coa-reconstruct --version
coa-reconstruct --help
```

Run from a separate **private** working directory, not the source checkout:

```bash
coa-demo --preset SAAS --profile QBO --out run-data
coa-reconstruct plan --data run-data --out run-plan
coa-reconstruct simulate --data run-data --decisions run-data/decisions.csv --out run-simulated
coa-reconstruct reconcile --data run-data --decisions run-data/decisions.csv --observed run-simulated --out run-reconciled
```

The generated input CSV and JSON files are complete local schema examples. Start real work from independent before/after exports, normalize them using the documented contract, review actual account/vendor mappings, and retain evidence. This package has no native posting or import adapter.

Existing direct-script commands below also work from a source checkout.

## What it does

- Start with an existing and proposed account hierarchy, including account codes, names, parent accounts, financial-statement types and protected-account flags.
- Confirm every posting account, including zero-balance and proposed accounts, is included in both trial balances. Tie opening + transaction-level GL activity to closing for every account.
- Map exact source account and classification to one target or a controlled split. Equal-group movements stay within the same financial-statement category; an expense-to-cost-of-revenue change must explicitly identify its presentation effect. Allocate splits in integer cents with deterministic remainder handling.
- Route each matched line to a conservative native-bulk candidate, a balanced journal-entry preview, or a held exception. Preserve source transaction identifiers and evidence references.
- Generate target balances and statements under all non-held mappings and separately under approved actions only. Compare assets, liabilities, equity, revenue, total costs, net income and balance-sheet control; isolate intentional gross-profit/COGS presentation changes.
- Reproduce the approved reconstruction in a synthetic ledger and then independently check the observed chart, all lines, trial balance, execution evidence and statement totals against the approved target.

## Run locally

Python 3.11–3.12; standard library only. Commands below run from the repository root and use fresh local directories. Generated data is fictional and excluded from Git. Choose one of three generic chart scaffolds:

| Preset | Optional planning scaffold |
|---|---|
| SAAS | Subscription and usage revenue, deferred subscription revenue, hosting, support/delivery software, R&D, sales and G&A |
| GOODS | Product and shipping revenue, protected inventory/clearing, product cost, freight and fulfillment |
| SERVICES | Service and project revenue, protected unbilled project balances, customer deposits, direct labor, contractors, materials and overhead |

These are configurable starting examples, not a determination of whether an actual cost belongs in COGS, revenue or another group.

### 1. Generate local inputs

```bash
python generate_demo.py --preset SAAS --profile QBO --out run-data
```

Replace `SAAS` with `GOODS` or `SERVICES` for a different scaffold. Profiles are `QBO`, `QBD` or `GENERIC`. An optional `--seed` reproduces an invented dataset locally; no fixed transaction amounts are embedded in the public repository.

### 2. Plan the reconstruction

```bash
python reconstruction.py plan --data run-data --out run-plan
```

In Excel or Sheets, review `run-plan/chart_plan.csv` for new/existing accounts, their hierarchical relationships and requested retirement, and `target_hierarchy.csv` for rollups. Adjust the **local** original input files (not generated reports) to document your intended mappings, confirm classifications, and repeat the plan in a new output folder.

Review `account_bridge.csv`, `mapping_review.csv`, `action_tracker.csv`, both route queues, `statement_bridge.csv` and `exception_audit.csv`. All eligible movements are pending at first. Held, unmatched and residual items require attention; they are not automatically corrected.

### 3. Review and approve

The local demo generates a fictional decision file to exercise approved, pending, rejected and held scenarios.

```bash
python reconstruction.py plan --data run-data --decisions run-data/decisions.csv --out run-approved
```

For a manual exercise instead, copy the generated `decision_template.csv` to a new local file. Keep the action ID and fingerprint; record approved or rejected, reviewer identifier, date and note. Leave held and undecided rows blank. Regenerate and re-review if inputs change; decisions bind to the exact source/configuration and allocations through SHA-256. A fingerprint is a consistency control, not authentication or actual approval.

The full queues retain pending and rejected lines for transparency. The **approved-only** previews are separate. These are inspection worksheets, not execution instructions or native import files.

### 4. Simulate the approved movements

```bash
python reconstruction.py simulate --data run-data --decisions run-data/decisions.csv --out run-simulated
```

The simulation retains all original source rows. A bulk preview changes the account on an approved logical source line; a JE preview adds a separate, balanced set of logical journal lines. It never transfers data or applies changes to accounting software. Pending, rejected and held actions stay unchanged.

### 5. Reconcile the after-state

```bash
python reconstruction.py reconcile --data run-data --decisions run-data/decisions.csv --observed run-simulated --out run-reconciled
```

Compare the observed account-level and statement-level reconciliations and the exception audit. Even if totals balance, wrong/duplicated action IDs, changed evidence, missing or extra logical GL lines, wrong chart hierarchy or wrong account movements are not a successful reconciliation.

The normalized observed interface requires **after_accounts.csv**, **after_gl.csv**, **after_closing.csv** and **execution.csv** in the defined schemas. A real export would need an independent, verified crosswalk from vendor-generated transaction/action IDs, line IDs and supporting evidence to the stable logical identifiers in the plan. The simulation's `SIM-` IDs are *not* QuickBooks IDs; no direct CSV import/export compatibility, API integration or vendor behavior is claimed. Validate a separate authorized adapter before using real exports.

Exit code 0 indicates success in the requested preview/reconciliation stage, 1 indicates a structurally valid observed export with reconciliation differences, and 2 indicates invalid/unsafe inputs or I/O failure. New output directories only; original input data is not overwritten.

## Finance review worksheets

| File | Purpose |
|---|---|
| chart_plan.csv, target_chart.csv, target_hierarchy.csv | Proposed/existing accounts, desired normalized chart and category hierarchy rollups |
| mapping_review.csv | Each matched source, split allocation weight, target, rationale, status and evidence |
| action_tracker.csv | One logical movement per source line, route, status, fingerprint and reviewer fields |
| account_bridge.csv | Opening, activity, closing, all eligible target, approved-only target and residuals |
| all_eligible_target.csv, approved_target.csv | Full target trial balances for scenario review vs approved scope |
| statement_bridge.csv | Original vs approved statement totals for closing TB and period activity; gross-profit effect |
| je_review_queue.csv, bulk_review_queue.csv | Full candidate worksheets; review statuses remain visible |
| approved_je_preview.csv, approved_bulk_preview.csv | Only approved action rows, identified by source and fingerprint |
| decision_template.csv, exception_audit.csv | Independent review input and explicit held/unmapped/opening/retirement exceptions |
| after_accounts.csv, after_gl.csv, after_closing.csv, execution.csv | Simulation-only observed chart, ledger, trial and action evidence |
| account_reconciliation.csv, statement_reconciliation.csv | Approved expected vs normalized observed accounts and statements |

Inputs represent debit-less-credit signed balances; presentation helpers show natural financial-statement categories. Any eligible but undecided movement remains out of approved targets. A zero-balance retirement request is **not** sufficient to deactivate or merge an account: check remaining source records, historic opening balances, related items, tax treatment and vendor-specific dependencies. Outstanding opening balance is held as an exception rather than silently rewritten.

## Input schema and configurable mappings

Each generated input CSV has the exact headers expected by the tool. Account codes are stable identifiers, not row numbers; proposed posting accounts must be present at zero in the source snapshots. Nonposting hierarchy headers never hold balance/activity; their rollups are computed.

- `config.json`: start/end review dates, locked-through date (inclusive), profile, preset identifier.
- `accounts.csv`: code, name, type (ASSET/LIABILITY/EQUITY/REVENUE/COGS/OPEX), parent, postable flag, phase (EXISTING/PROPOSED), retire flag, restriction (NONE/BANK/AR/AP/INVENTORY/PAYROLL/TAX/FIXED_ASSET/INTERCOMPANY).
- `opening.csv`, `closing.csv`: code and signed net for **all** posting accounts; these must be independent normalized extracts in a real review. The generator derives the fictional closing snapshot solely to demonstrate the checks.
- `gl.csv`: line ID, journal ID, date, code, classification, debit, credit, transaction type, item/linked/subledger/payment-account flags and evidence reference. All journal groups must balance.
- `mappings.csv`: mapping ID, source account, exact classification key, target, positive allocation weight in basis points, route (AUTO/JE/BULK), intent (SAME_GROUP/COGS_PRESENTATION) and reason. Each source-account/classification split totals 10,000 basis points. Mappings to protected targets are held; incompatible statement groups are rejected.
- Optional decisions: action ID, fingerprint, decision, reviewer, date, note.

Edit the chart or rules to match an independently approved generic business classification framework. No real employer/client chart or financial record is included.

## Native bulk eligibility vs journal previews

The planner is intentionally more conservative than accounting software. **BULK** marks a candidate to validate against the actual edition, original transaction and permissions; it is never a promise of eligibility. Only single-target, non-item, unlinked expense/check/card-charge logical lines qualify in QBO/QBD profiles. Journal-entry and generic movements route through the JE review queue. Locked periods, protected accounts and subledger/linked/item/payroll/inventory restrictions are held instead of bypassing them through a journal. Split allocations route to JE only where the original account and transaction are otherwise safe. An explicit requested BULK route that cannot pass the candidate gate is held, not silently converted.

Reference documentation (US):

- [Intuit: Reclassify or move multiple transactions (QBO Advanced / Accountant Suite)](https://quickbooks.intuit.com/learn-support/en-us/help-article/reclassify-transactions/reclassify-move-multiple-transactions/L249lPKyg_US_en_US). The official guide describes reassignment and limits on payment accounts, inventory, item-based sales/expense records and payroll. It also discusses customer/vendor assignment for A/R or A/P. This toolkit does not attempt those more complex changes.
- [Intuit: Accountant tools, reclassify transactions in QuickBooks Desktop](https://quickbooks.intuit.com/learn-support/en-us/help-article/reclassify-transactions/accountant-tools-reclassify-clients-transactions/L5ZJQODLR_US_en_US). The guide excludes A/R/A/P and linked transactions.
- [Intuit: Create a journal entry in QuickBooks Desktop](https://quickbooks.intuit.com/learn-support/en-us/help-article/journal-entries/create-journal-entry-quickbooks-desktop-windows/L3UuQaxmb_US_en_US). Journal changes require appropriate accounting judgment and authorization; previews here never post.

These references inform conservative review rules, not an implemented integration. Other accounting products can use the generic review contract after independent validation; no unsupported product eligibility is inferred.

## Verification and safety

```bash
python -m unittest discover -s tests -v
```

Automated checks cover complete trial populations, per-account roll-forward, signed reversals, split rounding, hierarchy, duplicate IDs, stale approvals, explicit COGS intent, locked/protected holds, approved-only queues, balanced-but-wrong observed exports and full CLI workflow without source mutation. All monetary values in tests originate in locally generated fictional inputs or are technical integer-cent invariants, not fixed sample transaction figures. CSV text cells that begin with formula characters are escaped; signed numeric fields remain numeric.

The project does not support actual posting, account merges or deactivation, closed-period reopening, subledger conversion, foreign currencies, tax, dimensions or multi-entity accounting; it cannot authenticate reviewer identities or verify external evidence. Work with exports and authorized internal review in a proper test environment. Never commit actual accounting data or generated financial reports to a public repository.

Version 1.0.0 · Python · Local review and simulation
