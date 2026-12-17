# Stage 12.2B — Duplicate and Return Policy Integration: Execution Report

- **Document type:** Stage execution report (implementation complete; owner acceptance recorded)
- **Project:** CustomerLens — Behavioural Segmentation & Predictive Customer Intelligence
- **Stage:** 12.2B (of the 12.2A–12.2E plan)
- **Report date:** 2026-12-03
- **Repository:** `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform`
- **Branch / HEAD:** `main` / `a64f3cc473ae25560344d5b08651dd09202e074b` (unchanged)
- **Status:** **ACCEPTED** — Stage 12.2C–12.2E and Stage 12.5 not started

> This report records the Stage 12.2B implementation and verification. The owner approved acceptance
> on 2026-12-03. No commit, push, merge, or deploy occurred; nothing is staged.

---

## 1. Objective and approved scope

Integrate profile-driven duplicate and return handling using the existing `DuplicatePolicy` and
`ReturnRuleSet`, while preserving the default Online Retail II behaviour and historical regression
results. The approved narrow extension also resolves the downstream temporal churn splitter's
incompatibility with the `preserve_all` duplicate policy.

The implementation was limited to:

- `src/cbsi/preprocessing/transactions.py`
- `src/cbsi/app/pipeline.py`
- `src/cbsi/churn/dataset.py`
- `tests/test_preprocessing.py`
- `tests/test_returns_pipeline.py`
- `tests/test_churn.py` (the additional narrowly relevant churn-dataset test file)

The Stage 12.2B sequencing and original exit gate are documented in
[`stage_12_2_feasibility_review.md`](stage_12_2_feasibility_review.md), §8. The preceding
profile/adapter implementation and its acceptance evidence are in
[`stage_12_2A_execution_report.md`](stage_12_2A_execution_report.md).

---

## 2. Preflight repository state

Measured before creating this report:

| Check | Result |
|---|---|
| Repository path | `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform` |
| Current branch | `main` |
| HEAD | `a64f3cc473ae25560344d5b08651dd09202e074b` |
| Target report path | Absent before creation |
| Staged changes | None observed |

The pre-report `git status --short` contained 24 modified tracked paths and 11 untracked paths.
These included the ongoing Stage 12 work and other pre-existing user work. In particular,
`src/cbsi/app/pipeline.py` and `src/cbsi/churn/dataset.py` were already modified before the narrow
Stage 12.2B extension. Those existing changes were preserved; this report does not attribute their
entire diffs to Stage 12.2B.

---

## 3. Implementation summary

`split_transactions` now accepts an optional `IndustryProfile`. With no profile it lazily resolves
`DEFAULT_INDUSTRY_PROFILE`, preserving the existing default call pattern and avoiding a module-level
configuration import cycle. It applies the configured duplicate policy before type coercion and
return classification, then applies the configured cancellation prefix, negative-quantity return
rule, and return-quantity storage rule.

`analyze_transactions` passes its configured profile into preprocessing. It also passes the
profile's duplicate policy and cancellation prefix into temporal churn splitting. The temporal
splitter retains exact duplicates only when its explicit `allow_exact_duplicates` option is enabled;
the application enables that option only for `preserve_all`.

The extension was required because temporal churn validation previously rejected exact duplicates
unconditionally. The fix is policy-aware: it preserves that default integrity check and retains
the other input validations rather than removing them.

---

## 4. Duplicate-policy integration

### 4.1 `collapse_exact` default

For the default Online Retail II profile, preprocessing still calls `drop_duplicates()` on raw
canonical transaction rows before coercion, counts collapsed rows in `DataQualityReport.duplicate_rows`,
and proceeds with the established cleaning precedence. The temporal churn splitter also rejects
exact duplicate rows by default. This preserves the existing default policy and its historical
metrics.

### 4.2 `preserve_all`

For profiles selecting `DuplicatePolicy.policy == "preserve_all"`:

