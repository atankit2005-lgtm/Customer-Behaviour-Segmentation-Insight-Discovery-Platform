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
| 14.11 Verification | Partial | Focused, standard, lint, typing, dependency and diff checks passed for Correction Cycle 2; real-workbook regression not rerun. |

## Contracts and limitations

- Related tables are imported with explicit source-to-canonical column mapping. Source file hashes, mappings, filenames, row accounting and validation findings are retained in manifests.
- Rejected records and relationship findings remain visible. Duplicate primary keys are rejected after the first instance; orphan rows are reported and not silently treated as valid relationships.
- Amounts are finite and nonnegative at import; currencies are explicit and never aggregated across codes.
- Current status is observed at import time. It cannot establish a historical status before that timestamp. Historical features need dated lifecycle evidence.
- `active`, `pending_cancellation` and `reactivated` are paid-risk proxies; billability is not independently verified.
- Customer churn is positive only when all subscriptions at risk end in the horizon, follow-up covers the horizon plus grace, and no eligible paid-risk subscription remains at the endpoint. New trial/paused/terminal subscriptions do not independently prevent churn. An unresolved new subscription can censor the label. A cancellation request alone is not an effective end.
- Involuntary attribution may use an explicit payment-failure reason or reliably ordered billing attempts linked to the termination invoice. Recovery uses the latest relevant linked invoice attempt state; a later failure revokes an earlier success. Date-only same-day order is unknown.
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

## Stage 14.12 — Churn label correctness

Correction Cycle 2 additionally evaluates endpoint paid-risk relationships for customer churn,
uses the latest relevant linked invoice attempt state (so a later failure revokes an earlier
success), withholds recovery where attempt order is unknown, exposes unknown mature failures in
subscription features, preserves event timestamp precision as UTC instants, and retains the
legacy positional `Subscription` field order. Active status is a paid-risk proxy, not independent
proof of billability. Linked billing events can support involuntary attribution when their order
is reliable; date-only same-day ordering remains unknown. See `feature_churn_kpi_definitions.md`
and ADR-14-006 for the definitions.

Previous Stage 14.12 verification before Correction Cycle 2 (superseded by the results below):

- Focused subscription tests: **44 passed in 9.49s**.
- Standard suite excluding the real-workbook test: **727 passed in 284.28s**.
- Ruff on subscription implementation/tests: **All checks passed**.
- Mypy: **Success: no issues found in 6 source files**.
- `pip check`: **No broken requirements found**.
- Real-workbook regression was not rerun for Stage 14.12; its six-test result above is from the prior Stage 14 verification.

Correction Cycle 2 verification:

- `.venv\Scripts\python.exe -m pytest tests/test_subscription_intelligence.py -q`: **68 passed in 7.90s**.
- `.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q --ignore=tests/test_real_workbook.py`: **751 passed in 218.29s**.
- `.venv\Scripts\ruff.exe check .`: **All checks passed**.
- `.venv\Scripts\python.exe -m mypy --ignore-missing-imports src/cbsi/subscription`: **Success; no issues in 6 source files**.
- `.venv\Scripts\python.exe -m pip check`: **No broken requirements found**.
- `git diff --check`: **Passed; no whitespace errors** (Git printed an fsmonitor IPC warning and line-ending notices).
- Real-workbook regression: not rerun.

Correction Cycle 3 verification:

- `.venv\Scripts\python.exe -m pytest tests/test_subscription_intelligence.py -q`: **84 passed in 12.37s**.
- `.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q --ignore=tests/test_real_workbook.py`: **767 passed in 297.63s**.
- `$env:CBSI_REAL_WORKBOOK='data/raw/online_retail_II.xlsx'; .\.venv\Scripts\python.exe -m pytest -q tests/test_real_workbook.py`: **6 passed in 255.05s**.
- `.venv\Scripts\ruff.exe check .`: **All checks passed**.
- `.venv\Scripts\python.exe -m mypy --ignore-missing-imports src/cbsi/subscription`: **Success; no issues in 6 source files**.
- `.venv\Scripts\python.exe -m pip check`: **No broken requirements found**.
- `git diff --check`: **Passed; no whitespace errors**. Git displayed line-ending notices and an fsmonitor IPC warning.

Cycle 3 adds tests for timestamped cancellation cutoffs, ambiguous date-only cancellation, same-day linked payment attempts, timestamp-aware customer lifecycle filtering (including offsets), date-only and explicit-time renewal boundaries, and shared invoice IDs across subscriptions. The full Stage 14 remains partially complete.

Stage 14 remains partially complete. The workspace still lacks longitudinal point-in-time
training snapshots and therefore cannot produce a qualifying temporal model evaluation.

No synthetic fixture is presented as real customer evidence. No staging, commit, reset, clean or stash operation was performed for this continuation. Original project datasets were not modified.
