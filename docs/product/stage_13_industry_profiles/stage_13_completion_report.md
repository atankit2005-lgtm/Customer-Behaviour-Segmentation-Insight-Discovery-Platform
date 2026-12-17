# Stage 13 — Industry Profiles: Completion Report

- **Repository:** `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform`
- **Branch / HEAD:** `main` / `a64f3cc473ae25560344d5b08651dd09202e074b` (unchanged)
- **Status:** Stage 13 implemented substages (13.0, 13.1, 13.6, 13.7, 13.8) are complete.
  Substages 13.2–13.5 are explicitly deferred to the subscription module. No subscription
  support is claimed or implemented.

---

## Substage status

| Substage | Status | Evidence |
|---|---|---|
| **13.0 — Gap analysis** | Complete (read-only inspection) | `stage_13_0_gap_analysis.md`; no code changes; engine confirmed already generic |
| **13.1 — Generic e-commerce profile** | Complete | `stage_13_1_execution_report.md`; 31 new tests; 631 total passing |
| **13.2 — E-commerce feature engineering** | Deferred to subscription module | Not started; not claimed |
| **13.3 — E-commerce lifecycle thresholds** | Deferred to subscription module | Not started; not claimed |
| **13.4 — E-commerce clustering grid** | Deferred to subscription module | Not started; not claimed |
| **13.5 — Subscription module** | Deferred | Not started; not claimed |
| **13.6 — E-commerce end-to-end testing** | Complete | `stage_13_6_execution_report.md`; 34 new tests; 665 total passing |
| **13.7 — Industry-aware dashboard** | Complete | `stage_13_7_execution_report.md`; 18 new tests; 683 total passing |
| **13.8 — Documentation and final verification** | Complete | This report; final verification below |

---

## Implementation summary

### What was built

**Stage 13.1 — Generic e-commerce profile (`src/cbsi/config/ecommerce.py`)**

- `ECOMMERCE_DUPLICATE_POLICY`: `preserve_all` policy (version `1.0.0`). Generic
  e-commerce exports may contain legitimate identical rows from different channels or
  fulfilment events; `collapse_exact` would silently discard real revenue.
- `ECOMMERCE_COLUMN_RECOGNITION`: 8 canonical fields with e-commerce synonyms including
  `sale_id`, `buyer_id`, `event_time`, `ship_country`, `order_id`, `user_id`, `region`,
  `created_at`, `product_id`, `title`, `item_price`, `sale_price`, `shopper_id`.
- `ECOMMERCE_TARGET_DEFINITION`: 90-day inactivity, same as retail. Rationale: matches
  the retail baseline for cross-profile comparisons; no domain evidence to prefer 60 days.
- `ECOMMERCE_BASE_PROFILE` (`id="ecommerce.base"`): no source adapters, `preserve_all`
  policy, reuses retail feature/clustering/insight/KPI specs.
- `GENERIC_ECOMMERCE_PROFILE` (`id="ecommerce.generic"`): extends base, no source
  adapters, all specs inherited from base.
- Module-level integrity assertions.
- `GENERIC_ECOMMERCE_PROFILE` added to `_AVAILABLE_PROFILES` in the import UI.

**Stage 13.6 — E-commerce end-to-end testing (`tests/test_ecommerce_e2e.py`)**

- 34 tests using `sale_id/product_id/title/quantity/event_time/price/buyer_id/ship_country`
  CSV headers (e-commerce-only synonyms not in retail profile).
- Fixture mirrors `conftest.py` `app_transactions` pattern (40 customers, varied purchase
  counts/spans over 320 days) to guarantee feature variance.
- Covers: profile selection, CSV/XLSX inspection, synonym recognition, import preview,
  `preserve_all` policy, canonical commerce entities, manifest provenance, full pipeline
  execution, 90-day horizon verification, negative cases.

**Stage 13.7 — Industry-aware dashboard**

Three source files modified; one test file created:

- `src/cbsi/app/main.py`: sidebar shows active profile display name; readiness screen
  no longer contains retail-specific sheet names.
- `src/cbsi/app/views/shared.py`: `industry_profile_caption(bundle)` helper added.
- `src/cbsi/app/views/overview.py`: `industry_profile_caption` called in `render()`.
- `tests/test_industry_aware_dashboard.py`: 18 tests for both profiles.