- Preprocessing keeps every transaction row and reports zero rows as collapsed.
- The pipeline explicitly enables exact duplicates in `build_temporal_churn_split`.
- Temporal observation and prediction row counts include every preserved row.
- Customer features continue to aggregate every row's monetary value and quantity; invoice
  frequency remains the number of distinct invoice identifiers.
- Customer-level churn labels remain based on customer membership in the future window, not the
  number of rows in that window.
- EDA purchase-row, unit, and revenue aggregations include preserved rows; distinct invoice and
  customer counts continue to use distinct identifiers.

No downstream transaction-row deduplication was found in the source search. The remaining
uniqueness checks apply to customer-level, cluster-level, or derived lookup outputs.

---

## 5. Return-policy and cancellation-prefix integration

Preprocessing now uses the profile's `ReturnRuleSet` to classify invoice prefixes and negative
quantities, and to decide whether usable return quantities are stored as absolute magnitudes or
retained with their source sign. With the default Online Retail II profile, the cancellation prefix
and magnitude handling remain the established defaults.

The pipeline passes the selected cancellation prefix to temporal churn validation. This keeps the
downstream cancellation guard aligned with preprocessing for custom profiles; the default prefix
remains `"C"`. Other return semantics and churn-target definitions were not changed.

---

## 6. Downstream churn compatibility and validation safeguards

`build_temporal_churn_split` accepts `allow_exact_duplicates=False` by default. The profile-aware
application path sets it to `True` only for `preserve_all`. Duplicate rows have the same normalized
date, so copies are assigned to the same observation or prediction interval; row counts retain each
copy and customer labels remain deterministic.

When duplicates are allowed, validation still rejects missing required columns, empty input,
invalid or timezone-aware dates, missing customer identifiers, cancellation invoices under the
selected prefix, and non-positive or non-finite quantities or prices. Churn output remains one row
per customer, with unique customer IDs and binary targets. The direct `build_churn_dataset` API
continues to use strict duplicate validation by default; the profile-driven opt-in is on the
temporal application pipeline path.

These are implementation and test-backed behaviours. The explanation that same-date copies cannot
straddle a date-based temporal boundary is a property of the partition predicates, not a separate
business rule.

---

## 7. Tests and validation results

The following commands and results were recorded for Stage 12.2B:

| Validation | Command | Result |
|---|---|---|
| Focused preprocessing | `$env:PYTHONPATH = 'src'; .venv\Scripts\python.exe -m pytest tests/test_preprocessing.py -q` | **30 passed** |
| Focused churn | `$env:PYTHONPATH = 'src'; .venv\Scripts\python.exe -m pytest tests/test_churn.py tests/test_churn_as_of.py -q` | **30 passed** |
| Returns pipeline | `$env:PYTHONPATH = 'src'; .venv\Scripts\python.exe -m pytest tests/test_returns_pipeline.py -q` | **2 passed** |
| Full non-slow suite | `$env:PYTHONPATH = 'src'; .venv\Scripts\python.exe -m pytest -m "not slow"` | **555 passed, 6 deselected** |
| Ruff | `.venv\Scripts\python.exe -m ruff check .` | **All checks passed** |
| Real-workbook regression | `$env:PYTHONPATH = 'src'; $env:CBSI_REAL_WORKBOOK = (Resolve-Path -LiteralPath 'data\raw\online_retail_II.xlsx').Path; .venv\Scripts\python.exe -m pytest tests/test_real_workbook.py -q` | **6 passed** |

Focused tests cover default duplicate collapse, duplicate preservation, policy precedence over return
classification, default and custom return rules, temporal boundary accounting, deterministic labels,
and continued rejection of invalid transaction data. The end-to-end returns-pipeline test exercises
profile propagation and purchase/customer/invoice/return aggregates.

---

## 8. Real-workbook regression results

The real-workbook regression test passed all six tests. Its existing assertions verified the
canonical Online Retail II workbook hash and the established baseline metrics within their test
tolerances:

