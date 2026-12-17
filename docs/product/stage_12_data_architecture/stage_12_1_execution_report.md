# Stage 12.1 — Profile Extraction (Behaviour-Preserving): Execution Report

Status: **Stage 12.1 implementation complete.** Retail analytical behaviour is unchanged;
all gates below were executed and passed. Stage 12.2 was **not** started.

Baseline: branch `main`, HEAD `a64f3cc473ae25560344d5b08651dd09202e074b`. The working tree
already carried pre-existing, uncommitted Stage 6–9 changes (UI/views, performance, docs,
tests) and untracked files (`assets/`, `reports/`, `src/cbsi/app/theme.py`,
`tests/test_app_performance.py`, `tests/test_app_presentation.py`, `docs/product/`). Those
were preserved untouched. This stage added only the files listed in §2.

---

## 1. Objective and scope

Introduce **typed, immutable `IndustryProfile` and `TargetDefinition` Python structures**,
extract the existing Online Retail II configuration into them from the **actual current
code constants**, and connect the profile to the pipeline through a **narrow, reversible
boundary** — while preserving every analytical result exactly.

This is architecture extraction, not redesign: no new churn model, target algorithm,
clustering, KPI, feature, dependency, or UI. The engine still computes results exactly as
before; what changed is that the retail configuration is now represented as validated,
versioned data.

Authority: `industry_configuration_design.md` §3.2 (profile shape), §4.1–§4.3 (target
contract and pinned retail values), §8 (Online Retail II mapping), §10 (versioning and
provenance).

---

## 2. Files created and modified

### Created

| File | Purpose |
|---|---|
| `src/cbsi/config/_validation.py` | Dependency-free strict validators (text/int/float/tuple, uniqueness, ranges) used by every config dataclass. |
| `src/cbsi/config/target.py` | `TargetDefinition` (16-field contract) and its nested value objects. |
| `src/cbsi/config/profile.py` | `IndustryProfile` (16-field profile) and its component specifications. |
| `src/cbsi/config/retail.py` | Retail base + Online Retail II adapter instances, transcribed from the live constants. |
| `src/cbsi/config/__init__.py` | Public exports for the `cbsi.config` package. |
| `tests/test_config_profiles.py` | 32 focused structure, validation, representation and regression tests. |
| `docs/product/stage_12_data_architecture/stage_12_1_execution_report.md` | This report. |

### Modified (this stage)

| File | Change (narrow, reversible) |
|---|---|
| `src/cbsi/app/pipeline.py` | `AnalysisConfig.prediction_window_days` default now reads `DEFAULT_INDUSTRY_PROFILE.target_definition.prediction_horizon_days`; removed the now-unused `PREDICTION_WINDOW_DAYS` import; added `from cbsi.config import DEFAULT_INDUSTRY_PROFILE`. The value is identical (90), so behaviour is unchanged. |

> Note: `git diff` for `pipeline.py` also shows the pre-existing uncommitted progress-reporter
> work (`ProgressReporter`, `_report`, `progress=` parameters). That code was already in the
> working tree before this stage and was not introduced here.

No protected file was modified. `pyproject.toml`, `uv.lock`, `README.md` and
`data/raw/online_retail_II.xlsx` SHA-256 values are byte-identical to the preflight capture
(§7). No dependency, lockfile, workbook, README, or UI change; nothing was staged,
committed, pushed, reset, cleaned, or stashed.

---

## 3. Typed structures introduced

### 3.1 `IndustryProfile` (16 fields at Stage 12.1; 17 fields after Stage 12.3/12.4)

`id`, `version`, `extends`, `display_name`, `canonical_schema_version`, `active_modules`,
`source_adapters`, `required_fields`, `return_rules`, `duplicate_policy`, `row_disposition`,
`feature_engineering`, `target_definition`, `clustering`, `insights`, `kpis` (plus
`column_recognition`, added later for Stage 12.3/12.4 auto-mapping).

Nested typed components (all `@dataclass(frozen=True)`, no untyped dicts in the contract):

- `SourceAdapterSpec(kind, expected_sheets, column_mapping, description)` with
  `ColumnRename(source_name, canonical_name)` — captures the Excel source and the eight-column
  rename.
