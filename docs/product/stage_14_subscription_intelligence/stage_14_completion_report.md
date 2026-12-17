# Stage 14 — Subscription intelligence completion report

## Current status

**Stage 14 remains partially complete.** This continuation completes the supported multi-table import workflow and extends lifecycle features, churn labels, analytics and dashboard paths. It does not claim customer churn predictions or validated business performance unless a qualifying dataset is actually imported and evaluated.

## Substage status

| Substage | Status | Implementation and boundary |
|---|---|---|
| 14.0 Architecture assessment | Complete | `architecture_assessment.md`; subscription domain remains independent of commerce transactions. |
| 14.1 Domain model | Partial | Typed customer, plan, subscription, billing and lifecycle entities with validated identifiers, values and explicit relationships. Durable storage and full historical state reconstruction are absent. |
| 14.2 Ingestion | Complete for supported tables | Explicitly mapped CSV/XLSX import for customers, plans, subscriptions, billing, lifecycle events and revenue snapshots; duplicates, missing values, orphans, references, currency inconsistencies and row-level findings are surfaced. Upload state is session-only. |
| 14.3 Feature engineering | Complete for available data | Cutoff-aware subscription tenure/status/trial, renewals, payment failure/recovery, billing, plan changes, cancellation requests, reactivation, MRR and customer aggregates. Unknown history stays unknown. |
| 14.4 Churn intelligence | Partial | Customer and subscription level labels support concurrent subscriptions, effective ends, censoring, grace and successful payment recovery. A chronological model/baseline evaluation is implemented and reports unavailable when eligibility requirements fail. No predictive claims are made from the test fixtures. |
| 14.5 Segmentation and insights | Partial | Explainable operational segments are available. Learned clustering, stability validation and data-backed insight validation remain limited. |
| 14.6 KPIs and revenue | Partial | Currency-separated MRR/ARR, payment, renewal, trial conversion, churn, cohort retention and NRR are calculated where their required evidence exists; otherwise the dashboard reports unavailable. |
| 14.7 Profile integration | Partial | Separate subscription profile and app dispatch are implemented; subscription is not a commerce `IndustryProfile` choice and commerce contracts remain separate. |
| 14.8 Dashboard | Partial | Workspace includes import validation, overview, lifecycle, revenue, retention/cohort, churn/model status, segmentation and customer details. Analysis quality depends on source completeness. |
| 14.9 Tests | Complete for implemented scope | Focused tests cover domain, CSV/XLSX, multi-table relationships, features, customer churn, temporal model split, KPIs and Streamlit paths. Final run results are listed below. |
| 14.10 Documentation | Complete for implemented scope | Assessment, architecture decisions, domain/import, feature/churn/KPI, execution and completion reports. |
| 14.11 Verification | Pending final run | Current run results below supersede prior execution reports. |

## Contracts and limitations

- Related tables are imported with explicit source-to-canonical column mapping. Source file hashes, mappings, filenames, row accounting and validation findings are retained in manifests.
- Rejected records and relationship findings remain visible. Duplicate primary keys are rejected after the first instance; orphan rows are reported and not silently treated as valid relationships.
- Amounts are finite and nonnegative at import; currencies are explicit and never aggregated across codes.
- Current status is observed at import time. It cannot establish a historical status before that timestamp. Historical features need dated lifecycle evidence.
- Customer churn is positive only when all subscriptions at risk end in the horizon, follow-up covers the horizon plus grace, and no new subscription, recovery or reactivation prevents churn. A cancellation request alone is not an effective end.
- Involuntary attribution requires an explicit payment-failure termination reason. A successful payment during grace clears the candidate churn label.
- Model evaluation uses chronologically separated observation cutoffs, a class-weighted logistic regression and a prior-class baseline. It returns unavailable for insufficient rows, cutoffs or class representation. The UI does not turn rules into model scores.
- NRR requires two complete customer revenue snapshots in a currency. Missing snapshots are excluded and are not interpreted as zero. Cohort retention requires sufficiently mature follow-up.
- No durable subscription database, currency conversion, tax/refund reconciliation, CLV or externally validated predictive result is provided.

## Verification results

Final verification was run from the repository root with the existing `.venv`:

| Command | Result |
|---|---|
| `.venv\\Scripts\\ruff.exe check .` | All checks passed |
| `.venv\\Scripts\\python.exe -m pytest -p no:cacheprovider -q --ignore=tests/test_real_workbook.py` | **710 passed in 203.60s** |
| `$env:CBSI_REAL_WORKBOOK='data/raw/online_retail_II.xlsx'; .\\.venv\\Scripts\\python.exe -m pytest -q tests/test_real_workbook.py` | **6 passed in 183.89s** |
| `.venv\\Scripts\\python.exe -m pip check` | No broken requirements found |
| `.venv\\Scripts\\python.exe -m mypy --ignore-missing-imports src/cbsi/subscription` | Success: no issues found in 6 source files |

The focused subscription suite completed with **27 passed in 5.43s**. The real-workbook test output reported six passing tests. These checks verify the existing Retail regression; the standard suite includes the existing Generic E-commerce and dashboard regression tests.

The Online Retail II regression assertions remain the established baseline: 1,067,371 raw rows; 779,425 eligible rows; 5,878 customers; 36,969 invoices; monetary aggregate 17,374,804.268; quantity aggregate 10,513,952.0. The six real-workbook tests passed against these repository assertions.

No synthetic fixture is presented as real customer evidence. No staging, commit, reset, clean or stash operation was performed for this continuation. Original project datasets were not modified.
