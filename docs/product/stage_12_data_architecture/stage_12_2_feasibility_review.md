# Stage 12.2 — Profile-Driven Ingestion Integration: Read-Only Feasibility and Implementation Planning Review

- **Document type:** Read-only feasibility and planning review (no implementation)
- **Project:** CustomerLens — Behavioural Segmentation & Predictive Customer Intelligence
- **Stage:** 12.2 (precedes any implementation)
- **Date:** 2026-12-02
- **Inputs accepted:** Stage 12.0 architecture set (6 documents) and Stage 12.1 execution report
- **Repository:** `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform`
- **Branch / HEAD at review time:** `main` / `a64f3cc473ae25560344d5b08651dd09202e074b`

> **IMPLEMENTATION NOT STARTED.** This document is a feasibility and planning artefact only.
> No Python source, tests, configuration, dependencies, `pyproject.toml`, `uv.lock`, workbook,
> README, UI, existing architecture document, or any other file has been created or modified
> by this review other than this single report. No analysis was executed to produce it; every
> numeric baseline quoted below is a *value recorded in prior baselines or encoded in the test
> suite*, not a value freshly measured in this review (file hashes and repository state, by
> contrast, **were** measured read-only during this review — see §1).

---

## 1. Preflight and read-only attestation

Repository state was captured read-only before any other action. Values below were **measured
in this review**.

| Check | Result |
|---|---|
| Current branch | `main` |
| HEAD commit | `a64f3cc473ae25560344d5b08651dd09202e074b` |
| Staged changes (`git diff --cached --name-only`) | *empty* |
| Report collision check | `stage_12_2_feasibility_review.md` **absent** before writing (no collision) |

**Protected-file SHA-256 (measured this review, byte-identical to the Stage 12.1 baseline):**

