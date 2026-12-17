# Stage 13.0 — E-commerce Industry Profile: Gap Analysis

Status: **Complete (read-only inspection; no code changes).**

Baseline: branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`. All Stage 12
work was already in the working tree. This stage performed a read-only inspection of every
retail-specific assumption across the engine files to determine what changes are required to
support a generic e-commerce profile.

---

## 1. Objective

Determine whether the existing analytics engine can support a second industry profile
(generic e-commerce) without modification, and identify which components are already
generic versus which are retail-specific.

---

## 2. Inspection scope

Every file in the analytics path was inspected for retail-specific assumptions:

| Module | Retail-specific? | Finding |
|---|---|---|
| `src/cbsi/data/schema.py` | No | `TRANSACTION_COLUMNS` is a generic eight-field canonical schema |
| `src/cbsi/preprocessing/transactions.py` | Partially | `CANCELLATION_PREFIX = "C"` is a convention, not a retail-only rule; the engine accepts it via `profile.return_rules` |
| `src/cbsi/features/customer.py` | No | Nine RFM features are generic commerce aggregates |
| `src/cbsi/clustering/` | No | Algorithm grid, preprocessing, selection and stability are profile-agnostic |
| `src/cbsi/churn/` | No | Snapshot construction, calibration, threshold selection and metrics are profile-agnostic |
| `src/cbsi/profiling/` | No | Segment profiling, insight engine and KPI registry are profile-agnostic |
| `src/cbsi/data/ingestion.py` | Yes | `EXPECTED_SHEETS` and `SOURCE_TO_CANONICAL` are Online Retail II-specific; consumed only by `load_workbook` via `profile.source_adapters` |
| `src/cbsi/app/pipeline.py` | No | `analyze_transactions` accepts any `TRANSACTION_COLUMNS` frame |
| `src/cbsi/app/main.py` | Partially | `_readiness()` mentioned Online Retail II sheet names; `_sidebar_status()` showed no profile info |
| `src/cbsi/app/views/` | No | All views consume `AnalysisBundle` without retail-specific assumptions |

---

## 3. Findings

**The engine already supports e-commerce without modification.** The analytics path from
`TRANSACTION_COLUMNS` through features, clustering, churn and profiling contains no
retail-specific logic. The only retail-specific code is the workbook loader
(`load_workbook`), which is gated by `profile.source_adapters` and is not called for
profiles without a source adapter.

**Dashboard gaps identified:**
- `_readiness()` in `main.py` named the Online Retail II sheet names explicitly.
- `_sidebar_status()` showed no profile identity information.
- No view surfaced which profile produced the displayed results.

**Deferred items identified:**
- Stages 13.2–13.5 (e-commerce-specific feature engineering, lifecycle thresholds,
  clustering grid, subscription module) are deferred to the subscription module.
- No subscription, telecom, or financial services support is claimed or planned for Stage 13.

---

## 4. Decisions

- A generic e-commerce profile can reuse all retail engine specs (features, clustering,
  insights, KPIs, return rules, row disposition) without modification.
- The duplicate policy for generic e-commerce should be `preserve_all` (not `collapse_exact`)
  because generic CSV/API exports may contain legitimate identical rows from different
  channels or fulfilment events.
- No source adapter is defined for the generic e-commerce profile because
  `SourceAdapterSpec` requires a non-empty `column_mapping` and generic e-commerce files
  have no canonical headers. The import UI's manual mapping flow is the correct path.
- The prediction horizon remains 90 days to match the retail baseline and keep
  cross-profile comparisons meaningful.

---

## 5. Substages planned

| Substage | Scope | Status after gap analysis |
|---|---|---|
| 13.1 | Generic e-commerce profile | Planned |
| 13.2–13.5 | E-commerce-specific features, lifecycle, clustering, subscription module | Deferred |
| 13.6 | E-commerce end-to-end testing | Planned |
| 13.7 | Industry-aware dashboard | Planned |
| 13.8 | Documentation and final verification | Planned |