- `ReturnRuleSet(cancellation_invoice_prefix, negative_quantity_is_return,
  stores_return_magnitude, description)`.
- `DuplicatePolicy(policy, applied_at, version, description)` — explicit, versioned.
- `RowDispositionBucket(name, report_field, outcome, description)` and
  `RowDispositionTaxonomy(reference, version, buckets, precedence, notes)` — the seven-bucket
  row accounting with precedence.
- `FeatureDefinition(name, definition)` and `FeatureSpec(...)` — numeric/derived/clustering
  features, lifecycle stages, thresholds, transform.
- `SelectionPolicy(...)` and `StabilityPolicy(...)` inside `ClusteringSpec(...)`.
- `InsightSpec(...)` — bands, categories, priorities, risk/opportunity caps, causality guard.
- `KpiRegistryRef(registry, version)` — reference only, never a copy of definitions.

### 3.2 `TargetDefinition` (16 fields)

`definition_version`, `target_kind`, `business_meaning`, `labels`, `eligible_population`,
`observation_cutoff_rule`, `observation_window`, `prediction_horizon_days`,
`required_history`, `data_sufficiency`, `event_or_status_interpretation`,
`gross_vs_net_convention`, `label_availability_and_censoring`, `leakage_prevention`,
`evaluation_requirements`, `provenance`.

Nested typed components: `LabelSpec`, `CutoffRule` (exclusive cutoff enforced by contract),
`HistoryRequirement`, `DataSufficiency`, `EvaluationRequirements`, `ProvenanceRef`.

The retail target is expressed as data (not one universal churn definition). No second
industry or alternative target algorithm is implemented or claimed.

### 3.3 Immutability and shared defaults

Every structure is a frozen dataclass; collections are tuples. The Online Retail II adapter
profile **reuses the base profile's spec objects by reference** (safe because they are
immutable) so the base/child split is represented without duplicating values and without
mutable shared defaults.

---

## 4. Fields and validation rules

Validation runs in `__post_init__`; a malformed profile raises `ValueError` with a
field-oriented message. Representative rules (all exercised by tests):

- Text fields must be non-empty strings; tuples must be non-empty and unique.
- `TargetDefinition` requires exactly one `LabelSpec`, `CutoffRule`, `HistoryRequirement`,
  `DataSufficiency`, `EvaluationRequirements`, `ProvenanceRef` (isinstance-checked).
- `CutoffRule(exclusive=False)` is rejected — the observation cutoff is exclusive by contract.
- `prediction_horizon_days` and all sample counts are positive integers; per-class calibration
  minimum cannot exceed the total minimum; `0 < default_threshold < 1`.
- `IndustryProfile` rejects an empty id/version/display name, `extends == id`, an untupled
  `source_adapters`, empty `active_modules`, and wrong nested component types.
- `RowDispositionTaxonomy` requires unique bucket names and report fields, a precedence that is
  a permutation of the bucket names, and exactly one `eligible` bucket last in precedence.
- `FeatureSpec` requires the numeric definitions to match the numeric feature order exactly and
  enforces `new <= active < lapsing` recency thresholds.
- `SelectionPolicy`/`StabilityPolicy`/`ClusteringSpec`/`InsightSpec` enforce the same bounds as
  the existing engine (e.g. `min_clusters >= 2`, fractions inside the unit interval, ratio > 1,
  `0 < low < 1 < high`).

---

## 5. How the retail configuration was extracted

Every value is **read from the live implementation constants** (imported, never retyped) so
the profile is a transcription, not a re-specification:

| Profile element | Source of truth (imported) |
|---|---|
| `source_adapters` sheets / rename | `cbsi.data.ingestion.EXPECTED_SHEETS`, `SOURCE_TO_CANONICAL` |
| `required_fields` | `cbsi.data.schema.TRANSACTION_COLUMNS` |
| `return_rules` | `cbsi.preprocessing.transactions.CANCELLATION_PREFIX` + verified mask behaviour |
| `duplicate_policy` | `split_transactions` `raw.drop_duplicates()` (policy `collapse_exact`) |
| `row_disposition` | `split_transactions` precedence and `DataQualityReport` field names |
| `feature_engineering` | `cbsi.features.customer` constants and the verified aggregation code |
| `target_definition` | `cbsi.churn.dataset.PREDICTION_WINDOW_DAYS/TARGET_DEFINITION/TARGET_CAVEAT`, `cbsi.churn.calibration` minima, `cbsi.churn.models` threshold policy |
| `clustering` | `cbsi.clustering.models` grids, `preprocessing.CLUSTERING_FEATURES`, `selection.DEFAULT_SELECTION_CRITERIA`, `stability.DEFAULT_STABILITY_CONFIG` |
| `insights` | `cbsi.profiling.insights` bands/categories/priorities and verified `[:3]` caps |
| `kpis` | `cbsi.profiling.kpis` registry (referenced, not copied) |

