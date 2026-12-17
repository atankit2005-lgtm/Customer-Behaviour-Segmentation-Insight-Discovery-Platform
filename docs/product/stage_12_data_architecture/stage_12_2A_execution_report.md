# Stage 12.2A — Profile and Source-Adapter Integration: Execution Report

- **Document type:** Stage execution report (implementation complete, awaiting owner review)
- **Project:** CustomerLens — Behavioural Segmentation & Predictive Customer Intelligence
- **Stage:** 12.2A (of the 12.2A–12.2E plan)
- **Date:** 2026-12-02
- **Repository:** `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform`
- **Branch / HEAD:** `main` / `a64f3cc473ae25560344d5b08651dd09202e074b` (unchanged)
- **Status:** **PASS** — Stage 12.2B–12.2E **not** started

> This report is the only documentation file created by Stage 12.2A. No commit, push, merge or
> deploy occurred; nothing is staged.

---

## 1. Objective and approved scope

Make the Online Retail II workbook loader consume the approved `IndustryProfile` and its Excel
`SourceAdapterSpec` instead of independently duplicating the sheet list and column mapping, while
preserving all existing ingestion and analytical behaviour.

Approved scope (Stage 12.2A only):

- **A.** Add `AnalysisConfig.profile: IndustryProfile = DEFAULT_INDUSTRY_PROFILE`.
- **B.** Profile-driven Excel adapter selection (sheets + column mapping) in the loader.
- **C.** Runtime guard that `profile.required_fields == TRANSACTION_COLUMNS`.
- **D.** Thread the profile from the pipeline to the ingestion boundary; default stays Online Retail II.

Accepted owner decisions applied: UD1 defer provenance/manifest to 12.5; UD2 fixed
`DataQualityReport` (runtime validation deferred to 12.2C); UD3 profile injection via
`AnalysisConfig`; UD4 keep `(path, size, mtime_ns)` cache; UD5 do not re-source analytics constants;
UD6/UD7 deferred.

---

## 2. Preflight repository state

Measured before any edit:

| Check | Result |
|---|---|
| Repository path confirmed | `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform` |
| Current branch | `main` |
| HEAD | `a64f3cc473ae25560344d5b08651dd09202e074b` (matched the specified baseline) |
| Staged changes | *empty* |
| Feasibility report present | `docs/product/stage_12_data_architecture/stage_12_2_feasibility_review.md` — present |
| 12.2A report collision | **absent** (no collision) |

Pre-existing working-tree changes (preserved untouched) at preflight:

- **Unstaged (modified):** `.streamlit/config.toml`, `README.md`, and under `src/cbsi/`:
  `app/main.py`, `app/pipeline.py`, `app/state.py`, `app/views/{churn,eda,explorer,overview,segmentation,shared}.py`,
  `churn/{dataset,models}.py`, `profiling/{insights,kpis}.py`; under `tests/`:
  `test_app.py`, `test_app_stability_noise.py`, `test_churn_calibration.py`, `test_insights.py`.
- **Untracked:** `assets/`, `docs/product.zip`, `docs/product/`, `reports/`, `src/cbsi/app/theme.py`,
  `src/cbsi/config/`, `stage_12_1_code_review.zip`, `tests/test_app_performance.py`,
  `tests/test_app_presentation.py`, `tests/test_config_profiles.py`.

`src/cbsi/data/ingestion.py` was **not** previously modified; it is the only pre-existing *clean*
tracked source file that Stage 12.2A changed.

---

## 3. Source files inspected

Read in full or in the relevant span before editing:

