# Stage 12 — Execution and Completion Status

- **Repository:** `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform`
- **Branch / HEAD:** `main` / `a64f3cc473ae25560344d5b08651dd09202e074b` (unchanged)
- **Status:** The Stage 12 commerce import path emits the documented normalized
  Customer/Transaction/TransactionLine/Product relations alongside the unchanged analytics
  projection. Durable persistence remains deferred; optional subscription and behaviour modules
  remain planned and are not required for this commerce implementation.
- **Stage 12.2B:** Previously accepted; acceptance evidence remains in
  `stage_12_2B_execution_report.md`.

## Substage status

| Substage | Status | Evidence / boundary |
|---|---|---|
| **12.0 — Architecture and decisions** | Complete (design) | Architecture assessment, execution report, canonical model, ingestion architecture, and ADRs establish the canonical model, 14-step import flow, compatibility baseline, and later-stage sequence. This was a design stage, not ingestion implementation. |
| **12.1 — Profile extraction** | Complete | Typed immutable retail `IndustryProfile` and `TargetDefinition`; detailed evidence in `stage_12_1_execution_report.md`. |
| **12.2A — Profile/adapter integration** | Complete | Loader and pipeline consume the profile; runtime schema guard; evidence in `stage_12_2A_execution_report.md`. |
| **12.2B — Duplicate/return policy integration** | Accepted | Profile-driven policy and temporal duplicate handling; evidence and source review in `stage_12_2B_execution_report.md`. |
| **12.2C — Row-taxonomy validation** | Complete | Fixed `DataQualityReport` retained; taxonomy field order, precedence, additivity, and return diagnostic invariants are checked. |
| **12.2D — Ingestion compatibility guard** | Complete | Runtime guard enforces `profile.required_fields == TRANSACTION_COLUMNS`; analytics constants and the existing analysis-cache basis were not re-sourced. |
| **12.2E — Provenance decision** | Deferred to 12.5 by the accepted UD1 decision | Stage 12.2A records the decision to keep 12.2 focused on profile/ingestion wiring and put provenance in the existing 12.5 slot. No separate 12.2E implementation is claimed. |
| **12.3 — CSV/XLSX inspection and preview** | Complete for the implemented commerce module | Includes inspection, worksheet selection, mapping suggestions, conversion, quality reporting, row accounting, bounded preview, normalized commerce entities, and import-scoped line identity propagated through analysis preprocessing. |
| **12.4 — Mapping and validation UX** | Complete | Explicit mappings, ambiguity handling, required-field gate, warning acknowledgement, confirmation/rejection, and analysis handoff are implemented and tested. |
| **12.5 — Provenance and history** | Complete to the documented in-session contract | Immutable `ImportManifest`/`AnalysisRun` records, deterministic identity, and in-session history are implemented. Durable persistence is explicitly deferred by the prototype architecture; this is not a storage/migration implementation. |

### 12.2E decisions and deferrals

- **UD1:** The accepted decision in the 12.2A report defers manifest/provenance work from 12.2E to 12.5. This report treats 12.2E as deferred by decision, not as missing unapproved work.
- **12.5 persistence:** In-session history is the current-prototype contract; database/durable persistence remains deferred by design.
- **Cache identity:** Analysis cache remains `(path, size, mtime_ns)`. The import identity uses source content hash, but this did not migrate the existing analysis cache.
- **Other 12.2 boundaries:** Analytics constants remain in their existing owners; `applied_at` remains descriptive text; no new dependencies or persistence layer were introduced.

## Implementation and source-review findings

The additive import page supports CSV and XLSX inspection, worksheet selection, profile-sourced column suggestions and value-shape hints, explicit mapping, opt-in text trimming (`trim_text`), conversion counts, structured validation findings with `example_rows`, extended `row_diagnostics`, and a bounded tabbed canonical preview (`Customers`, `Transactions`, `Transaction lines`, `Products`, `Excluded lines`, `Duplicate dispositions`). Profile selection (`_select_profile`) propagates the active `IndustryProfile` through inspection, mapping, normalization, validation, and analysis without hardcoding `DEFAULT_INDUSTRY_PROFILE` during confirmation. Confirmation and warning acknowledgement precede analysis; `inspection_failed` and `validation_blocked` outcomes are recorded as `ImportAttempt` entries. A changed source hash invalidates/rejects the old interpretation; an absent upload cannot create a manifest or analysis run.