| Metric | Verified result |
|---|---:|
| Raw transaction rows | 1,067,371 |
| Eligible transaction rows | 779,425 |
| Collapsed duplicate rows | 34,335 |
| Missing-customer rows | 235,151 |
| Return rows | 18,390 |
| Invalid-price rows | 70 |
| Raw distinct customer IDs | 5,942 |
| Analysis customers | 5,878 |
| Invoices | 36,969 |
| Monetary aggregate | 17,374,804.268 |
| Total quantity | 10,513,952.0 |
| Average order value | 469.9830741432 |

These are the existing regression assertions and recorded results, not a new independent
recalculation performed while authoring this report. They confirm that the default
`collapse_exact` path remains consistent with the established Online Retail II baseline.

---

## 9. Final source-review findings

A read-only review of the six Stage 12.2B paths and relevant production call sites found:

- The only production call to `build_temporal_churn_split` is in `src/cbsi/app/pipeline.py`; it
  passes the profile-derived duplicate allowance and cancellation prefix.
- `src/cbsi/churn/dataset.py` retains duplicate rejection by default, permits duplicates only via
  the explicit option, and keeps the remaining input validations.
- Customer aggregation sums monetary value and quantity per row, counts invoice frequency with
  `nunique`, and yields one feature record per customer. Temporal labels use future-customer
  membership; temporal transaction counts use row counts.
- Search found no downstream transaction-row deduplication beyond the configured preprocessing
  collapse. Other matches are duplicate diagnostics, output uniqueness checks, or lookup/UI
  deduplication.
- EDA duplicate diagnostics count exact duplicates present in the eligible purchase frame.
  Preprocessing `duplicate_rows`, in contrast, counts rows actually collapsed. Under
  `preserve_all`, the preprocessing count is zero while the EDA diagnostic can be non-zero. These
  measures answer different questions and were not conflated.

The review was read-only. A status snapshot after review matched the snapshot before review:
24 modified tracked paths and 11 untracked paths, with no path changes during that review.

---

## 10. Remaining limitations and deferred decisions

- **Custom prediction horizons:** `AnalysisConfig.prediction_window_days` is independent of the
  selected profile. A caller using a custom profile with a different target horizon must set
  `prediction_window_days` explicitly to keep the configured target definition and computed labels
  aligned.
- **Duplicate diagnostics:** the EDA duplicate diagnostic counts duplicates present; the
  preprocessing `duplicate_rows` field counts duplicates collapsed. For `preserve_all`, these
  values can differ by design.
- **Direct snapshot API:** `build_churn_dataset` remains strict about exact duplicates; the
  profile-aware `preserve_all` allowance is currently wired through the temporal analysis path.
- **Later stages:** Stage 12.2C row-accounting/taxonomy validation, 12.2D compatibility hardening,
  12.2E provenance decisions, and Stage 12.5 were not started. The unresolved provenance choice
  recorded in the feasibility review (§9, UD1) remains deferred to 12.5; no later-stage work is
  included here.

---

## 11. Final acceptance status

**Stage 12.2B — ACCEPTED.**

Acceptance is recorded based on the owner's approval and the completed implementation, validation,
and read-only source review.

- [x] Duplicate and return handling reads the selected profile's `DuplicatePolicy` and
  `ReturnRuleSet`.
- [x] Default Online Retail II `collapse_exact` behaviour and established regression metrics are
  preserved.
- [x] `preserve_all` retains duplicate transaction rows through the temporal analysis path, with
  row counts and customer/invoice aggregates following their existing definitions.
- [x] Temporal churn duplicate validation is explicitly policy-aware; other invalid-data checks
  remain enforced.
- [x] Focused preprocessing, churn, returns-pipeline, full non-slow, Ruff, and real-workbook checks
  passed with the results recorded in this report.
- [x] Final source review found no downstream transaction-row deduplication and documented the
  differing duplicate-diagnostic meanings.
- [x] Existing modified and untracked work was preserved; no Git history, staging, or branch state
  was changed.
- [x] Stage 12.2C, 12.2D, 12.2E, and 12.5 were not started.

**Stage 12.2B is accepted and complete. Stop for review; no subsequent stage is authorized by this
report.**