Verified retail values now represented: target = `inactivity`; `churned` = no eligible
purchase in the 90-day window, `active` = ≥1; horizon 90 days; exclusive cutoff; ≥1
pre-cutoff purchase; calibration minima 30 samples / 10 per class; three contiguous
snapshots with 90-day stride; single-class snapshot raises `InsufficientClassDiversityError`;
gross-purchase inactivity convention; validation selection PR-AUC→ROC-AUC→F1→name; Platt
(sigmoid) calibration; default threshold 0.50; 46 clustering candidates; insight bands
1.20/0.80; 2/3 risk–opportunity caps.

Two details were deliberately **not** encoded rather than invented; both are examined in
detail in §10:

- The "0.10 label-feature floor" appears in exactly one prose sentence of the Stage 12.0
  design (`industry_configuration_design.md` §7) describing "today's exact rules". It is
  **not** a field of any enumerated `InsightSpec` contract, and **no equivalent rule exists
  in the code** (`insights.py` selects signals from fixed per-category templates plus the
  `1.20`/`0.80` bands; there is no deviation ranking and no floor). It is therefore **not**
  represented (§10.1).
- The KPI registry exposes no version constant or versioning mechanism, so
  `KpiRegistryRef.version = "unversioned"` is recorded as an **accurate** description of the
  current implementation rather than a fabricated version (§10.2).

---

## 6. How the pipeline consumes the configuration (integration boundary)

Narrow and reversible: `AnalysisConfig.prediction_window_days` now defaults to
`DEFAULT_INDUSTRY_PROFILE.target_definition.prediction_horizon_days` (value 90, equal to
`PREDICTION_WINDOW_DAYS`). This is the only wiring. The engine still reads its clustering,
feature, insight and cleaning constants from their existing modules, so nothing about results
changes.

Deliberately **not** wired this stage (to avoid a broad dependency-injection redesign and any
behaviour change): the pipeline still does not read `feature_engineering`, `clustering`,
`insights`, `row_disposition`, `duplicate_policy`, `return_rules` or `source_adapters` from the
profile. Those specifications are represented and validated but their consumption is deferred.
The retail profile's `DEFAULT_INDUSTRY_PROFILE` is exported and available for later stages.

---

## 7. Compatibility evidence

### 7.1 Protected files (SHA-256, unchanged)