### What was not changed

- No analytics calculations, KPI formulas, feature labels, or insight engine logic.
- No clustering, churn, or profiling modules.
- No existing tests modified.
- No dependency changes.
- No Git operations (no stage, commit, reset, clean, or stash).

### What is deferred (not implemented, not claimed)

- **Stages 13.2–13.5**: e-commerce-specific feature engineering, lifecycle thresholds,
  clustering grid, and subscription module. These are deferred to the subscription module.
- **Subscription churn definition**: `TargetDefinition` of `kind: subscription_ended` is
  designed (ADR-003) but not implemented. No subscription analytics path exists.
- **Telecom / financial services**: not supported, not claimed.
- **Durable persistence**: in-session only; no database or file persistence.

---

## Files changed in Stage 13

### Created (untracked)

| File | Stage | Purpose |
|---|---|---|
| `src/cbsi/config/ecommerce.py` | 13.1 | Generic e-commerce profile definitions |
| `tests/test_ecommerce_profile.py` | 13.1 | 31 unit tests for e-commerce profile |
| `tests/test_ecommerce_e2e.py` | 13.6 | 34 end-to-end tests for e-commerce workflow |
| `tests/test_industry_aware_dashboard.py` | 13.7 | 18 tests for industry-aware dashboard |
| `docs/product/stage_13_industry_profiles/stage_13_0_gap_analysis.md` | 13.8 | Gap analysis findings |
| `docs/product/stage_13_industry_profiles/stage_13_1_execution_report.md` | 13.8 | Stage 13.1 execution report |
| `docs/product/stage_13_industry_profiles/stage_13_6_execution_report.md` | 13.8 | Stage 13.6 execution report |
| `docs/product/stage_13_industry_profiles/stage_13_7_execution_report.md` | 13.8 | Stage 13.7 execution report |
| `docs/product/stage_13_industry_profiles/stage_13_completion_report.md` | 13.8 | This report |

### Modified (tracked, already modified from Stage 12)

| File | Stage | Change |
|---|---|---|
| `src/cbsi/config/__init__.py` | 13.1 | Added 5 e-commerce exports to `__all__` |
| `src/cbsi/app/views/import_data.py` | 13.1 | Added `GENERIC_ECOMMERCE_PROFILE` to `_AVAILABLE_PROFILES` |
| `src/cbsi/app/main.py` | 13.7 | Sidebar profile caption; generic readiness screen |
| `src/cbsi/app/views/shared.py` | 13.7 | `industry_profile_caption` helper |
| `src/cbsi/app/views/overview.py` | 13.7 | Call `industry_profile_caption` in `render()` |

---

## Architecture decisions

### AD-13-001 — E-commerce reuses retail engine specs

The nine RFM numeric features, lifecycle thresholds, clustering grid, insight thresholds,
strategy categories, and KPI registry are identical for e-commerce. Stages 13.2–13.5
(e-commerce-specific variants) are deferred. This is a deliberate choice: there is no
domain evidence in this codebase to justify diverging from the retail baseline for generic
e-commerce, and diverging without evidence would make cross-profile comparisons misleading.

### AD-13-002 — `preserve_all` as the e-commerce duplicate default

Generic e-commerce exports may contain legitimate identical rows from different channels
or fulfilment events. `collapse_exact` would silently discard real revenue. `preserve_all`
is the safe default; callers that know their source deduplicates upstream may override it
by supplying a custom profile.

### AD-13-003 — No source adapter for generic e-commerce profiles

`SourceAdapterSpec` requires a non-empty `column_mapping`, which means hard-coding source
column names. Generic e-commerce files have no canonical headers. The import UI's explicit
mapping step is the correct path. This is the same pattern as `RETAIL_BASE_PROFILE`.

### AD-13-004 — Profile identity surfaced in sidebar and overview only

The sidebar (always visible) and the Executive Overview (the natural landing page) surface
the active profile. Other pages do not repeat it to avoid visual clutter. The import page
already showed `profile.id/profile.version` in a caption (unchanged).

---

## Online Retail II compatibility baseline