- `src/cbsi/data/ingestion.py` — loader, `EXPECTED_SHEETS`, `SOURCE_TO_CANONICAL`, `_validate_sheets`, `_read_sheet`.
- `src/cbsi/app/pipeline.py` — `AnalysisConfig`, `DEFAULT_ANALYSIS_CONFIG`, `run_analysis`, `analyze_transactions`.
- `src/cbsi/config/profile.py` — `IndustryProfile`, `SourceAdapterSpec`, `ColumnRename`, `required_fields`.
- `src/cbsi/config/retail.py` — `RETAIL_SOURCE_ADAPTER`, `ONLINE_RETAIL_II_PROFILE`, base/adapter lineage.
- `src/cbsi/config/__init__.py` — public exports (`DEFAULT_INDUSTRY_PROFILE`, `IndustryProfile`, etc.).
- `src/cbsi/app/state.py` — cache basis `(path, size, mtime_ns)` (unchanged).
- Tests: `tests/conftest.py`, `tests/test_data_ingestion.py`, `tests/test_config_profiles.py`,
  `tests/test_app_pipeline.py`, `tests/test_data_schema.py`, `tests/test_preprocessing.py`,
  `tests/test_data_quality.py`, `tests/test_returns_pipeline.py`, `tests/test_eda.py`,
  `tests/test_app_stability_noise.py`.
- Architecture inputs: Stage 12.0 set and Stage 12.1 report; feasibility report §3, §5, §6, §8, §9.

Caller audit before field placement: every `AnalysisConfig(...)` construction in `src/` and
`tests/` uses keyword arguments (`conftest.py:50`, `test_app_stability_noise.py:42`,
`test_config_profiles.py:384`, `pipeline.py:75`); no positional construction exists. Every
`load_workbook(...)`/`load_transactions(...)` call passes the path positionally only, so a
keyword-only `profile` parameter is safe.

---

## 4. Files changed and exact reason

| File | Change type | Reason |
|---|---|---|
| `src/cbsi/data/ingestion.py` | Modified | Loader now derives sheets, column mapping and required fields from the selected profile's Excel adapter; added required-field guard; parameterised `_validate_sheets`/`_read_sheet`; added optional keyword-only `profile` to `load_workbook`/`load_transactions`; default resolved lazily. |
| `src/cbsi/app/pipeline.py` | Modified | Import `IndustryProfile`; add `AnalysisConfig.profile` (default `DEFAULT_INDUSTRY_PROFILE`); pass `config.profile` to `load_workbook` in `run_analysis`. |
| `tests/test_ingestion_profile.py` | Added (new) | 14 focused Stage 12.2A tests (defaults, boundary threading, profile-driven sheets/mapping/order, adapter/schema failure modes, default-profile compatibility, end-to-end pipeline use). |
| `docs/product/stage_12_data_architecture/stage_12_2A_execution_report.md` | Added (new) | This execution report (the only new documentation file). |

No other file was changed by Stage 12.2A. `AnalysisBundle` was **not** modified: the profile is
already reachable as `bundle.config.profile` because the whole `AnalysisConfig` (now carrying the
profile) is stored on the bundle.

---

## 5. Implementation details

### 5.1 Explicit profile injection (`src/cbsi/app/pipeline.py`)

```python
@dataclass(frozen=True)
class AnalysisConfig:
    k_values: tuple[int, ...] = K_VALUES
    ...
    stability: StabilityConfig = DEFAULT_STABILITY_CONFIG
    profile: IndustryProfile = DEFAULT_INDUSTRY_PROFILE
```

- `AnalysisConfig` remains frozen; `IndustryProfile` is a frozen dataclass of tuples/enums, so the
  config stays hashable and default-construction behaviour is unchanged.
- `DEFAULT_ANALYSIS_CONFIG = AnalysisConfig()` therefore carries `profile is DEFAULT_INDUSTRY_PROFILE`.
- `prediction_window_days` is intentionally left independent of `config.profile` (analytics are out
  of scope; UD5).
- `run_analysis` now calls `load_workbook(workbook_path, profile=config.profile)`.

### 5.2 Profile-driven Excel adapter (`src/cbsi/data/ingestion.py`)

```python
def load_workbook(path, *, profile: IndustryProfile | None = None) -> WorkbookLoad:
    workbook_path = Path(path)
    if not workbook_path.is_file():
        raise FileNotFoundError(...)              # existing error boundary preserved
    selected = _resolve_profile(profile)          # None -> DEFAULT_INDUSTRY_PROFILE
    adapter = _resolve_excel_adapter(selected)    # exactly one kind == "excel" (else ValueError)
    _validate_profile_schema(selected)            # required_fields == TRANSACTION_COLUMNS
    expected_sheets = adapter.expected_sheets
    column_mapping = {r.source_name: r.canonical_name for r in adapter.column_mapping}
    ...
    for sheet in expected_sheets:
        frame = _read_sheet(workbook, sheet, column_mapping, selected.required_fields)
        dates = pd.to_datetime(frame["invoice_date"], errors="coerce")   # same coercion, same place
        ...
```