| File | SHA-256 |
|---|---|
| `pyproject.toml` | `898fe273f98ec24621044ba4b69655043d9dc533581499a100f29782c681c4e7` |
| `uv.lock` | `fa49b774cdf83ad4bd0d0d2371067d0cf177b8f871fce5e81333b92ca7a91f45` |
| `data/raw/online_retail_II.xlsx` | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` |
| `README.md` | `7be741a389547de062cad7e986858b4261681d60535208d84e6b105817fcdf18` |

The working tree already contained the accumulated, uncommitted Stage 9.x–12.1 work (modified
`src/`, `tests/`, `README.md`, `.streamlit/config.toml`; untracked `src/cbsi/config/`,
`docs/product/`, `reports/`, `assets/`, several `tests/test_*.py`, and the two review ZIPs) at
the start of this review. That state was **preserved untouched**; this review added exactly one
new file (this report) and staged nothing.

---

## 2. Authority inputs reviewed

All seven Stage 12.0 / 12.1 documents were read in full:

1. `stage_12_0_architecture_assessment.md` — current three-layer state, entry points, §7 gaps.
2. `canonical_data_model.md` — `cbsi-canonical/1.0.0`, foundation vs modules, §4.3 line identity, §4.3.1 duplicate policy, §4.5 return convention, §5 decimal money, §6 tz-naive timestamps, §9 schema versioning.
3. `ingestion_architecture.md` — §4 fourteen-step gated flow (gates at 6, 9→12, 12); §5 mapping; §6.1 severity model; §6.2 rule catalogue; §6.3 two-layer row accounting; §6.6 `DataQualityReport` relation; §7.1 `ImportManifest`; §7.2 `AnalysisRun`; §7.3 seven-component `identity_key`; §7.5 cache-vs-manifest.
4. `architecture_decision_records.md` — ADR-001 adapter seam; ADR-002 foundation+modules; ADR-003 externalised `TargetDefinition`; ADR-004 gated flow; ADR-005 immutable manifest/content hash; ADR-006 existing stack + dataclass profiles + KPI "referenced by version"; ADR-007 decimal + tz; ADR-008 byte-identical hash-gated (BCBE) acceptance; ADR-009 no new deps; ADR-010 prod concerns deferred; ADR-011 scoped line identity; ADR-012 manifest/`AnalysisRun` split; ADR-013 duplicate policy.
5. `industry_configuration_design.md` — §3 profile shape (`insights`, `kpis: KpiRegistryRef`); §4.1 sixteen-field `TargetDefinition`; §4.3 pinned retail target; §5 features; §6 clustering; §7 insight boundaries; §8 Online Retail II mapping table; §10 versioning.
6. `stage_12_0_execution_report.md` — corrections A–H/1–8 and §10 recommended sequence (12.1 profile → 12.2 canonical boundary + adapter → 12.3 CSV/Excel read-only → 12.4 mapping + validation UX → 12.5 provenance + manifest).
7. `stage_12_1_execution_report.md` — implementation complete; §5 extraction table and the two "not encoded" notes; §6 narrow boundary (only target horizon is consumed); §7 baselines; §8 test results; §9 limitations; §10 clarifications (0.10 label-feature floor = illustrative/inaccurate prose, no code rule; KPI registry `unversioned` is accurate — no version mechanism exists).

The governing constraint carried from these documents: the shared analytics engine must remain
**byte-identical** on the Online Retail II workbook across any Stage 12.2 change (ADR-008), and the
retail behaviour already verified must be preserved exactly.

---

## 3. Current implementation inspection (source evidence)

All inspection was static (file reads and `grep`). No module was imported, no analysis run.

### 3.1 Configuration layer — complete and validated, but not yet consumed for ingestion

- `src/cbsi/config/profile.py` defines frozen-dataclass specs: `SourceAdapterSpec`, `ReturnRuleSet`,
  `DuplicatePolicy`, `RowDispositionBucket`/`RowDispositionTaxonomy`, `FeatureSpec`,
  `ClusteringSpec`, `InsightSpec`, `KpiRegistryRef`, and the 16-field `IndustryProfile`. Every
  field is validated in `__post_init__` (e.g. duplicate policy restricted to
  `("collapse_exact","preserve_all")`; taxonomy precedence must be a permutation with exactly one
  `eligible` bucket last; index thresholds must satisfy `0 < low < 1 < high`).
- `src/cbsi/config/target.py` defines the 16-field `TargetDefinition` and its nested `LabelSpec`,
  `CutoffRule` (exclusive-only), `HistoryRequirement`, `DataSufficiency`, `EvaluationRequirements`,
  `ProvenanceRef`.
- `src/cbsi/config/retail.py` assembles `RETAIL_BASE_PROFILE` (`extends=None`, `source_adapters=()`)
  and `ONLINE_RETAIL_II_PROFILE` (`extends="retail.base"`, one `excel` adapter). The adapter reuses
  the base spec objects by reference; module-level drift guards assert base lineage and horizon
  consistency.
- `src/cbsi/config/_validation.py` provides dependency-free validators.
- `src/cbsi/config/__init__.py` re-exports the public surface, including `DEFAULT_INDUSTRY_PROFILE`.

**Key observation:** the configuration is a faithful, complete *description* of the existing
behaviour. It is **not** on the execution path for ingestion or cleaning; see §3.2–§3.4.

### 3.2 Ingestion — hard-coded, not profile-driven

- `src/cbsi/data/ingestion.py:11` — `EXPECTED_SHEETS = ("Year 2009-2010", "Year 2010-2011")`.
- `src/cbsi/data/ingestion.py:19` — `SOURCE_TO_CANONICAL` is a module-level dict.
- `load_workbook` (`:39`) opens the Excel file, `_validate_sheets` (`:84`) enforces the two sheet
  names, and `_read_sheet` (`:92`) checks required columns, concat-preserves sheet order, renames,
  and coerces `invoice_date` with `pd.to_datetime(errors="coerce")`.
- These module constants are asserted **equal** to the profile adapter in
  `tests/test_config_profiles.py:114-121`, but the loader never reads `DEFAULT_INDUSTRY_PROFILE`.
  The equality is a test-time guard, not a runtime linkage.

### 3.3 Preprocessing — hard-coded precedence, matching the taxonomy by test only

- `src/cbsi/preprocessing/transactions.py:12` — `CANCELLATION_PREFIX = "C"`.
- `split_transactions` (`:50`) applies, in order: `raw.drop_duplicates()` (`:69`, **before** numeric
  coercion), then missing-customer, return/cancellation, invalid-date, invalid-quantity,
  invalid-price, eligible. Returns keep absolute quantity; `unusable_return_rows` is a nested
  sub-count of `return_rows`.
- `DataQualityReport` (`:16`) is a fixed 9-field dataclass. Its field names match the seven
  `RETAIL_ROW_DISPOSITION` buckets plus `unusable_return_rows`; this is checked by
  `tests/test_config_profiles.py:156-159`, again as a guard rather than a runtime dependency.
- The masks are defined in code (`_cancellation_or_return_mask`, `:130`), not read from
  `profile.return_rules` or `profile.duplicate_policy`.

### 3.4 Pipeline — one profile value consumed, nothing else

- `src/cbsi/app/pipeline.py:48` imports `DEFAULT_INDUSTRY_PROFILE`.
- `AnalysisConfig` (`:63`) sets `prediction_window_days` (`:69-70`) to
  `DEFAULT_INDUSTRY_PROFILE.target_definition.prediction_horizon_days`. **This is the only point
  where the profile reaches execution** (confirmed by Stage 12.1 §6 and unchanged here).
- `run_analysis` (`:130`) → `load_workbook` → `analyze_transactions` (`:146`); the latter calls
  `split_transactions`, temporal split, features, segmentation (×2), churn training/calibration/
  threshold, EDA, and returns a frozen `AnalysisBundle` (`:111`).
- No manifest, run record, content hash, mapping digest, parsing digest, or identity value is
  produced or stored on the bundle.

### 3.5 App state and caching — fingerprint is path/size/mtime, not content

- `src/cbsi/app/state.py:39` — `source_fingerprint` returns `(path, size, mtime_ns)`; requires
  `.xlsx`, rejects non-files, resolves strictly.
- `cached_analysis` (`:57`) is `@st.cache_data(max_entries=2)` (`:56`) keyed on those three
  values, and re-checks the fingerprint before and after calling `run_analysis`. A same-size,
  same-mtime content change would evade detection; the design's content-hash identity (§7.3) is not
  present.
- `clear_analysis` (`:70`) and `invalidate_stale_analysis` (`:78`) drop results and explorer/
  stability selections when the fingerprint changes.
- `src/cbsi/app/main.py` displays the cache basis verbatim in the UI
  ("cached by workbook path, size and modification time"), so any change to the caching basis must
  update that caption and the associated AppTest expectations.

### 3.6 Provenance / identity search — null result in production code and tests

A `grep` for `ImportManifest|AnalysisRun|identity_key|mapping_digest|parsing_digest|content_hash|
hashlib|sha256` across `src/` matched **only** `canonical_schema_version` (a single string field in
`config/profile.py` and its assignment in `config/retail.py`). Across `tests/` the same search
matched only: the `provenance` field of `TargetDefinition` (`test_config_profiles.py:246-247,303`),
"sheet provenance" diagnostics in the EDA tests, and the standalone SHA-256 fixture used by
`test_real_workbook.py:24,46-51` to pin the canonical workbook. There is **no** import manifest,
no `AnalysisRun`, no `identity_key`, no `mapping_digest`, no `parsing_digest`, and no content-hash
cache identity anywhere in the product. This is the single largest gap in the Stage 12 design.

### 3.7 Test coverage map (for the compatibility gates)

| Area | Test(s) | What it pins |
|---|---|---|
| Profile shape/lineage | `test_config_profiles.py` | 16-field profile/target; base/adaptor lineage; immutability; adapter equals `EXPECTED_SHEETS`/`SOURCE_TO_CANONICAL`; taxonomy equals `DataQualityReport` fields; feature/clustering/insight constants equality; horizon wiring |
| Ingestion | `test_data_ingestion.py` | two-sheet concat order, canonical columns, date parsing, returns/missing-customer preservation, missing-sheet/column/header-only rejection, malformed-date preservation |
| Preprocessing | `test_preprocessing.py`, `test_data_quality.py` | precedence, dedup-before-coercion, return magnitude, nested unusable-return count, additivity (`Σ top-level = input_rows`), tz-naive rejection |
| Pipeline | `test_app_pipeline.py`, `test_returns_pipeline.py` | cohort reconciliation, leakage prevention, determinism, input non-mutation, exact historical join, error boundaries |
| Workbook (opt-in) | `test_real_workbook.py` | canonical SHA-256 and the full reconciled funnel (raw 1,067,371 → eligible 779,425; duplicates 34,335; missing-customer 235,151; returns 18,390; invalid-price 70; metadata monetary 17,374,804.268) |
| App/cache | `test_app.py`, `test_app_stability_noise.py`, `test_app_performance.py`, `test_app_presentation.py` | cache isolation + fingerprint invalidation, stale-source clearing, error surfacing, page rendering |

The suite already contains the byte-identity gates required by ADR-008, so behaviour preservation
during 12.2 is **verifiable**, not merely asserted.

---

## 4. Baseline behaviour and invariants (the compatibility contract)

These are the invariants any Stage 12.2 change must preserve. Values are those **encoded in the
test suite / recorded in prior baselines**, not re-measured here.

1. **Row funnel (Online Retail II).** raw `1,067,371`; duplicates `34,335`; missing-customer
   `235,151`; returns `18,390`; invalid-price `70`; eligible `779,425`; `Σ top-level = input_rows`
   (`test_real_workbook.py:58-87`).
2. **Analysis metadata (as recorded).** raw customers `5,942`; analysis customers `5,878`; invoices
   `36,969`; monetary `17,374,804.268`; total quantity `10,513,952.0`; AOV `469.9830741432`.
3. **Cleaning semantics.** Exact-row dedup **before** numeric coercion; cancellation prefix `"C"`
   **or** negative quantity ⇒ return; usable returns stored as absolute quantity; strict precedence
   duplicate → missing → return → invalid-date → invalid-quantity → invalid-price → eligible;
   `unusable_return_rows` nested under `return_rows`.
4. **Canonical schema.** `TRANSACTION_COLUMNS` fixed order; `cbsi-canonical/1.0.0`.
5. **Target / split.** 90-day exclusive-cutoff inactivity target; three contiguous snapshots at
   90-day stride; test scored once; threshold frozen on validation.
6. **Determinism.** Pipeline deterministic and input-non-mutating (`test_app_pipeline.py:165-179`).
7. **Cache basis.** `(path, size, mtime_ns)` at present.
8. **No new dependencies** (ADR-009; `pyproject.toml`/`uv.lock` unchanged at hashes in §1).

---

## 5. Workstream evaluation A–G

The 12.2 scope ("Profile-Driven Ingestion Integration") was decomposed into seven workstreams.
Each lists its feasibility sub-questions and their answers grounded in §3. Verdicts are
**FEASIBLE**, **FEASIBLE (guarded)**, or **NET-NEW / DEFER**.

### A. Profile resolution and dependency injection
*Sub-questions:* Is there a single, hashable profile object to thread through? Can it reach the
pipeline without breaking `AnalysisConfig` equality or the cache? Do callers construct config
positionally?

- `IndustryProfile` is a frozen dataclass built only from tuples/enums and other frozen dataclasses,
  so instances are hashable — usable as a config field or cache key component.
- `AnalysisConfig` is frozen; all observed callers pass `config=` by keyword (e.g.
  `tests/test_app_pipeline.py`, `test_config_profiles.py`), so appending a `profile` field with a
  default is source-compatible.
- The pipeline already imports `DEFAULT_INDUSTRY_PROFILE`, so introducing it as an explicit input
  is a refactor of an existing edge, not a new dependency.

**Verdict: FEASIBLE.** Recommendation: inject via an `AnalysisConfig.profile:
IndustryProfile = DEFAULT_INDUSTRY_PROFILE` field (keyword), leaving the default behaviour identical.

### B. Source-adapter seam and workbook loading
*Sub-questions:* Are the adapter's sheets/mapping exactly the hard-coded values? Can the loader read
them without changing order, rename or date-coercion semantics? Does it generalise to future sources?

- `RETAIL_SOURCE_ADAPTER.expected_sheets == EXPECTED_SHEETS` and its `column_mapping` equals
  `SOURCE_TO_CANONICAL` (asserted `test_config_profiles.py:114-121`), so switching the loader's
  source from module constants to `profile.source_adapters[0]` is value-preserving.
- `load_workbook` already encapsulates validate → read → concat → rename → select; parameterising
  the sheet list, mapping and `kind` is a mechanical refactor.
- The seam is exactly ADR-001; multi-adapter dispatch is a later concern, not required for 12.2.

**Verdict: FEASIBLE.** Must preserve sheet concat order and the exact `invoice_date` coercion point.

### C. Column mapping and required-field validation
*Sub-questions:* Is required-field validation using `profile.required_fields`? Where must the
mapping be enforced?

- `_read_sheet` currently validates presence against `TRANSACTION_COLUMNS` (module constant), not
  `profile.required_fields`; profile and schema are equal today (`retail.py` sets
  `required_fields=TRANSACTION_COLUMNS`), so substitution is safe.
- The mapping (`SOURCE_TO_CANONICAL`) must be applied identically; canonical names are also checked
  for uniqueness by `SourceAdapterSpec`.

**Verdict: FEASIBLE (guarded).** Guard: assert `profile.required_fields` equals the canonical
columns before use, so a malformed profile fails loudly rather than silently reordering columns.

### D. Return and duplicate policy enforcement
*Sub-questions:* Is `collapse_exact` literally `drop_duplicates()` at the current point? Are the
return masks equivalent to the profile rules? Can we parameterise without changing counts?

- `RETAIL_DUPLICATE_POLICY.policy == "collapse_exact"` with
  `applied_at="preprocessing.split_transactions raw.drop_duplicates"`; the code applies
  `raw.drop_duplicates()` at `transactions.py:69` **before** coercion. Wiring the policy must keep
  it at that exact point — moving dedup after coercion would merge distinct raw rows and change
  `duplicate_rows`.
- `RETAIL_RETURN_RULES` (`prefix="C"`, `negative_quantity_is_return=True`,
  `stores_return_magnitude=True`) match `_cancellation_or_return_mask` (`:130`) and the `abs()`
  return storage.

**Verdict: FEASIBLE (guarded).** Guard: the cleaning function should branch on the profile's
`policy`/rules but reproduce the identical predicates; the real-workbook funnel test is the gate.

### E. Row-disposition taxonomy and quality-report reconciliation
*Sub-questions:* Are the report fields exactly the taxonomy buckets plus the nested sub-count? Should
the report be generated dynamically or kept fixed and validated?

- `DataQualityReport` has exactly the nine fields the taxonomy's seven buckets + `unusable_return_rows`
  imply (`test_config_profiles.py:136-159`).
- Dynamic column generation would change the dataclass surface used throughout the pipeline, EDA and
  UI, and is not required to "make ingestion profile-driven".

**Verdict: FEASIBLE (keep fixed; validate).** Recommendation: retain the fixed dataclass and add a
runtime assertion that its fields equal the profile taxonomy's `report_field` set and that precedence
matches — turning today's test-only guard into a construction-time guarantee. Avoid dynamic columns.

### F. Provenance, identity and import manifest
*Sub-questions:* Does any of this exist? What does the design require? What is the minimal additive
footprint?

- **Nothing exists** (§3.6): no `ImportManifest`, `AnalysisRun`, `identity_key`, `mapping_digest`,
  `parsing_digest`, or `content_hash`.
- The design (`ingestion_architecture.md` §7.1–§7.3; ADR-005/011/012) requires an immutable manifest
  with a seven-component `identity_key = SHA-256(deterministic serialisation of {content_hash,
  kind+adapter, dataset_selection, canonical_schema_version, industry_config_version,
  mapping_digest, parsing_digest})`, separate from a per-run `AnalysisRun`; analysis-only config is
  excluded from identity.
- This is **net-new** and substantial: deterministic serialisation, content hashing (a full-file
  pass over a ~40 MB workbook), digest derivation for mapping and parsing, and a cache-key migration.

**Verdict: NET-NEW / DEFER.** This is the bulk of the remaining Stage 12 effort. The Stage 12.0
sequence places it at **12.5**, after 12.2–12.4. 12.2 should at most introduce *interface stubs* or
explicitly defer it (see §8, §9-UD1).

### G. Compatibility hardening (caching, duplicated constants, dashboard, tests)
*Sub-questions:* Does the cache use content identity? Are feature/clustering/insight constants
duplicated in the profile? What gates protect identity?

- Cache identity is path/size/mtime (§3.5); the UI caption states this explicitly and AppTests pin
  it. Any migration to content-hash identity is behavioural (cache invalidation timing) and belongs
  with the manifest workstream (F).
- Feature thresholds (`features/customer.py`), clustering grid (`clustering/models.py`) and insight
  bands (`profiling/insights.py`) are transcribed into the profile and asserted equal; they are
  *analytics* constants, not ingestion constants.
- The suite already provides the byte-identity gates (§3.7).

**Verdict: FEASIBLE (scope discipline).** For 12.2, keep cache basis and analytics constants
unchanged; source only the *ingestion/cleaning/row-accounting* specs from the profile. De-duplicating
analytics constants and migrating the cache belong to F / later stages.

---

## 6. Compatibility risk analysis versus the recorded baseline

Severity: **L** = low, **M** = medium, **H** = high. All mitigations are test-gated by §3.7.

| ID | Risk | Sev | Why it matters | Mitigation |
|---|---|---|---|---|
| R1 | Adapter values diverge from hard-coded loader values | L | Counts/columns change | Equality already asserted; add runtime assertion before use |
| R2 | Dedup moved after numeric coercion | M | `duplicate_rows` and eligible counts change | Keep `drop_duplicates()` at `transactions.py:69`; funnel test gate |
| R3 | Return predicate drift | L | Return/eligible counts change | Parameterise but reproduce identical prefix-OR-negative logic |
| R4 | Row-accounting fields reordered/renamed/dynamic | M | Breaks `AnalysisMetadata`, EDA, UI, metadata-equality tests | Keep fixed 9-field dataclass; validate against taxonomy |
| R5 | `AnalysisConfig` change breaks equality/caching/callers | L | Config equality and cache keys | Add profile field with default; keyword construction; frozen+hashable |
| R6 | Adding fields to frozen `AnalysisBundle` breaks construction/equality tests | L | Bundle is built by keyword; deepcopy used in AppTests | Add fields as keyword defaults; audit equality/repr expectations |
| R7 | Profile-driven analytics constants drift | M | Determinism / selection changes | Do **not** re-source analytics constants in 12.2 |
| R8 | Content-hash cache migration changes invalidation/perf | M | UX behaviour + extra file pass | Defer to F/12.5; keep path/size/mtime in 12.2 |
| R9 | Analysis accidentally changed to "fix" a profile inconsistency | H | Violates ADR-008 byte-identity | Hard rule: 12.2 is value-preserving; any intended behaviour change is out of scope and must be a separately approved stage |

**Overall compatibility risk for the 12.2 core (A–E): LOW–MODERATE**, dominated by scope discipline
(R4, R7, R9) rather than technical difficulty. Provenance (F) carries the schedule risk, not the
correctness risk.

---

## 7. Architecture gap matrix

Design requirement (source) → current state → gap → workstream → risk.

| Capability | Design requirement | Current state (evidence) | Gap | WS | Risk |
|---|---|---|---|---|---|
| Profile-driven source selection | Select adapter from profile (ADR-001; ingestion §4–§5) | Hard-coded `EXPECTED_SHEETS`/`SOURCE_TO_CANONICAL` (`ingestion.py:11,19`) | Loader ignores profile | A,B | L |
| Profile-driven mapping & required fields | Map + validate from profile (§5) | Validates against `TRANSACTION_COLUMNS`, module mapping (`ingestion.py:92`) | Not profile-sourced | C | L |
| Profile-driven cleaning rules | Return/duplicate rules from profile (§6.2; ADR-013) | Hard-coded prefix/precedence/dedup (`transactions.py:12,50,69,130`) | Rules descriptive only | D | M |
| Row-disposition contract | Two-layer mutually-exclusive accounting (§6.3) | Fixed `DataQualityReport`, test-only taxonomy guard (`transactions.py:16`; `test_config_profiles.py:156`) | No runtime linkage | E | M |
| `ImportManifest` | Immutable manifest w/ content hash (ADR-005; §7.1) | **Absent** | Net-new | F | — |
| `AnalysisRun` | Separate per-run record (§7.2; ADR-012) | **Absent** | Net-new | F | — |
| `identity_key` (7 components) | Deterministic SHA-256 identity (§7.3) | **Absent** | Net-new | F | — |
| Mapping/parsing digests | Digest inputs to identity (§7.3) | **Absent** | Net-new | F | — |
| Content-hash cache identity | Cache keyed by content (§7.5) | `(path,size,mtime)` (`state.py:39,57`) | Net-new migration | F,G | M |
| Profile version in results | Analysis-run provenance (§7.2, §10) | Only `ProvenanceRef` string inside target (`target.py`) | Not surfaced | F | L |
| Feature/clustering/insight/target constants | Sourced from profile (§5,§6,§7) | Duplicated; asserted equal (`config/retail.py`; tests) | Analytics still hard-coded | G | M |

---

## 8. Recommended implementation sequencing (candidate subdivisions 12.2A–12.2E)

The five subdivisions advance the seven workstreams. Each ends at a green test run with the
real-workbook funnel and metadata unchanged (ADR-008 gate) before the next begins.

| Sub-stage | Workstreams | Scope | Exit gate |
|---|---|---|---|
| **12.2A** | A, B | Thread `IndustryProfile` into the pipeline (default `DEFAULT_INDUSTRY_PROFILE`); loader reads sheets/mapping/required-fields from the selected adapter. No value change. | Full suite + real-workbook SHA/counts unchanged; `test_config_profiles` identity tests unchanged |
| **12.2B** | D | Source return/duplicate policy from `profile.return_rules`/`duplicate_policy`; keep dedup at `transactions.py:69` pre-coercion and identical predicates. | Funnel identical (duplicates 34,335; returns 18,390; eligible 779,425) |
| **12.2C** | E | Assert `DataQualityReport` fields/precedence equal the profile taxonomy at construction; keep the fixed dataclass (no dynamic columns). | Additivity test + existing `test_config_profiles` guard both pass |
| **12.2D** | G (ingestion-relevant subset) | Runtime guard that `profile.required_fields == TRANSACTION_COLUMNS`; document that analytics constants and cache basis are intentionally *not* re-sourced in 12.2. | No change to feature/clustering/insight numerics or cache behaviour |
| **12.2E** | F (interface or deferral) | **Owner decision required (UD1):** either add `ImportManifest`/`AnalysisRun` dataclasses + content-hash identity (additive, no analytics change), **or** formally defer provenance to the existing 12.5 slot. | If implemented: manifest unit tests + unchanged analysis; if deferred: written deferral accepted |

Rationale for ordering: A→B establish the profile as the single ingestion source with zero value
change; C hardens the row contract; D locks scope boundaries; E is last because it is the only piece
that could plausibly expand into 12.5. Each of A–C is independently shippable and reversible.

---

## 9. Unresolved decisions requiring owner input

| ID | Decision | Options | Recommendation |
|---|---|---|---|
| UD1 | Does 12.2 include provenance/manifest, or does it stay at 12.5? | (a) implement in 12.2E; (b) defer to 12.5 | **Defer to 12.5**; 12.2 should focus on ingress wiring. Provenance is net-new and changes the cache basis (R8). |
| UD2 | Taxonomy-driven dynamic report vs fixed dataclass + validation | (a) dynamic columns; (b) fixed + runtime validation | **Fixed + validation** (R4); dynamic columns ripple through metadata/EDA/UI for no ingress benefit. |
| UD3 | Expose profile via `AnalysisConfig` field vs always `DEFAULT_INDUSTRY_PROFILE` | (a) config field (enables future profiles/tests); (b) module default only | **Config field with default** (A); keeps behaviour identical and unlocks multi-profile tests. |
| UD4 | Migrate cache to content-hash now or with manifest | (a) now; (b) with 12.5 | **With 12.5**; avoids an extra full-file pass and UI caption change in 12.2. |
| UD5 | Re-source analytics constants (features/clustering/insight) from profile in 12.2? | (a) yes; (b) keep hard-coded, guard equality | **Keep hard-coded** (R7); 12.2 is ingress integration, not analytics re-plumbing. |
| UD6 | Structured step identifiers for `applied_at` provenance | (a) structured step id; (b) keep free text | Defer; currently free text, only meaningful once the manifest (F) exists. |
| UD7 | Where the content hash is computed (single pass during load vs separate pass) | (a) separate pass; (b) concurrent with openpyxl read | Defer to F/12.5; note the ~40 MB cost before committing. |

No decision above blocks 12.2A–12.2D, which are value-preserving and self-contained.

---

## 10. Feasibility conclusion, limitations, and confirmation

**Conclusion.** Stage 12.2 "Profile-Driven Ingestion Integration" is **feasible with low-to-moderate
risk for its core** (sub-stages 12.2A–12.2D). The configuration layer already transcribes the exact
behaviour that ingestion and preprocessing hard-code, and the existing suite (including the opt-in
real-workbook funnel test) supplies the byte-identity gates required by ADR-008. The work is a
disciplined re-plumbing — making the loader and cleaner *read* the profile — not a re-derivation of
analytical behaviour. The dominant risk is **scope creep**, not technical difficulty.

**The one large gap** is provenance and identity (§3.6, Workstream F): there is no manifest, run
record, identity key, or content-hash cache anywhere in the product. That is genuine net-new work,
naturally belongs to the existing **12.5** slot, and is the only piece that could unacceptably
expand 12.2 if pulled forward (UD1).

**Limitations of this review.**

- Static-only: no module was imported and no analysis executed; counts and metrics are quoted from
  `test_real_workbook.py` and prior baselines, **not re-measured here**. Only repository state and
  the four protected-file hashes were measured this review.
- The workstream labels A–G are a decomposition of the 12.2 scope adopted for this review, not
  verbatim headings from the architecture set; they are mapped to the 12.2A–E subdivisions in §8.
- The Stage 12.1 executed suite results (32 config-profile / 253 backend / 526 full-suite passes;
  ruff and `pip check` clean) are **quoted from that report's §8**, not reproduced here.

**IMPLEMENTATION NOT STARTED.** No source, test, configuration, dependency, workbook, README, UI, or
existing architecture document was altered by this review. The only file created is this report.
Nothing is staged; the branch (`main`) and HEAD (`a64f3cc473ae25560344d5b08651dd09202e074b`) are
unchanged; the four protected hashes are byte-identical to the Stage 12.1 baseline (§1). This review
ends here, awaiting owner review and explicit authorisation before any Stage 12.2 code work begins.