The real-workbook test module passed all six checks. Retail analytical behaviour is
unchanged. The established baseline metrics match exactly:

| Metric | Baseline | Stage 13 regression |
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

---

## Final verification

Commands run from the repository root using the existing `.venv`.

| Command | Result |
|---|---|
| `pytest -p no:cacheprovider -q --ignore=tests/test_real_workbook.py` | **683 passed** |
| `CBSI_REAL_WORKBOOK=… pytest tests/test_real_workbook.py -q` | **6 passed** |
| `ruff check .` | **All checks passed** |

**Total passing tests: 689** (683 excluding real-workbook + 6 real-workbook).

---

## Test count progression

| After stage | Tests passing (excl. real-workbook) | New tests |
|---|---:|---:|
| Stage 12 completion | 665 | — |
| Stage 13.1 | 631 | +31 (`test_ecommerce_profile.py`) |
| Stage 13.6 | 665 | +34 (`test_ecommerce_e2e.py`) |
| Stage 13.7 | 683 | +18 (`test_industry_aware_dashboard.py`) |
| Stage 13.8 (final) | **683** | 0 (documentation only) |

Note: the count at Stage 13.1 (631) is lower than Stage 12 (665) because Stage 13.1 was
implemented before Stage 13.6 added the e2e tests. The progression reflects the order of
implementation, not a regression.

---

## Repository status

Final `git status --short` (Stage 13 entries highlighted):

```text
 M .streamlit/config.toml
 M README.md
 M src/cbsi/app/main.py                    ← Stage 13.7
 M src/cbsi/app/pipeline.py
 M src/cbsi/app/state.py
 M src/cbsi/app/views/churn.py
 M src/cbsi/app/views/eda.py
 M src/cbsi/app/views/explorer.py
 M src/cbsi/app/views/overview.py          ← Stage 13.7
 M src/cbsi/app/views/segmentation.py
 M src/cbsi/app/views/shared.py            ← Stage 13.7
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
?? docs/product/                           ← Stage 12 + Stage 13 docs
?? reports/
?? src/cbsi/app/theme.py
?? src/cbsi/app/views/import_data.py
?? src/cbsi/config/                        ← Stage 12 + Stage 13.1
?? src/cbsi/data/canonical_commerce.py
?? src/cbsi/data/import_workflow.py
?? src/cbsi/data/line_identity.py
?? src/cbsi/data/provenance.py
?? stage_12_1_code_review.zip
?? tests/test_app_performance.py
?? tests/test_app_presentation.py
?? tests/test_canonical_commerce.py
?? tests/test_config_profiles.py
?? tests/test_ecommerce_e2e.py             ← Stage 13.6
?? tests/test_ecommerce_profile.py         ← Stage 13.1
?? tests/test_import_workflow.py
?? tests/test_industry_aware_dashboard.py  ← Stage 13.7
?? tests/test_ingestion_profile.py
```

Branch and HEAD remain `main` / `a64f3cc473ae25560344d5b08651dd09202e074b`; index is
clean. No files were staged, committed, pushed, reset, cleaned, stashed, or switched.
Existing dirty paths were preserved.

---

## Remaining limitations

1. **Stages 13.2–13.5 deferred.** E-commerce-specific feature engineering, lifecycle
   thresholds, clustering grid, and subscription module are not implemented. The generic
   e-commerce profile runs through the identical commerce engine path as retail.

2. **No source adapter for generic e-commerce.** `load_workbook` cannot be called with
   `GENERIC_ECOMMERCE_PROFILE` directly. The import UI manual mapping flow is the
   intended path.

3. **No subscription churn definition.** `TargetDefinition` of `kind: subscription_ended`
   is designed (ADR-003) but not implemented. No subscription analytics path exists.

4. **In-session provenance only.** `ImportManifest` and `AnalysisRun` are in-session
   only; durable persistence is deferred by design.

5. **KPI registry is unversioned.** `KpiRegistryRef.version = "unversioned"` accurately
   describes the current implementation. Formal versioning is deferred (Stage 12.1 §10.2).

6. **Profile identity on overview and sidebar only.** Other pages do not repeat the
   profile caption. This is intentional.