Exact numeric precision is preserved in the canonical import path: non-retail Excel sheets are read with `dtype=str` to prevent Pandas float inference, `_convert_fields` retains a pre-float `canonical_source` DataFrame with `Decimal` monetary/quantity values, and `normalize_commerce` performs exact `Decimal` arithmetic while isolating `float64` conversion to the analytical engine projection. Full-file CSV inspection (`_inspect_csv_rows`) scans beyond the 100-row preview sample to flag malformed UTF-8 or extra-column rows as blocking `source_parse_error` findings and short ragged rows as `ragged_csv_rows` warnings.

Canonical entity semantics and duplicate reconciliation align with the analytical projection and `IndustryProfile`: `collapse_exact` collapses duplicate lines into `excluded_lines` and `duplicate_dispositions` with `reference_line_id` pointing to the surviving `line_id`, while `preserve_all` records `preserved_identical`. `Transaction.status` is derived as `cancelled`, `returned`, or `unknown` without fabrication; `Customer.status` and `Product.type` use `unknown` when unavailable; `currency` uses `unknown` when no non-zero amounts exist and `unspecified` otherwise; `TransactionLine` carries `line_revenue_mode = "derived"`. Zero-quantity lines, non-positive purchase unit prices, and negative return unit prices are excluded while preserving valid returns (`unit_price >= 0`), and transaction-level customer/sign conflicts or tz-aware timestamps raise structured `CanonicalValidationError` blocking findings rather than uncaught `ValueError` exceptions.

The manifest retains the full mapping metadata for review. Its identity digest now covers only confirmed mapping components—source column, target field, origin, and constant value—not suggestion-only confidence, suggested field, or evidence. Focused tests prove suggestion metadata changes do not affect identity while assignment, origin, and constant changes do.

The canonical line-identity sidecar is keyed by the confirmed `ImportManifest.identity_key`; neither `ImportManifest` nor `AnalysisRun` contracts are changed. When the source has no reliable line identifier (the Online Retail II case), each line ID is SHA-256 over canonical JSON containing the import identity, invoice/transaction namespace, business key (product, exact decimal price, quantity magnitude, zero discount, description hash), and zero-based occurrence index. Repeated identical lines within one transaction receive distinct IDs; the same line key in another transaction or logical import receives a different ID. Identical-row reordering preserves the multiset of IDs. A supplied genuine source line ID can be selected as an optional explicit mapping in the import form; it is retained separately and namespaced by transaction. Duplicate source IDs within a transaction block preview, while reuse across transactions is valid.

The sidecar is a row-keyed relation: a fingerprint of all eight canonical transaction values is associated with each identity. Resolution uses row content, source-line ID when supplied, and generated occurrence rank for repeated values; it does not depend on a DataFrame index surviving transformations. `split_transactions` accepts `identity_source=canonical_source`, applies the same duplicate-collapse and disposition masks as the canonical rows, and returns separate identity relations for imported rows, eligible purchases, and usable returns. `analyze_transactions` accepts optional `import_manifest` and `analysis_run`, enforces manifest/profile/run/canonical mismatch guards and `_validate_canonical_split_reconciliation`, and attaches them to `AnalysisBundle`. Legacy analysis calls without identity metadata keep `canonical_commerce`, `import_manifest`, and `analysis_run` as `None` and skip canonical normalization to preserve default sidebar responsiveness.

Step 13 analysis failures are caught and surfaced; the confirmed manifest is retained and the corresponding `AnalysisRun` is changed from `running` to `error` with the exception recorded. App tests cover this failure path, failed import attempts, profile propagation, and the no-source case. Source-byte change protection is covered by the import-workflow tests.

The 12.2B source review found no downstream transaction-row deduplication beyond the configured preprocessing collapse and distinguished collapsed-duplicate counts from EDA duplicate diagnostics. Current review additionally verified that raw duplicate identity is retained before type conversion, the engine schema remains fixed, and mapping identity excludes suggestion-only metadata. Focused integration coverage now exercises explicit source-line mapping, same-transaction collision blocking, cross-transaction source-ID reuse, repeated rows, logical-import scopes, invalid-row filtering, purchase/return splitting, reorder resolution, high-precision CSV/Excel decimals, duplicate reconciliation, and empty inputs through the actual import-to-analysis path.

## Online Retail II compatibility baseline

The real-workbook test module passed all six checks. Its established assertions include the workbook SHA-256 and these metrics; the results match the recorded pre-change baseline (delta zero):