- **Sheet order / concatenation / canonical ordering** are preserved: sheets are iterated in
  `adapter.expected_sheets` order (for the default profile this equals the previous `EXPECTED_SHEETS`),
  and `_read_sheet` returns `renamed.loc[:, list(required_fields)]` where
  `required_fields == TRANSACTION_COLUMNS`.
- **Adapter selection:** `_resolve_excel_adapter` filters `profile.source_adapters` to `kind ==
  "excel"` and raises `ValueError` unless exactly one is found ("must define exactly one 'excel'
  source adapter…"). No multi-adapter dispatch was added.
- **Circular-import avoidance:** `cbsi.config.retail` already imports `EXPECTED_SHEETS`/
  `SOURCE_TO_CANONICAL` from `cbsi.data.ingestion`, so ingestion cannot import `cbsi.config` at
  module top. The default profile is therefore resolved with a function-local import:

  ```python
  def _resolve_profile(profile):
      if profile is not None:
          return profile
      from cbsi.config import DEFAULT_INDUSTRY_PROFILE
      return DEFAULT_INDUSTRY_PROFILE
  ```
  `IndustryProfile`/`SourceAdapterSpec` are referenced only via `TYPE_CHECKING` annotations.

- **Existing error messages preserved:** missing files still raise `FileNotFoundError` first; missing
  sheets raise "… is missing expected sheet(s): …"; missing source headers raise "Sheet '…' is
  missing expected column(s): …". These now use the adapter's configured names rather than the module
  globals.

### 5.3 Required-field / canonical-schema guard

```python
def _validate_profile_schema(profile: IndustryProfile) -> None:
    required = tuple(profile.required_fields)
    if required != TRANSACTION_COLUMNS:
        raise ValueError("… required_fields … must equal TRANSACTION_COLUMNS …")
```

Placed at the ingestion boundary (inside `load_workbook`, before file reading). **Existing
protection explained:** `retail.py` constructs the profile with `required_fields=TRANSACTION_COLUMNS`,
and `test_config_profiles.test_source_adapter_matches_ingestion_constants` asserts the adapter equals
the module constants — but there was **no runtime check** tying an arbitrary supplied profile's
`required_fields` to the canonical schema. The new guard is therefore the narrowest *runtime*
protection, not a duplicate. It does not reorder, drop, rename or invent columns; it fails clearly.
`TRANSACTION_COLUMNS` is unchanged. The existing source-header validation (after applying the
configured mapping) is preserved, and an additional clear error is raised if the configured mapping
fails to produce all canonical columns.

---

## 6. Profile-to-loader data flow

```
AnalysisConfig.profile                         (default DEFAULT_INDUSTRY_PROFILE)
  └─ run_analysis(workbook_path, config)  ──►  load_workbook(workbook_path, profile=config.profile)
        └─ _resolve_profile(profile)           None → DEFAULT_INDUSTRY_PROFILE (lazy import)
        └─ _resolve_excel_adapter(profile)     exactly one SourceAdapterSpec(kind="excel") or ValueError
        └─ _validate_profile_schema(profile)   required_fields == TRANSACTION_COLUMNS or ValueError
        └─ adapter.expected_sheets             → sheet selection / order
        └─ adapter.column_mapping              → {source_name: canonical_name} for rename
        └─ profile.required_fields             → final canonical column selection
        └─ pd.to_datetime(errors="coerce")     → unchanged date coercion, per sheet
        └─ pd.concat(frames)                   → WorkbookLoad(transactions, sheet_summary)
```

The default application path (`DEFAULT_ANALYSIS_CONFIG`, and the cached `state.cached_analysis`
which calls `run_analysis` with the default) therefore selects Online Retail II unchanged.

---

## 7. Tests added

New file `tests/test_ingestion_profile.py` (functional, using temporary Excel workbooks and
deliberately constructed profiles — no source-string inspection):

1. `test_analysis_config_defaults_to_default_profile` — default is `DEFAULT_INDUSTRY_PROFILE`.
2. `test_analysis_config_retains_explicit_profile` — explicit profile retained.
3. `test_profile_reaches_the_ingestion_boundary` — via a `load_workbook` spy, both the default and an
   explicit profile reach the loader unchanged.
4. `test_custom_profile_drives_sheets_mapping_and_order` — custom sheet names + custom source headers
   produce canonical columns and correct cross-sheet concatenation order.
5. `test_sheet_summary_uses_configured_sheet_names` — per-sheet provenance uses configured names.
6. `test_custom_profile_rejects_workbook_with_wrong_sheets` — missing configured sheet fails.
7. `test_custom_mapping_rejects_missing_source_column` — missing configured source header fails.
8. `test_profile_without_excel_adapter_fails_clearly` — base profile (no adapters) fails.
9. `test_profile_with_non_excel_adapter_fails_clearly` — only a `csv` adapter fails ("exactly one 'excel'").
10. `test_required_fields_mismatch_fails_clearly` — mismatched `required_fields` fails.
11. `test_default_ingestion_matches_explicit_default_profile` — implicit default == explicit default
    == `ONLINE_RETAIL_II_PROFILE`, identical frame and canonical column order.
12. `test_default_profile_preserves_missing_sheet_error` — existing error preserved.
13. `test_default_profile_preserves_missing_column_error` — existing error preserved.
14. `test_run_analysis_uses_profile_adapter_end_to_end` — a custom-sheet/custom-header workbook run
    through `run_analysis` with a custom profile yields `bundle.config.profile` and unchanged row
    counts.

No changes were made to existing tests or to `test_real_workbook.py`.

---

## 8. Exact test commands and results

Environment: `.venv/Scripts/python.exe` (Python 3.14.7).

**Focused** (Stage 12.2A + adjacent ingestion/profile/pipeline/preprocessing/data-quality/returns):

```
.venv/Scripts/python.exe -m pytest tests/test_ingestion_profile.py \
  tests/test_data_ingestion.py tests/test_config_profiles.py tests/test_data_schema.py \
  tests/test_preprocessing.py tests/test_data_quality.py tests/test_returns_pipeline.py \
  tests/test_app_pipeline.py -q
```

Result: **111 passed in 32.15s**.

---

## 9. Full-suite results

```
.venv/Scripts/python.exe -m pytest -q
```

Result: **540 passed, 6 skipped in 165.02s (0:02:45)**.

The 6 skips are exactly the opt-in `tests/test_real_workbook.py` tests, skipped because
`CBSI_REAL_WORKBOOK` was unset in this run. They are **not** counted as passed here; they were run
separately and all passed (see §10). The Stage 12.1 full suite was 526 passed; the increase of 14 is
the new `tests/test_ingestion_profile.py` file.

---

## 10. Real-workbook verification results

```
CBSI_REAL_WORKBOOK="C:/Users/atank/Customer-Behaviour-Segmentation-Insight-Discovery-Platform/data/raw/online_retail_II.xlsx" \
  .venv/Scripts/python.exe -m pytest tests/test_real_workbook.py -q
```

Result: **6 passed in 253.17s (0:04:13)**.

The real-workbook gate asserts the canonical workbook SHA-256
(`bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`) and the full reconciled funnel,
segmentation/churn reconciliation, and KPI structure. All passed, confirming the profile-driven
loader is behaviour-identical on the production workbook.

---

## 11. Before/after baseline comparison

Values below were **freshly verified in this run** by the passing real-workbook gate (§10), not
merely quoted from history:

| Metric | Baseline (recorded) | After 12.2A (freshly measured via gate) |
|---|---:|---:|
| Raw transaction rows | 1,067,371 | 1,067,371 ✓ |
| Eligible transaction rows | 779,425 | 779,425 ✓ |
| Duplicate rows | 34,335 | 34,335 ✓ |
| Missing-customer rows | 235,151 | 235,151 ✓ |
| Return rows | 18,390 | 18,390 ✓ |
| Invalid-price rows | 70 | 70 ✓ |
| Raw distinct customer IDs | 5,942 | 5,942 ✓ |
| Analysis customers | 5,878 | 5,878 ✓ |
| Invoices | 36,969 | 36,969 ✓ |
| Monetary aggregate | 17,374,804.268 | 17,374,804.268 ✓ |
| Total quantity | 10,513,952.0 | 10,513,952.0 ✓ |
| Average order value | 469.9830741432 | 469.9830741432 ✓ |

The real-workbook test also re-verifies top-level additivity (`Σ buckets = input_rows`) and
`excluded_rows + eligible = input_rows`. All unchanged. No analytical value changed.

---

## 12. Lint and dependency checks

```
.venv/Scripts/python.exe -m ruff check src tests   →  All checks passed!
.venv/Scripts/python.exe -m pip check               →  No broken requirements found.
```

No dependencies were added; `pyproject.toml` and `uv.lock` are byte-identical (§13).

---

## 13. Protected-file hash verification

Measured after implementation; byte-identical to the preflight baseline:

| File | SHA-256 |
|---|---|
| `pyproject.toml` | `898fe273f98ec24621044ba4b69655043d9dc533581499a100f29782c681c4e7` |
| `uv.lock` | `fa49b774cdf83ad4bd0d0d2371067d0cf177b8f871fce5e81333b92ca7a91f45` |
| `data/raw/online_retail_II.xlsx` | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` |
| `README.md` | `7be741a389547de062cad7e986858b4261681d60535208d84e6b105817fcdf18` |

---

## 14. Confirmation that Stage 12.2B–12.2E were not implemented

- **12.2B (cleaning policies):** not touched. `preprocessing/transactions.py` is unchanged;
  `drop_duplicates()` placement, return/cancellation predicates, return magnitude and cleaning
  precedence are unchanged.
- **12.2C (row accounting):** not touched. `DataQualityReport` fields are unchanged and no runtime
  taxonomy validation or dynamic columns were added.
- **12.2D (compatibility hardening):** not touched. Feature/clustering/insight constants were not
  re-sourced; cache identity `(path, size, mtime_ns)` and the UI cache caption are unchanged.
- **12.2E / 12.5 (provenance):** not started. No `ImportManifest`, `AnalysisRun`, `identity_key`,
  content hashing, mapping/parsing digests, content-based cache, or structured step IDs were added.
- No CSV/other adapters, multi-adapter dispatch, new dependencies, persistence, or UI changes.

The only files changed are those listed in §4, all directly related to Stage 12.2A.

---

## 15. Outstanding limitations or failures

- None failing. All executed tests passed.
- Known limitations carried forward by design (not defects of 12.2A): provenance/identity remain
  absent (deferred to 12.5 per UD1); row-accounting runtime validation remains deferred to 12.2C
  (UD2); feature/clustering/insight constants remain hard-coded (UD5); cache identity remains
  `(path, size, mtime_ns)` (UD4).
- `AnalysisConfig.profile` currently affects ingestion only; `prediction_window_days` remains an
  independent field (analytics out of scope). A future profile-driven horizon is a separate decision.

---

## 16. Final acceptance status

**PASS.**

Acceptance gates from the brief:

- [x] `AnalysisConfig` has the approved profile field and default (`DEFAULT_INDUSTRY_PROFILE`).
- [x] The profile reaches the loader through the pipeline (`run_analysis` → `load_workbook`).
- [x] Excel sheet selection comes from the profile adapter.
- [x] Column mapping comes from the profile adapter.
- [x] Required-field compatibility is checked (`required_fields == TRANSACTION_COLUMNS`).
- [x] Default Online Retail II ingestion behaviour is unchanged (real-workbook gate passed).
- [x] Existing sheet order and canonical column order are preserved.
- [x] Focused new tests pass (14/14 within the 111-test focused run).
- [x] Relevant existing tests pass.
- [x] Full suite passes (540 passed, 6 opt-in skips, 0 failures).
- [x] Real-workbook regression gate executed and passed (6/6).
- [x] No prohibited Stage 12.2B–E work performed.
- [x] No new dependencies added.
- [x] Pre-existing user changes preserved.
- [x] Nothing staged, committed, pushed or deployed.

**Stage 12.2A complete. Stage 12.2B–12.2E not started. Awaiting owner review and approval.**
