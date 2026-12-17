# Stage 13.1 — Generic E-commerce Industry Profile: Execution Report

Status: **Complete.** Retail analytical behaviour is unchanged; all gates below were
executed and passed. Stage 13.2 was not started.

Baseline: branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`. Pre-existing
Stage 12 working-tree changes were preserved untouched.

---

## 1. Objective and scope

Introduce a **generic e-commerce `IndustryProfile`** that reuses the existing retail
engine specs without modification, adds an e-commerce-specific synonym set for column
recognition, and applies a `preserve_all` duplicate policy appropriate for generic
CSV/API exports.

This is a profile addition, not an engine change: no new churn model, feature,
clustering algorithm, KPI, or UI was introduced. The retail default profile and all
existing analytical results are unchanged.

---

## 2. Files created and modified

### Created

| File | Purpose |
|---|---|
| `src/cbsi/config/ecommerce.py` | `ECOMMERCE_DUPLICATE_POLICY`, `ECOMMERCE_COLUMN_RECOGNITION`, `ECOMMERCE_TARGET_DEFINITION`, `ECOMMERCE_BASE_PROFILE`, `GENERIC_ECOMMERCE_PROFILE`. Module-level integrity assertions. |
| `tests/test_ecommerce_profile.py` | 31 unit tests covering profile validation, registration, design decisions, column recognition, immutability, and import UI selector registration. |

### Modified

| File | Change |
|---|---|
| `src/cbsi/config/__init__.py` | Added `ecommerce` import block (5 new names) and added them to `__all__`. |
| `src/cbsi/app/views/import_data.py` | Added `GENERIC_ECOMMERCE_PROFILE` import; inserted between `ONLINE_RETAIL_II_PROFILE` and `RETAIL_BASE_PROFILE` in `_AVAILABLE_PROFILES` tuple. |

---

## 3. Profile design decisions

### 3.1 Duplicate policy — `preserve_all`

Generic e-commerce exports (CSV, API dumps, multi-channel feeds) routinely contain
legitimate rows that are identical on all eight canonical fields: the same customer
bought the same product at the same price in the same quantity at the same second via
two different channels or fulfilment events. `collapse_exact` would silently discard
real revenue. `preserve_all` is the safe default; callers that know their source
deduplicates upstream may override it.

### 3.2 Prediction horizon — 90 days

The 90-day horizon matches the retail baseline so that cross-profile comparisons are
meaningful. The engine requires three non-overlapping snapshot windows; a 90-day
horizon keeps all three non-degenerate on datasets spanning at least one year. 60 days
would also be structurally valid but there is no domain evidence in this codebase to
prefer it; diverging without evidence would make comparisons misleading.

### 3.3 No source adapter

`SourceAdapterSpec` requires a non-empty `column_mapping`, which means hard-coding
source column names. Generic e-commerce files have no canonical headers, so no adapter
is defined. The import UI's explicit mapping step is the correct path. `load_workbook`
cannot be called with `GENERIC_ECOMMERCE_PROFILE` directly (raises
`ValueError("exactly one 'excel'")`).

### 3.4 Reuse of retail engine specs

Feature engineering, clustering, insights, KPIs, return rules, and row disposition are
identical to the retail profile. Stages 13.2–13.5 (e-commerce-specific variants) are
deferred to the subscription module.

### 3.5 E-commerce synonym set

`ECOMMERCE_COLUMN_RECOGNITION` extends the retail synonym set with common e-commerce
header variants:

| Canonical field | E-commerce-only synonyms added |
|---|---|
| `invoice_no` | `order_id`, `order_number`, `sale_id` |
| `stock_code` | `product_id`, `item_id`, `variant_id` |
| `description` | `product_name`, `item_name`, `title` |
| `quantity` | `item_quantity`, `line_qty` |
| `invoice_date` | `order_date`, `created_at`, `event_time` |
| `unit_price` | `sale_price`, `item_price` |
| `customer_id` | `user_id`, `userid`, `buyer_id`, `shopper_id` |
| `country` | `region`, `market`, `ship_country`, `billing_country` |

The retail synonym set does NOT include `sale_id`, `buyer_id`, `event_time`, or
`ship_country`, so these headers are genuinely e-commerce-only for recognition purposes.

---

## 4. Profile structure

```
ECOMMERCE_BASE_PROFILE (id="ecommerce.base", version="1.0.0")
  extends: None
  source_adapters: ()          # no adapter — import UI manual mapping
  duplicate_policy: preserve_all
  column_recognition: ECOMMERCE_COLUMN_RECOGNITION
  return_rules: RETAIL_RETURN_RULES (reused)
  row_disposition: RETAIL_ROW_DISPOSITION (reused)
  feature_engineering: RETAIL_FEATURE_SPEC (reused)
  target_definition: ECOMMERCE_TARGET_DEFINITION (90-day inactivity)
  clustering: RETAIL_CLUSTERING_SPEC (reused)
  insights: RETAIL_INSIGHT_SPEC (reused)
  kpis: RETAIL_KPI_REF (reused)

GENERIC_ECOMMERCE_PROFILE (id="ecommerce.generic", version="1.0.0")
  extends: "ecommerce.base"
  source_adapters: ()          # no adapter — import UI manual mapping
  all other specs: inherited from ECOMMERCE_BASE_PROFILE
```

---

## 5. Manifest and pipeline integration

- `import_manifest.industry_config_version` uses format `f"{profile.id}/{profile.version}"`
  → `"ecommerce.generic/1.0.0"`.
- `analyze_transactions` passes `allow_exact_duplicates=True` to
  `build_temporal_churn_split` when `profile.duplicate_policy.policy == "preserve_all"`.
- `build_import_preview` accepts `profile` parameter; `suggest_mappings` uses
  `profile.column_recognition.column_synonyms` and `profile.source_adapters` for alias
  building.

---

## 6. Tests executed and actual results

| Command | Result |
|---|---|
| `pytest tests/test_ecommerce_profile.py -q` | **31 passed** |
| `pytest -q --ignore=tests/test_real_workbook.py` | **631 passed** |
| `CBSI_REAL_WORKBOOK=… pytest tests/test_real_workbook.py -q` | **6 passed** |
| `ruff check .` | **All checks passed** |

---

## 7. Known limitations

- `GENERIC_ECOMMERCE_PROFILE` has no source adapter; `load_workbook` cannot be called
  with it directly. The import UI manual mapping flow is the intended path.
- E-commerce runs through the identical commerce engine path as retail (same 9 RFM
  features, lifecycle thresholds, clustering grid). Stages 13.2–13.5 are deferred.
- `ECOMMERCE_BASE_PROFILE` is not directly usable with `load_workbook` — same pattern
  as `RETAIL_BASE_PROFILE`.