| Metric | Baseline | Current regression |
|---|---:|---:|
| Workbook SHA-256 | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` | Match |
| Raw transaction rows | 1,067,371 | 1,067,371 |
| Eligible transaction rows | 779,425 | 779,425 |
| Collapsed duplicate rows | 34,335 | 34,335 |
| Missing-customer rows | 235,151 | 235,151 |
| Return rows | 18,390 | 18,390 |
| Invalid-price rows | 70 | 70 |
| Raw distinct customer IDs | 5,942 | 5,942 |
| Analysis customers | 5,878 | 5,878 |
| Invoices | 36,969 | 36,969 |
| Monetary aggregate | 17,374,804.268 | 17,374,804.268 |
| Total quantity | 10,513,952.0 | 10,513,952.0 |
| Average order value | 469.9830741432 | 469.9830741432 |

These are existing regression assertions and the recorded baseline metrics; the tests verify compatibility rather than introducing a new independent metric calculation.

## Final verification

Commands were run from the repository root using the existing `.venv`; dependency manifests were not changed.

| Command | Result |
|---|---|
| `.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q tests/test_canonical_commerce.py tests/test_import_workflow.py tests/test_config_profiles.py tests/test_ingestion_profile.py tests/test_app_pipeline.py tests/test_app.py` | **136 passed** |
| `.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q -m "not slow"` | **600 passed, 6 deselected** |
| `$env:PYTHONPATH = 'src'; $env:CBSI_REAL_WORKBOOK = (Resolve-Path -LiteralPath 'data\raw\online_retail_II.xlsx').Path; .\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q tests/test_real_workbook.py` | **6 passed** |
| `.\.venv\Scripts\ruff.exe check --no-cache .` | **All checks passed!** |
| `.\.venv\Scripts\python.exe -m pip check` | **No broken requirements found.** |
| `.\.venv\Scripts\mypy.exe --no-incremental src/cbsi` | **0 project-owned errors** (48 third-party `import-untyped` errors for `pandas` / `sklearn` in 34 files) |

The import-specific checks also passed independently: the actual CSV-to-analysis integration test, Excel decimal preservation, duplicate reconciliation, and AppTest mapping/preview flows passed. Tests cover deterministic IDs, generated and source IDs, filtered invalid rows, purchase/return splitting, reorder resolution, repeated lines, transaction namespaces, separate import scopes, empty input, and duplicate source-ID blocking. The existing workbook regression metrics match the recorded baseline (delta zero).

`git diff --check` reports a trailing blank line at EOF in the pre-existing modified `src/cbsi/app/views/shared.py` (line 626); it was left unchanged.

## Repository status comparison

Final snapshot: 25 modified tracked paths, 18 untracked status entries, no staged changes. The canonical normalization module `src/cbsi/data/canonical_commerce.py` and its unit suite `tests/test_canonical_commerce.py` are included in the untracked entries alongside the pre-existing Stage 12 modules and reports.

Final `git status --short`:

```text
 M .streamlit/config.toml
 M README.md
 M src/cbsi/app/main.py
 M src/cbsi/app/pipeline.py
 M src/cbsi/app/state.py
 M src/cbsi/app/views/churn.py
 M src/cbsi/app/views/eda.py
 M src/cbsi/app/views/explorer.py
 M src/cbsi/app/views/overview.py
 M src/cbsi/app/views/segmentation.py
 M src/cbsi/app/views/shared.py
 M src/cbsi/churn/dataset.py
 M src/cbsi/churn/models.py
 M src/cbsi/data/ingestion.py
 M src/cbsi/preprocessing/transactions.py
 M src/cbsi/profiling/insights.py
 M src/cbsi/profiling/kpis.py
 M tests/test_app.py
 M tests/test_app_pipeline.py
 M tests/test_app_stability_noise.py
 M tests/test_churn.py
 M tests/test_churn_calibration.py
 M tests/test_insights.py
 M tests/test_preprocessing.py
 M tests/test_returns_pipeline.py
?? assets/
?? docs/product.zip
?? docs/product/
?? reports/
?? src/cbsi/app/theme.py
?? src/cbsi/app/views/import_data.py
?? src/cbsi/config/
?? src/cbsi/data/canonical_commerce.py
?? src/cbsi/data/import_workflow.py
?? src/cbsi/data/line_identity.py
?? src/cbsi/data/provenance.py
?? stage_12_1_code_review.zip
?? tests/test_app_performance.py
?? tests/test_app_presentation.py
?? tests/test_canonical_commerce.py
?? tests/test_config_profiles.py
?? tests/test_import_workflow.py
?? tests/test_ingestion_profile.py
```

Branch and HEAD remain `main` / `a64f3cc473ae25560344d5b08651dd09202e074b`; index is clean. No files were staged, committed, pushed, reset, cleaned, stashed, or switched. Existing dirty paths were preserved. No Stage 13 work was started.
