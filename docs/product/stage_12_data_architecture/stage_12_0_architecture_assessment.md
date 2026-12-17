# Stage 12.0 — Existing Data Architecture Assessment

Status: design/assessment stage. No code changed. Every claim below was checked against the
repository at `main` @ `a64f3cc` (see `stage_12_0_execution_report.md` for verification).

This document describes **what exists today** (the single-source Online Retail II pipeline) and
separates it from the **proposed** multi-industry architecture described in the sibling documents
(`canonical_data_model.md`, `ingestion_architecture.md`, `industry_configuration_design.md`,
`architecture_decision_records.md`). Statements about current behaviour carry `file:line`
evidence; statements about proposed behaviour are clearly labelled *proposed*.

---

## 1. Repository state at assessment time

- Branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`.
- Working tree carries pre-existing uncommitted Stage 11.2 / 11.2.2 work (19 modified files,
  6 untracked paths). All of it is preserved; none of it was touched by this stage. See the
  execution report for the exact list and mtimes.
- Test suite: **500 tests collected** (`pytest --collect-only`). The offline suite runs
  `pytest -q -m "not slow"`; the real-workbook integration module is opt-in via
  `CBSI_REAL_WORKBOOK`.

## 2. Layered architecture (current)

The application is a strict three-layer pipeline: a source-specific ingestion layer, an
analytics engine that is source-agnostic *after* ingestion, and a presentation layer that only
reads a finished result object.

```mermaid
flowchart TD
  subgraph Source
    XL["online_retail_II.xlsx<br/>sheets: Year 2009-2010, Year 2010-2011"]
  end
  subgraph Ingestion["Ingestion (retail-specific)"]
    ING["data/ingestion.py<br/>load_workbook / load_transactions"]
    SCH["data/schema.py<br/>TRANSACTION_COLUMNS (8)"]
  end
  subgraph Prep["Cleaning & eligibility"]
    SPLIT["preprocessing/transactions.py<br/>split_transactions → purchases + returns + quality report"]
  end
  subgraph Features["Feature engineering"]
    FEAT["features/customer.py<br/>build_customer_features (RFM + behaviours)"]
  end
  subgraph Engine["Analytics engine (post-ingestion, source-agnostic)"]
    CLUS["clustering/*<br/>46 candidates → selection → profiles → insights"]
    CHURN["churn/*<br/>90-day inactivity label → 3 snapshots → LR/RF/GB → Platt → threshold"]
    EDA["eda/*<br/>aggregates + histograms + observations"]
  end
  subgraph Orchestration
    PIPE["app/pipeline.py<br/>run_analysis / analyze_transactions → AnalysisBundle"]
    STATE["app/state.py<br/>cached_analysis (path,size,mtime)"]
    MAIN["app/main.py<br/>st.status progress, session_state"]
    VIEWS["app/views/*<br/>six pages (read bundle only)"]
  end
  XL-->ING-->SCH-->SPLIT
  SPLIT-->FEAT-->CLUS
  SPLIT-->CHURN
  FEAT-->CHURN
  SPLIT-->EDA
  FEAT-->EDA
  CLUS-->PIPE
  CHURN-->PIPE
  EDA-->PIPE
  PIPE-->STATE-->MAIN-->VIEWS