| File | SHA-256 (preflight = post-stage) |
|---|---|
| `pyproject.toml` | `898fe273f98ec24621044ba4b69655043d9dc533581499a100f29782c681c4e7` |
| `uv.lock` | `fa49b774cdf83ad4bd0d0d2371067d0cf177b8f871fce5e81333b92ca7a91f45` |
| `README.md` | `7be741a389547de062cad7e986858b4261681d60535208d84e6b105817fcdf18` |
| `data/raw/online_retail_II.xlsx` | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` |

### 7.2 Canonical real-workbook run (measured and asserted; test passed)

`tests/test_real_workbook.py` (6 tests) was run against the canonical workbook and passed. It
measured and asserted the exact baselines:

- Workbook SHA-256 equals `bcbe73b3…2f2e980`.
- Raw rows **1,067,371** → eligible purchases **779,425**; excluded **287,946**.
- Raw customer IDs **5,942** → analysis customers **5,878**; invoices **36,969**.
- Monetary total **17,374,804.268**, total quantity **10,513,952.0**, AOV **469.9830741432**.
- Quality funnel: duplicate 34,335, missing-customer 235,151, return 18,390, invalid-price 70;
  the seven mutually-exclusive buckets sum exactly to the input row count.
- Segmentation: KMeans, k=2, all customers assigned, noise 0; insights/KPI references valid.
- Churn/historical reconcile to the test cohort; calibration available; threshold inside (0,1);
  three temporal snapshots; decision distribution sums to the cohort; KPI registry has 17 entries.

Because the assertions are exact equality (or `approx`) and the tests passed, the measured
values equal these baselines. Retail analytical behaviour is unchanged.

### 7.3 New regression test

`test_profile_derived_horizon_is_behaviour_identical` runs the synthetic pipeline twice — once
with the profile-derived default horizon and once with the literal `PREDICTION_WINDOW_DAYS` —
and asserts identical metadata, predictions, segment-churn summary and threshold.

---

## 8. Tests executed and actual results

| Command | Result |
|---|---|
| `pytest tests/test_config_profiles.py -q` | **32 passed** in 7.68s |
| `pytest` (11 relevant suites) | **253 passed** in 37.00s |
| `pytest -q` (full suite) | **526 passed, 6 skipped** in 164.58s (skips are the env-gated real-workbook module) |
| `CBSI_REAL_WORKBOOK=… pytest tests/test_real_workbook.py -q` | **6 passed** in 257.26s |
| `ruff check .` | **All checks passed** |
| `pip check` | **No broken requirements found** |

The full-suite count reflects the pre-existing uncommitted test files already in the working
tree plus the 32 new tests; all pass.

---

## 9. Known limitations and deferred work

- **Profile consumption is partial.** Only the target horizon is read by the pipeline this
  stage. Feature, clustering, insight, cleaning and adapter specifications are represented and
  validated but not yet consumed by the engine.
- **No manifest/`AnalysisRun` persistence.** `industry_config_version`/`target_definition`
  recording is designed (design §10) but not implemented; the profile exists in memory.
- **Value-shape hints not modeled.** The eight-column rename is captured under
  `SourceAdapterSpec.column_mapping`; the illustrative `column_synonyms`/`value_shape_hints`
  recognition config is left to the ingestion slice (Stage 12.3) because no current behaviour
  needs it.
- **KPI registry is "unversioned".** `kpis.py` defines no registry-version constant or field;
  `KpiRegistryRef.version = "unversioned"` is accurate today. Formal versioning (a constant plus
  provenance recording) is deferred (§10.2).
- **"0.10 label-feature floor" not encoded.** It is descriptive design prose, not an approved
  contract field, and the code implements no such rule; reconciling the design wording is
  deferred rather than guessed (§10.1).
- **No other industry is supported or claimed.** The structures can represent other profiles,
  but only the retail inactivity target is implemented.

---

## 10. Architecture clarification (post-review)

This section resolves two documentation-level questions raised in independent Stage 12.1 review.
It is a clarification only; **no Python source, test, dependency, workbook, or analytical
behaviour was changed.**

### 10.1 The "0.10 label-feature floor"

**Exact source.** `industry_configuration_design.md` **§7 "Insight-definition boundaries"**,
final paragraph (the sentence beginning "The **default retail profile** reproduces today's
exact rules…") lists "label-feature selection by largest absolute deviation with a 0.10 floor"
as one of the rules it reproduces. This is the **only** occurrence of `0.10` in the Stage 12.0
insight design.

**Is it a mandatory contract field?** **No.** The design never enumerates the fields of
`InsightSpec`; the profile shape (`industry_configuration_design.md` §3, line 143) lists only
`insights: InsightSpec` and provides no field table — unlike `TargetDefinition`, which has an
explicit 16-row field table in §4.1. There is therefore no approved `InsightSpec` field list
that a "floor" would belong to.

**Is it a proposed design value awaiting approval?** **No.** The clause is phrased as
existing behaviour ("reproduces today's exact rules"), not as a proposed addition.

**Classification:** it is **illustrative/descriptive design prose** (category 3), and it is an
**inaccurate** description of current code — not a requirement to implement. It must not be
read as "option 1" (mandatory) or "option 2" (proposed value).

**Does an equivalent rule exist under another name?** **No.** `src/cbsi/profiling/insights.py`:
- strategy category is chosen by ordered fixed rules (`_strategy_category`, lines 162–182);
- rationale signals come from fixed per-category templates (`_decisive_signals`, lines
  381–408) — there is no ranking by "largest absolute deviation";
- the only thresholds are `HIGH_INDEX_THRESHOLD = 1.20` and `LOW_INDEX_THRESHOLD = 0.80`
  (lines 22–23), applied as inclusive bands (`_level`, `_recency_level`, lines 419–432).

There is no `0.10`, no deviation-magnitude selection, and no "label feature" concept in code.

**Resolution / deferred work.** Do **not** add the floor to `InsightSpec` or to any
calculation. The Stage 12.0 sentence was annotated in place (dated 2026-12-02) to record the
mismatch. Reconciling the design wording — either deleting the clause or, if a deviation-based
signal rule is genuinely wanted, specifying and approving it — is deferred to a later design
revision. Structuring `InsightSpec` to a hypothetical floor would assert behaviour the engine
does not have.

### 10.2 KPI registry version

**Current implementation.** `src/cbsi/profiling/kpis.py` defines:
- `KpiDefinition` (frozen dataclass) with **no** version field;
- `_DEFINITIONS` (tuple) and `KPI_REGISTRY` (dict) — 17 entries (13 `computed`, 4 `future`);
- a uniqueness guard on keys;
- **no** `*_VERSION` constant and **no** versioning mechanism or API.

**Does a version constant exist?** **No.** A codebase-wide search for
`KPI_REGISTRY_VERSION` / registry-version constants returns nothing outside the new
`config` package's own `KpiRegistryRef` field.

**Is `unversioned` accurate?** **Yes.** `KpiRegistryRef(registry="cbsi.profiling.kpis",
version="unversioned")` faithfully describes the registry today.

**Design expectation.** The design assumes a version is available: the profile shape
(`industry_configuration_design.md` §3, line 144) writes `version="..."`; §8 (the `kpis` mapping
row) and ADR-006 (line 243, "referenced by version") describe the registry as versioned. That
machinery does not yet exist, so the reference records the honest state rather than a fabricated
number.

**Deferred work (later stage, not now).** Introduce formal KPI-registry versioning:
1. add a registry-level semantic version constant (e.g. `KPI_REGISTRY_VERSION`), optionally a
   per-definition `version`;
2. bump it on any formula/definition change and test for drift;
3. populate `KpiRegistryRef.version` from that constant and record it in `AnalysisRun` /
   manifest provenance alongside `industry_config_version`;
4. add tests asserting the version is present and stable.
No KPI definition, formula, or count was changed in this stage.

---

## 11. Status classification

| Item | Status |
|---|---|
| Typed `TargetDefinition` (16 fields) with validation | **Implemented + Tested** |
| Typed `IndustryProfile` (16 fields) + nested specs | **Implemented + Tested** |
| Retail base + Online Retail II adapter instances | **Implemented + Tested** |
| Seven-bucket row-disposition taxonomy config | **Implemented + Tested** |
| Duplicate-policy config | **Implemented + Tested** |
| Version/identity/provenance metadata | **Implemented + Tested** |
| Narrow pipeline boundary (target horizon) | **Implemented + Tested** |
| Engine consumption of feature/clustering/insight/cleaning specs | **Designed, not implemented (deferred)** |
| Manifest / `AnalysisRun` provenance persistence | **Planned (later stage)** |
| Ingestion recognition config (`column_synonyms`, `value_shape_hints`) | **Planned (Stage 12.3)** |
| "0.10 label-feature floor" (design prose vs. code) | **Documentation-resolved; not implemented (no such code rule) — deferred (§10.1)** |
| Formal KPI-registry versioning | **Designed/planned (deferred); currently `unversioned` (accurate) (§10.2)** |
| Other industries / alternative churn definitions | **Not started (no claim)** |

---

## 12. Confirmation

- No later stage was started. **Stage 12.2 was not begun.** No new feature or opportunistic
  refactor was undertaken.
- No commit, push, deploy, reset, clean, stash, or history rewrite occurred. Nothing is staged.
- The protected workbook, `README.md`, dependency declarations and `uv.lock` are unchanged.
- Pre-existing working-tree changes and untracked files were preserved.

**Stopping for owner review.**
