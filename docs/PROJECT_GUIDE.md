# Chart of Accounts Reclassify & Reconstruction Toolkit | Design and code walkthrough

[Project overview and quick start](../README.md) · [Contributing](../CONTRIBUTING.md) · [Security and private data](../SECURITY.md)

## Business problem

Plan a company chart redesign for SaaS, goods or service businesses. Make reclassification explicit, preserve opening and ending balances through verified account bridges, and track the authorized movement and readback.

## System design

```mermaid
flowchart TD
  A["Opening TB + complete GL + closing TB"] --> B["Full account tie-out"]
  C["Target chart / explicit mapping rules"] --> D["Hierarchy and movement planner"]
  B --> D
  D --> E["JE preview"]
  D --> F["Native bulk-reclass candidate"]
  D --> G["Held exceptions"]
  E --> H["Review / approve"]
  F --> H
  H --> I["Approved-only worksheets"]
  I --> J["Simulated or normalized observed export"]
  J --> K["Chart + GL + execution + TB reconciliation"]
  G --> K
```

The diagram shows implemented local data flows, not a claim that all external actions are connected. No vendor connection, automatic account creation/retirement or journal posting. QuickBooks references inform review eligibility; all execution and readback demos are simulated.

## Code map

| File or directory | Responsibility |
| --- | --- |
| [reconstruction.py](../reconstruction.py) | Full chart and trial balance validation, split mappings, native candidate eligibility, exact statement controls, plan, simulation and observed reconciliation. |
| [controls.py](../controls.py) | Strict CSV parsing, identifiers, exact integer cents, fingerprints and atomic output directories. |
| [generate_demo.py](../generate_demo.py) | Three business-model scaffolds and independently generated fictional exercises. |
| [tests/test_reconstruction.py](../tests/test_reconstruction.py) | End-to-end and adversarial controls for hierarchy, approvals, reclassification and readback. |

## Design decisions

| Decision | Reason |
| --- | --- |
| Opening plus activity before mapping | A balanced final TB does not prove all source rows were captured; require reconciliation by account. |
| One route per logical movement | Keep vendor bulk-reclass candidates and JE previews separate; held rows cannot use JE as a bypass. |
| Control gross-profit presentation explicitly | An expense-to-COGS movement may change gross profit, but total costs, net income and balance-sheet group totals stay intact. |
| Approval fingerprint and observed identity | Only approved actions enter execution previews; reconcile exact normalized observed records and statement totals, not just net balance. |

## How to validate

Follow the [reproducible quick start](../README.md) with generated fictional data, then run:

```bash
python -m unittest discover -s tests -v
```

Verified behavior includes:

- SaaS, goods and services independently run; planned, approved, held, rejected and pending cases.
- Locked-period and protected-account handling; exact-cent split allocation and reversal signs.
- Wrong evidence or duplicated logical IDs fail reconciliation even when monetary balances agree.

Use the repository's test workflow to reproduce results; the first private GitHub workflow completed successfully; consult the Actions tab for current status. No fixed financial samples, company data, secrets, private output or certifications are included.

## Next milestones

- Validate a customer-owned vendor export and independently verified logical ID crosswalk.
- Test native reclassification and journal readback in an authorized sandbox with company policy and reviewer approval.

Feedback on correctness, data contracts and clearer documentation is welcome. Do not share confidential data in public issues or pull requests.
