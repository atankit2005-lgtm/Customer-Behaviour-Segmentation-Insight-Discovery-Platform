# Stage 13.6 — E-commerce End-to-End Testing: Execution Report

Status: **Complete.** All 34 new tests pass; real-workbook regression 6/6 passed;
ruff clean.

Baseline: branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`. Stage 13.1
work was already in the working tree.

---

## 1. Objective and scope

Create a focused end-to-end test suite that exercises the full e-commerce import
workflow using e-commerce-only column headers (not present in the retail synonym set),
verifying that the `GENERIC_ECOMMERCE_PROFILE` correctly handles the complete path from
source inspection through canonical commerce entities to analysis pipeline execution.

---

## 2. Files created

| File | Purpose |
|---|---|
| `tests/test_ecommerce_e2e.py` | 34 end-to-end tests covering the full workflow: inspection → mapping → preview → canonical commerce → manifest → analysis pipeline. |

No source files were modified in this stage.

---

## 3. Test fixture design

The fixture uses `sale_id/product_id/title/quantity/event_time/price/buyer_id/ship_country`
CSV headers — e-commerce-only synonyms not present in the retail profile's synonym set.

**Critical fixture requirement:** the clustering engine requires every feature to vary
across customers (`purchase_span_days` must not be constant). The fixture mirrors the
`conftest.py` `app_transactions` pattern:

- 40 customers with varied purchase counts and spans over 320 days
- `purchases = 6 + index % 5 if index >= 20 else 1 + index % 3`
- `days = [index % 10 + purchase * (2 + index % 4) for purchase in range(purchases)]`
- Extra days at 130, 220, 320 for every third customer

This pattern is the proven approach that satisfies the feature-variance requirement.

---

## 4. Test coverage

| Category | Tests |
|---|---|
| Profile selection and recognition | E-commerce profile selected; retail profile misses e-commerce headers |
| CSV/XLSX inspection | Source inspection with e-commerce headers succeeds |
| Synonym recognition | `sale_id`, `buyer_id`, `event_time`, `ship_country` recognised by e-commerce profile |
| Import preview | `build_import_preview` succeeds with e-commerce profile |
| `preserve_all` policy | Duplicate rows preserved (not collapsed) |
| Canonical commerce entities | Customers, transactions, lines, products normalised correctly |
| Manifest provenance | `industry_config_version == "ecommerce.generic/1.0.0"` |
| Full pipeline execution | `analyze_transactions` completes with e-commerce profile |
| 90-day horizon | `config.prediction_window_days == 90` |
| Negative cases | Retail profile fails to recognise e-commerce-only headers |

---

## 5. Key implementation insights

**Synonym normalisation:** `suggest_mappings` normalises headers via
`re.sub(r"[^a-z0-9]", "", value.casefold())`. This means `order_id` → `orderid` which
IS in the retail synonym set. To test that the retail profile misses e-commerce headers,
headers like `sale_id`, `buyer_id`, `event_time`, `ship_country` must be used — these
are genuinely absent from retail synonyms.

**Manifest profile version format:** `industry_config_version` uses format
`f"{profile.id}/{profile.version}"` → `"ecommerce.generic/1.0.0"`.

**`preserve_all` in pipeline:** `analyze_transactions` passes
`allow_exact_duplicates=True` to `build_temporal_churn_split` when
`profile.duplicate_policy.policy == "preserve_all"`.

---

## 6. Tests executed and actual results

| Command | Result |
|---|---|
| `pytest tests/test_ecommerce_e2e.py -q` | **34 passed** |
| `pytest -q --ignore=tests/test_real_workbook.py` | **665 passed** |
| `CBSI_REAL_WORKBOOK=… pytest tests/test_real_workbook.py -q` | **6 passed in 59.70s** |
| `ruff check .` | **All checks passed** |

---

## 7. Known limitations

- `GENERIC_ECOMMERCE_PROFILE` has no source adapter; `load_workbook` cannot be called
  with it directly. The import UI manual mapping flow is the intended path.
- E-commerce runs through the identical commerce engine path as retail. Stages 13.2–13.5
  are deferred.