```

### 2.1 Entry points

| Layer | Entry point | File:line |
|---|---|---|
| Ingestion | `load_workbook(path) -> WorkbookLoad` | `src/cbsi/data/ingestion.py:39` |
| Ingestion | `load_transactions(path) -> DataFrame` | `src/cbsi/data/ingestion.py:74` |
| Cleaning | `split_transactions(transactions) -> TransactionSplit` | `src/cbsi/preprocessing/transactions.py:50` |
| Features | `build_customer_features(transactions, as_of, *, returns)` | `src/cbsi/features/customer.py:45` |
| Clustering | `prepare_clustering_features` → `evaluate_*` → `select_best_clustering_result` | `src/cbsi/clustering/{preprocessing,models,selection}.py` |
| Profiling | `build_segment_profiles`, `build_segment_insights` | `src/cbsi/profiling/{segments,insights}.py` |
| Churn dataset | `build_temporal_churn_split` | `src/cbsi/churn/dataset.py:83` |
| Churn models | `evaluate_churn_models`, `select_best_churn_model` | `src/cbsi/churn/models.py:95,115` |
| Calibration | `fit_sigmoid_calibrator`, `predict_decision_probabilities` | `src/cbsi/churn/calibration.py:103,159` |
| Threshold | `select_churn_threshold` | `src/cbsi/churn/models.py:252` |
| EDA | `build_eda_bundle` | `src/cbsi/eda/report.py:64` |
| Orchestration | `run_analysis`, `analyze_transactions` | `src/cbsi/app/pipeline.py:128,144` |
| App state | `cached_analysis`, `source_fingerprint`, `invalidate_stale_analysis` | `src/cbsi/app/state.py:56,39,78` |

## 3. Actual data flow

### 3.1 Ingestion (`src/cbsi/data/ingestion.py`)

- `load_workbook` opens one `pd.ExcelFile`, requires the two literal sheets
  `EXPECTED_SHEETS = ("Year 2009-2010", "Year 2010-2011")` (`:11`), and renames the eight source
  columns via `SOURCE_TO_CANONICAL` (`:19-28`):

  | Source column | Canonical field |
  |---|---|
  | `Invoice` | `invoice_no` |
  | `StockCode` | `stock_code` |
  | `Description` | `description` |
  | `Quantity` | `quantity` |
  | `InvoiceDate` | `invoice_date` |
  | `Price` | `unit_price` |
  | `Customer ID` | `customer_id` |
  | `Country` | `country` |

  Validation is limited to: expected sheets present, expected columns present, sheet not
  empty (`:84-101`). Rows are concatenated in sheet order with **no filtering, deduplication,
  aggregation or return handling** (`:39-46` docstring; `:69`). Invoice dates are parsed per
  sheet with `errors="coerce"` so malformed dates survive ingestion (`:57`). `TRANSACTION_COLUMNS`
  (the canonical 8) live in `src/cbsi/data/schema.py:6-15`.
- Output: `WorkbookLoad(transactions: DataFrame, sheet_summary: DataFrame)` (`:31-36`).

### 3.2 Cleaning and eligibility (`src/cbsi/preprocessing/transactions.py`)

`split_transactions` applies a strict, mutually-exclusive precedence so every input row is
counted exactly once (`:50-117`):
exact duplicate → missing customer id → return/cancellation → invalid date → invalid quantity
→ invalid price → eligible purchase. A row is a return/cancellation when the invoice id starts
with `"C"` **or** quantity `< 0` (`:130-135`); return quantities are stored as absolute units
(`:103`). The result is `TransactionSplit(purchases, returns, report)` where `DataQualityReport`
holds the twelve counts (`input_rows`, `duplicate_rows`, `missing_customer_rows`, `return_rows`,
`invalid_date_/quantity_/price_rows`, `eligible_purchase_rows`, `unusable_return_rows`, plus
`excluded_rows`/`usable_return_rows` properties) (`:15-41`). The exclude/eligible counters form
the mutually-exclusive partition; `unusable_return_rows` and the `excluded_rows`/`usable_return_rows`
properties are **derived diagnostics inside a bucket, not additional partition entries** (see
`ingestion_architecture.md` §6.3). This seven-bucket partition is the **retail profile's**
primary row-disposition taxonomy, not a universal scheme (the generic per-profile contract is in
`ingestion_architecture.md` §6.3). Timezone-aware dates are rejected
rather than stripped (`:150-157`). On the real workbook this yields raw **1,067,371** rows →
**779,425** eligible purchases (verified by `tests/test_real_workbook.py`).

### 3.3 Feature engineering (`src/cbsi/features/customer.py`)

`build_customer_features` aggregates eligible purchases into one row per customer using an
**exclusive** `as_of` cutoff (default = one day after the latest purchase/usable return)
(`:45-126`). Output columns `CUSTOMER_FEATURE_COLUMNS` (`:29-36`):

- Nine numeric features `NUMERIC_FEATURE_COLUMNS` (`:11-21`): `recency_days`, `frequency`
  (= distinct `invoice_no`), `monetary` (= Σ `quantity × unit_price`), `total_quantity`,
  `active_days` (= distinct purchase day), `avg_order_value`, `avg_items_per_invoice`,
  `unique_products` (= distinct `stock_code`), `purchase_span_days`.
- Plus `customer_id`, `tenure_days`, `return_rate` (returned units / purchased units, capped
  at 1.0), `lifecycle_stage` (`New/Active/Lapsing/Dormant`, cut at 90/90/180 days), and `country`
  (modal transaction country) (`:38-41,190-213`).

Every one of these features is retail/RFM-shaped: it presumes invoices, product stock codes,
per-unit prices, physical quantity, and a shipping country.

### 3.4 Segmentation (`src/cbsi/clustering/*`, `src/cbsi/profiling/*`)

- **Inputs:** the nine numeric features, `np.log1p`-transformed then `StandardScaler`-scaled
  (`clustering/preprocessing.py:42-57`). Note clustering treats `recency_days` as strictly
  positive (excludes only `purchase_span_days` from positivity), slightly stricter than the
  feature module.
- **Grid:** `K_VALUES = range(2,11)` K-Means (`n_init=20`, `random_state=42`); nine Agglomerative
  (ward/euclidean); 7 eps × 4 min_samples = 28 DBSCAN → **46 candidates**
  (`clustering/models.py:12-14`).
- **Selection:** internal metrics silhouette (max), Calinski–Harabasz (max), Davies–Bouldin
  (min), competition ranks, eligibility gates `min_clusters=2`, `max_noise_fraction=0.10`,
  `min_cluster_fraction=0.02`, `max_cluster_size_ratio=10.0`, deterministic tie-break
  (`clustering/selection.py:48-53,291-303`). DBSCAN noise (`-1`) is excluded from profiling.
- **Profiling:** 37-column segment summary (identity, dominant country/share, monetary/quantity
  totals, and mean/median/relative-index for all nine features) plus per-customer profiles
  (`profiling/segments.py:58-74`). Relative index = segment mean / non-noise overall mean.
- **Insights:** six strategy categories (`RETENTION, LOYALTY, REACTIVATION, VALUE_DEVELOPMENT,
  CROSS_SELL, ENGAGEMENT`), three priorities, fixed 1.20/0.80 index thresholds, deterministic
  actions/risks/opportunities/rationale (`profiling/insights.py:13-49,128`).
- **KPI registry:** 17 keys — 13 computed, 4 future-measurement (`profiling/kpis.py:80-329`).

### 3.5 Churn (`src/cbsi/churn/*`)

- **Label (retail inactivity proxy):** a customer is churned if they have **no qualifying
  purchase** in the 90-day window after the observation cutoff
  (`dataset.py:13-30,151-169`; `PREDICTION_WINDOW_DAYS=90`, `CHURN_TARGET_COLUMN="churned"`).
  The rule is `~customer_id.isin(future_ids)`; observation mask `invoice_date <= observation_end`,
  prediction mask `observation_end < invoice_date <= prediction_end`. This is explicitly a
  "gross-purchase inactivity proxy, not net-retained revenue."
- **Snapshots:** three contiguous non-overlapping train/validation/test snapshots at 90-day
  stride (`dataset.py:83-95`). Features are the nine numeric features only;
  `tenure_days`, `return_rate`, `lifecycle_stage` are deliberately excluded (`dataset.py:15-20`,
  pinned by `tests/test_churn_as_of.py`).
- **Models:** LogisticRegression (balanced, max_iter 2000), RandomForest (200 trees, balanced,
  `n_jobs=1`), GradientBoosting (100, lr 0.05, depth 2), each `StandardScaler`+classifier,
  `random_state=42` (`models.py:30-41,309-331`). Selection by PR-AUC → ROC-AUC → F1 → name.
- **Calibration:** Platt/sigmoid only, `CalibratedClassifierCV(FrozenEstimator, "sigmoid", cv=None)`
  fitted on validation; unavailable state (raw scores) when <30 samples / single class / <10 per
  class / constant scores (`calibration.py:126-239`).
- **Threshold:** selected on validation to maximize F1 (ties → higher precision → higher
  threshold), default 0.50, **frozen before test**; decision rule `score >= threshold`
  (`models.py:252-298`; `README.md` §Churn calibration).
- **Retail assumption:** requires `TRANSACTION_COLUMNS`, positive quantity/price, one customer
  per invoice; invoices prefixed `"C"` are cancellations and rejected (`dataset.py:200`). There is
  no subscription/cancellation concept.

### 3.6 EDA (`src/cbsi/eda/*`)

`build_eda_bundle(transactions, split, features, *, source_sheet_summary)` (`report.py:64`)
produces an `EdaBundle` (`report.py:43-61`) of read-only presentation aggregates: overview,
purchase/return totals, monthly activity, customer statistics, repeat/lifecycle/return
breakdowns, country and product summaries + concentration, stock-code formats, quality
breakdown/checks, observations, and six histograms
(`recency_days, frequency, monetary, tenure_days, return_rate, purchase_value`). All column
shapes are retail-specific (stock codes, invoices, quantity, country, returns).

## 4. Orchestration, result object, and caching

- `analyze_transactions` (`pipeline.py:144`) runs: split → temporal churn split → current +
  historical features → `_analyze_segments` (×2) → churn model grid → Platt calibration →
  threshold → validation/test metrics → predictions/segment-churn/decision/overlap →
  metadata + temporal summary → EDA → `AnalysisBundle` (`pipeline.py:151-267`). Progress messages
  are emitted at real stage boundaries (`pipeline.py:134,151,159-162,165,243`) and pinned by
  `tests/test_app_performance.py:94-120`.
- `AnalysisBundle` is a frozen dataclass (`pipeline.py:108-125`) with fields: `config`,
  `metadata` (`AnalysisMetadata`), `current`/`historical` (`SegmentationAnalysis` = selection +
  profiles + insights), `churn_split`, `churn_selection`, `churn_decision`, `test_metrics`,
  and the tables `predictions`, `scored_customers`, `feature_importance`, `segment_churn`,
  `decision_distribution`, `customer_overlap`, `temporal_summary`, `eda`.
- **Boundary contract:** views consume only the `AnalysisBundle` and exported constants; there is
  no UI→model call (`customerlens_product_ux_spec.md` §1.3, §14.4). This is the single most
  reusable architectural property for multi-industry support: every page reads a finished bundle.
- **Caching (`state.py`):** `@st.cache_data(max_entries=2, show_spinner=False)` keyed on
  `(resolved_path, size, mtime_ns)` via `source_fingerprint` (`:39-57`); the profile sink travels
  on a `ContextVar` so it never enters the key (`:16-18`); `clear_analysis` and
  `invalidate_stale_analysis` drop stale results when the file changes (`:70-90`).

## 5. Source-to-feature-to-output dependency map

```mermaid
flowchart LR
  A["Invoice/StockCode/Description/Quantity/<br/>InvoiceDate/Price/Customer ID/Country"] --> B["canonical 8 transactions"]
  B --> C["purchases (eligible) + returns"]
  C --> D["per-customer features<br/>recency, frequency, monetary,<br/>quantity, active_days, unique_products, ..."]
  D --> E["clustering (9 features, log1p+scale)"]
  D --> F["churn label (90-day inactivity) + LR/RF/GB"]
  C --> G["EDA aggregates"]
  E --> H["segment profiles, insights, KPIs"]
  E --> I["segment_churn"]
  F --> I
  F --> J["predictions, scored_customers,<br/>decision_distribution, feature_importance"]
  G --> K["EdaBundle"]
  H --> L["AnalysisBundle"]
  I --> L
  J --> L
  K --> L
  L --> M["six dashboard pages (read-only)"]
```

| Final output | Upstream features | Retail-specific inputs it depends on |
|---|---|---|
| `random`/`robust` customer segments | 9 numeric features | quantity, unit_price, stock_code, invoice, country |
| Segment profiles & insights | summary indices of 9 features | monetary/quantity/country |
| Churn predictions | 9 numeric features + 90-day inactivity label | purchase dates per customer |
| `segment_churn` | cluster id + churn probability | — |
| `feature_importance` | model coefficients/importances | — |
| EDA tables/histograms | raw + cleaned transactions + features | stock_code, country, returns |

## 6. Reusable vs. Online-Retail-II-specific

| Component | Classification | Why |
|---|---|---|
| `AnalysisBundle` + view boundary | **Reusable (keep)** | Views already read only a finished bundle. |
| `cached_analysis` / fingerprint / progress | **Reusable (keep)** | Source-agnostic once a canonical DataFrame exists. |
| `split_transactions` precedence + quality report | **Reusable, retail-biased** | The precedence and reporting are general; the `"C"`-prefix and negative-quantity return detection are retail conventions. |
| Customer features (RFM) | **Retail-specific** | Presumes invoices, stock codes, per-unit price, physical quantity, country. |
| Clustering engine (grid/selection/stability) | **Reusable, feature-agnostic** | Operates on any numeric feature matrix; only the nine-feature input list is retail. |
| Profiling / insights / KPIs | **Reusable engine, retail definitions** | Index/label mechanics are generic; the nine features and dominant-country are retail. |
| Churn label/fabric | **Retail-specific (must be pluggable)** | Hard 90-day inactivity; no cancellation/subscription concept. |
| EDA bundle | **Retail-specific** | Stock-code/invoice/quantity/country/returns shapes. |
| Two-sheet workbook + 8-column rename | **Source-specific** | Hard-coded sheet names and column map. |

## 7. Current limitations relevant to multi-industry support

1. **Single hard-coded source.** `EXPECTED_SHEETS` and `SOURCE_TO_CANONICAL` are literals; any
   other workbook fails. `.xlsx` only (`state.py:42-49`).
2. **Retail-only feature model.** No way to express subscription MRR, cancellations, usage
   events, or non-transactional customers. A non-retail dataset cannot be analysed at all.
3. **One universal churn definition.** 90-day purchase inactivity is baked into the dataset
   builder; there is no cancellation/non-renewal target and no per-industry observation/prediction
   windows.
4. **No persistence/provenance.** Results live only in `st.session_state` + `st.cache_data`; there
   is no import manifest, no schema version, no mapping record. Reproducing "how this number was
   derived" relies on the file fingerprint alone.
5. **No ingestion UX.** There is no column mapping, schema inspection, validation preview, or
   import confirmation — the path text box plus a fixed expectation is the whole ingestion flow.
6. **No tenancy/auth/storage.** Single-user, single-dataset, in-memory (deliberate per the UX
   spec non-goals; must be designed-for, not built-now).
7. **Mixed-type identifiers.** Stock codes mixing ints and strings force Arrow stringification
   downstream (handled in presentation, but a canonical model should type identifiers explicitly).

Each limitation is addressed by name in the design documents; none is fixed in this stage.

## 8. What this stage changes

Nothing in `src/`. Stage 12.0 only adds this documentation package. The existing pipeline,
its outputs (verified by the real-workbook SHA `bcbe73b3…` and the exact counts in §3.2), the
caching contract, the six pages, and all uncommitted work remain exactly as they were.

Terminology note: because this document describes *today's code*, it speaks of
transactions, invoices and stock codes directly. In the **proposed** canonical model, those
are the **optional commerce business-domain module** that today's engine happens to consume —
not a universal requirement. A future non-commerce business would use a different module
rather than fabricate transactions; see `canonical_data_model.md` §2.
