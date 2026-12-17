# Stage 12.0 — Industry Configuration Design (Design)

Status: **design proposal, not implemented.** This document describes how
CustomerLens can separate *shared* analytical structure from *industry-specific*
definitions (source adapters, business-domain modules, feature engineering, churn
definitions, model configurations, insight definitions) without changing the
existing Online Retail II pipeline. Nothing here is built in Stage 12.0; no
dependency, engine, page, or workbook change accompanies it.

> **Revision note (Stage 12.0 corrections).** This version separates the shared
> customer-intelligence *foundation* from *optional business-domain modules*,
> replaces the bullet-list target description with a full versioned
> `TargetDefinition` contract, and records the recommended owner decisions
> (profile structure, format, KPI location, editing).

Companion documents: `stage_12_0_architecture_assessment.md` (current state),
`canonical_data_model.md` (foundation + modules, `cbsi-canonical/1.0.0`),
`ingestion_architecture.md` (the 14-step flow, provenance, manifest/run split),
`architecture_decision_records.md` (ADRs).

---

## 1. The problem this solves

Today, *some* of CustomerLens is genuinely generic and *some* is hard-wired to one
dataset and one interpretation. The Stage 12.0 architecture assessment found the
split already falls along a clean seam:

- **Already generic (shared):** the analytics engine from the canonical commerce
  frame onward. `preprocessing` → `features` → `clustering` → `churn` → `profiling`
  → `insights` consume the eight-column frame (`TRANSACTION_COLUMNS`) and do not
  reference Excel, sheet names, or Online Retail headers.
- **Already source-specific:** only the loader (`src/cbsi/data/ingestion.py`:
  `EXPECTED_SHEETS`, `SOURCE_TO_CANONICAL`, the two-year concatenation) is bound
  to the Online Retail II workbook.
- **Implicitly industry-specific, but currently hard-coded as module constants:**
  several analytical definitions are written as Python constants, not as
  configuration — most importantly the **churn definition** (a single fixed 90-day
  prediction window; snapshot construction), the **feature set** (`customer.py`'s
  `NUMERIC_FEATURE_COLUMNS`, lifecycle thresholds), the **clustering/scaler
  choices**, and the **insight rule thresholds** (`HIGH_INDEX_THRESHOLD = 1.20`,
  `LOW_INDEX_THRESHOLD = 0.80`, the six strategy categories).

The goal of an industry configuration is to name the industry-specific choices
that are currently constants and make them profile parameters — **without altering
what the retail profile does today**. For the default retail profile the behaviour
must be identical, because the protected methodology and the Online Retail II
results must not move.

---

## 2. Shared foundation vs. industry modules: the responsibility split

The dividing line is: **shared = structure and mechanics; industry-specific =
interpretation and definition.** Layered on top is the split between the
**foundation** (every business) and **optional business-domain modules** (only the
businesses that have them).

### 2.1 Foundation + modules

- **Shared customer-intelligence foundation** (every dataset): customer identity
  and identity-resolution boundary, provenance, validation/reporting, industry
  configuration, analytical orchestration, feature/target definitions,
  explainability/reporting contracts. Detailed in `canonical_data_model.md` §2.1.
- **Optional business-domain modules**: commerce (transactions/lines/products),
  subscriptions/billing, customer events/sessions, contracts/accounts, and future
  industry entities. A business populates only the modules that reflect how it
  actually earns or loses customers (`canonical_data_model.md` §2.1). The profile
  declares **which module(s) a dataset populates and which analytics path applies**.
- **Today's implemented analytics path is commerce/retail only.** The generic
  contract below is designed so other modules can be added; it does not claim those
  paths exist.

### 2.2 Responsibility table

| Concern | Shared (foundation / engine mechanics) | Industry-specific (profile) |
|---|---|---|
| Canonical schema | `cbsi-canonical/1.0.0` foundation + module field types | Which module(s) a source populates |
| Source → canonical mapping | 14-step ingestion, mapping/validation/provenance machinery | Synonym tables, value-shape hints, required-field list |
| Business-domain module | The module framework and shared contracts | Which module(s) are active; module-specific required fields |
| Transaction semantics (commerce) | "there is a transaction with a date, a customer, lines, amounts" | How to distinguish sale vs return vs cancellation/refund; sign convention |
| Feature engineering | The *framework* to compute customer-level features | *Which* features, their definitions, aggregation windows |
| Churn / target definition | The *machinery* (snapshotting, leakage-safe cutoffs, calibration, threshold selection, metrics) | **The target itself**: `TargetDefinition` (§4) |
| Clustering | Candidate evaluation, selection, stability, noise handling | Candidate set, eligibility thresholds, transform choice |
| Insights | Relative indices, high/low bands, priority/rationale generation | Band thresholds, category set, label features, recommendation templates |
| KPIs | Registry *mechanism* + "computed vs future" status discipline | Which KPIs; **definitions live in the existing registry by version** |
| Presentation | All six pages, navigation, theme, caveats | (none — presentation is shared, reads the bundle only) |

The right-hand column is what an **Industry Profile** holds. The left-hand column
is the engine plus a thin configuration-loading layer.

---

## 3. The Industry Profile object

An **Industry Profile** is a declarative, versioned configuration object.

### 3.1 Recommended owner decisions (see `architecture_decision_records.md`)

- **Profile structure:** a **reusable industry base** (e.g. `retail.base`) with
  **source-specific adapter children** (e.g. `retail.online_retail_ii`). This shares
  the retail defaults across future retail datasets while isolating the workbook
  specifics in the adapter.
- **Profile format:** **typed Python dataclasses** initially (strict, validated,
  no new dependency). JSON serialisation is for the manifest/`TargetDefinition`
  transport, not the in-code profile definition.
- **KPI definitions:** **centralised in the existing `cbsi.profiling.kpis`
  registry**, referenced by version — not duplicated inside the profile.
- **Profile editing:** **guided configuration with visible defaults and explicit
  overrides** (never silent), consistent with the "never silently invent" stance.

### 3.2 Conceptual shape (illustrative, not final)

```
IndustryProfile
  id: str                          # "retail.base" (base) / "retail.online_retail_ii" (adapter child)
  version: str                     # semantic version, recorded in manifest
  extends: str | None              # base profile id, for adapter children
  display_name: str
  canonical_schema_version: str    # "cbsi-canonical/1.0.0"

  active_modules: [commerce]       # which business-domain module(s) this profile analyses
  source_adapters: [               # step 1–3 of the ingestion flow
    AdapterSpec(kind="excel", expected_sheets=[...], ...)
    AdapterSpec(kind="csv", ...)
  ]
  column_synonyms: {field -> [names]}      # step 5 recognition
  value_shape_hints: {field -> rule}       # step 5 recognition
  required_fields: [field, ...]            # step 6 gate (module-specific)
  return_rules: ReturnRuleSet              # how to flag return/cancellation/refund
  duplicate_policy: DuplicatePolicy        # explicit, versioned; default preserve rows
                                           # (retail pins the existing drop_duplicates)
  row_disposition: RowDispositionTaxonomy  # this profile's mutually-exclusive primary
                                           # row buckets + precedence + exclusions
                                           # (versioned and recorded); retail = the existing
                                           # seven-bucket taxonomy (ingestion §6.3)

  feature_engineering: FeatureSpec         # which canonical fields → which features

  target_definition: TargetDefinition      # §4 — the heart of the split

  clustering: ClusteringSpec
  insights: InsightSpec
  kpis: KpiRegistryRef(registry="cbsi.profiling.kpis", version="...")   # not inline
```

The profile is **data, not code**: versioned, diffable, auditable, and recorded in
the import manifest (`industry_config_version`). Loading is strict (typed,
validated) so a malformed profile fails loudly.

**Critical constraint (ADR-003):** the *default retail profile* is a faithful
transcription of today's constants. Its `target_definition` is today's churn
definition; its `feature_engineering` is today's `build_customer_features`; its
`clustering` is today's candidate set/eligibility; its `insights` are today's
`1.20/0.80` rules; its `kpis` reference the existing registry. Lifting these into a
profile is behaviour-preserving only if the profile reproduces them exactly — the
hash-gated acceptance condition shared with `ingestion_architecture.md` §9.

---

## 4. Churn is not one universal definition — the `TargetDefinition` contract

This is the central design requirement. The existing project's churn is
*retail-inactivity over 90 days*:

> "Churn means **no eligible purchase during the 90-day prediction window that
> follows the observation cutoff**."

That is correct **for a particular business structure**, not a universal truth. A
subscription business with a contractual term churns when the subscription ends or
fails to renew. A telecom postpaid customer churns on contract termination or
port-out. A marketplace buyer dormant for 90 days may be entirely normal.

Therefore **each industry profile defines its own target** via a versioned
`TargetDefinition`; the shared engine does not impose one.

### 4.1 The contract (every `TargetDefinition` specifies)

| # | Field | Meaning |
|---|---|---|
| 1 | `definition_version` | Semantic version of the target definition (recorded per analysis) |
| 2 | `target_kind` | e.g. `inactivity`, `no_purchase`, `subscription_ended`, `contract_terminated` |
| 3 | `business_meaning` | Human statement of what "churn" means for this business |
| 4 | `positive_label` / `negative_label` | The label values and their precise meaning (e.g. `churned = no qualifying purchase in window`, `active = ≥1`) |
| 5 | `eligible_population` | Which customers are in scope (e.g. customers with ≥1 eligible pre-cutoff activity) |
| 6 | `observation_cutoff_rule` | How the observation cutoff is derived; **exclusive** by contract |
| 7 | `observation_window` | How the observation period is defined (history length / activity-derived) |
| 8 | `prediction_horizon` | Length of the future window over which the label is determined |
| 9 | `required_history` | Minimum history a customer needs before the cutoff to be scored |
| 10 | `data_sufficiency` | Minimum customers, minimum per-class counts, non-constant scores, snapshot count/stride |
| 11 | `event_or_status_interpretation` | The rule mapping activity/status in the horizon to the label |
| 12 | `gross_vs_net_convention` | Whether a later-returned/cancelled purchase still counts as activity |
| 13 | `label_availability_and_censoring` | How customers without a fully observed horizon are treated (censored/excluded) |
| 14 | `leakage_prevention` | Proof that only pre-cutoff information feeds features |
| 15 | `evaluation_requirements` | The metric set and split discipline the analysis must follow |
| 16 | `version` + `provenance` | Recorded in the `AnalysisRun` (§7) |

### 4.2 Configurable parameters vs. shared evaluation discipline

- **Configurable (profile-owned):** `target_kind`, labels, business meaning,
  eligible population, observation/prediction windows, required history,
  sufficiency thresholds, event/status interpretation, gross/net convention,
  censoring policy. These legitimately differ by industry.
- **Shared (engine-owned, not configurable):** leakage-prevention *mechanics*
  (features strictly pre-cutoff), snapshot construction, train/validation/test
  discipline, calibration (**Platt/sigmoid only**), threshold-selection rule
  (F1-max on validation, ties → precision → threshold, default 0.50, frozen before
  test), metric definitions, and the discipline of **refusing to fabricate metrics
  when a snapshot is single-class**.

This preserves today's retail behaviour (identical definition → identical
snapshots → identical results) while making a different definition expressible
without forking the engine.

### 4.3 The retail target (pinned, must be preserved exactly)

| Contract field | Retail value (= today's behaviour) |
|---|---|
| `target_kind` | `inactivity` (no eligible purchase) |
| `positive_label` / `negative_label` | `churned` = no eligible purchase in the 90-day window; `active` = ≥1 |
| `eligible_population` | customers with ≥1 eligible purchase before the cutoff (5,878 full-history; 5,281 historical) |
| `observation_cutoff_rule` | exclusive `as_of`; features use purchases strictly before it |
| `prediction_horizon` | **90 days** (`PREDICTION_WINDOW_DAYS = 90`) |
| `required_history` | ≥1 eligible purchase before cutoff |
| `data_sufficiency` | calibration needs ≥30 customers, ≥10 per class, non-constant scores; single-class snapshot raises `InsufficientClassDiversityError`; three contiguous snapshots |
| `event_or_status_interpretation` | active if ≥1 eligible purchase in `(cutoff, cutoff+90d]` |
| `gross_vs_net_convention` | **gross-purchase inactivity proxy**: a later-returned/cancelled purchase still counts as activity |
| `label_availability_and_censoring` | customers lacking the full 90-day horizon are not labelled |
| `leakage_prevention` | features only from purchases with `invoice_date < cutoff` |
| `evaluation_requirements` | validation selection PR-AUC→ROC-AUC→F1→name; Platt on validation; threshold frozen before test; test scored once |

These are the values the default retail profile must reproduce byte-for-byte
(gated by ADR-008). They are not invented here; they transcribe the README and the
current churn code.

> **Non-claim.** CustomerLens does not currently support any churn definition other
> than the retail inactivity proxy. This section designs the *seam*; it does not
> implement or claim a subscription or telecom churn model.

---

## 5. Feature-engineering boundaries

- **Shared (engine):** aggregating canonical data into one row per customer over a
  leakage-safe window, with the existing validation that produced features are
  finite and satisfy their constraints (`_validate_output` in `customer.py`).
- **Industry-specific (profile):** *which* aggregates and their meaning. Today
  `NUMERIC_FEATURE_COLUMNS` = recency, frequency, monetary, total_quantity,
  active_days, avg_order_value, avg_items_per_invoice, unique_products,
  purchase_span_days, plus tenure/return_rate/lifecycle/country. A subscription
  profile might add contract length, renewal history, plan tier — defined in that
  profile, not imposed on retail.

**Constraint:** retail's feature set must remain byte-identical. `customer.py`'s
definitions (frequency = distinct invoices, monetary = Σ quantity×unit_price over
eligible purchases, active_days = distinct purchase dates, unique_products =
distinct stock codes, etc.) are the retail profile's `FeatureSpec`, transcribed
exactly.

### 5.1 Aggregate-value caveat

A profile that changes the meaning of `monetary` must *say so* in its KPI metadata.
No profile may reuse a retail KPI name for a differently computed metric without a
distinct definition, exactly as the README already distinguishes *portfolio average
order value* from *average order value per customer*.

---

## 6. Clustering and model configuration boundaries

- **Shared:** candidate evaluation, selection order (validation PR-AUC → ROC-AUC →
  F1 → name), stability ARI over resamples, noise handling (DBSCAN `-1`), eligibility
  checks (≥2 clusters, noise ≤10%, min assigned share ≥2%, size ratio ≤10%),
  calibration and threshold machinery.
- **Industry-specific:** the candidate algorithm/parameter grid, the transform
  (today: `log1p` + `StandardScaler` on the nine numeric features), and whether
  stability is opt-in. A profile may adjust these where industry-meaningful, but
  the *default retail profile* pins them to today's values.

### 6.1 Noise and shares stay shared

Noise semantics (noise is not a business segment; excluded from profiles, labels,
insights and the normal summary; shares are of assigned non-noise customers and sum
to 1.00) are *structural*, not industry-specific. A profile may not redefine
"noise" to mean "churned" or vice versa.

---

## 7. Insight-definition boundaries

- **Shared:** the relative-index computation, the descriptive-not-causal
  discipline, "at most three risks / three opportunities", and the requirement that
  every rationale states the association is descriptive and not evidence that
  actions change behaviour.
- **Industry-specific (profile):** the high/low bands (today `1.20`/`0.80`), the
  six-category precedence order (RETENTION → LOYALTY → … → ENGAGEMENT), the label
  features, and the fixed recommendation templates.

The **default retail profile** reproduces today's exact rules — precedence order,
inclusive `>=`/`<=` boundaries, label-feature selection by largest absolute
deviation with a 0.10 floor, risk/opportunity triggers, recommendation lists.

> *Post-review clarification (2026-12-02, Stage 12.1).* The clause "label-feature
> selection by largest absolute deviation with a 0.10 floor" does **not** match the
> current implementation. `src/cbsi/profiling/insights.py` selects rationale signals
> from fixed per-category templates (`_decisive_signals`) and applies only the
> `1.20`/`0.80` index bands; it contains no deviation ranking, no label-feature
> selection, and no `0.10` floor. This sentence is design intent only and must not be
> implemented as-is without an approved rule. See
> `stage_12_1_execution_report.md` §10.1.

### 7.1 Why insight templates are profile-owned

A retail recommendation ("cross-sell categories not yet purchased") is not sensible
for a subscription business ("test tier upgrade incentives"). Recommendations are
*industry actions*, not *generic mechanics*, so they belong in the profile. The
engine guarantees the structure (category → priority → rationale → 2–4
recommendations); the profile supplies the words.

---

## 8. How Online Retail II maps onto the default retail profile

The default retail profile is a faithful transcription of today. Mapping:

| Profile field | Retail value (= today's behaviour) | Source of truth |
|---|---|---|
| `active_modules` | `[commerce]` | engine consumes `TRANSACTION_COLUMNS` |
| `source_adapters` | Excel; sheets `Year 2009-2010`, `Year 2010-2011`; eight-column rename | `ingestion.py:EXPECTED_SHEETS`, `SOURCE_TO_CANONICAL` |
| `return_rules` | `C`-prefix → cancellation, negative qty → return; magnitude storage | `transactions.py:_cancellation_or_return_mask`, `split_transactions`; canonical §4.5 |
| `duplicate_policy` | `collapse_exact`, realised at the existing `drop_duplicates` stage (preserved exactly) | `transactions.py:69` (`raw.drop_duplicates()`), `split_transactions`; ADR-013 |
| `row_disposition` | seven mutually-exclusive buckets (duplicate → missing-customer → return → invalid-date → invalid-quantity → invalid-price → eligible), precedence and exclusions preserved exactly | `transactions.py:split_transactions`, `DataQualityReport`; `ingestion_architecture.md` §6.3 |
| `feature_engineering` | nine numeric features + tenure/return_rate/lifecycle/country | `customer.py` |
| `target_definition` | inactivity, 90-day horizon, gross proxy | §4.3; README |
| `clustering` | 46 candidates; log1p+StandardScaler; eligibility & stability | clustering modules |
| `insights` | bands 1.20/0.80; six categories; labels; templates | insights modules |
| `kpis` | `KpiRegistryRef` → existing registry (13 computed + 4 future) | `cbsi.profiling.kpis` |

**Acceptance:** importing this profile and running the existing workbook must
produce a byte-identical `AnalysisBundle` to the pre-Stage-12 baseline, gated by
the workbook SHA-256 (`bcbe73b3…2f2e980`), the exact row-count invariants
(raw 1,067,371 → eligible 779,425 → 5,878 customers), and frozen bundle hashes.
If the profile path cannot reproduce the baseline, the design is wrong, not the
baseline.

---

## 9. Other industries: intended shape, no claims

This stage assesses, but does **not** support, other industries. Each is a distinct
profile over a distinct business-domain module, sharing the foundation and engine
mechanics:

### 9.1 E-commerce (non-contractual, high-frequency)

Commerce module; structurally close to retail. The same inactivity-proxy target is
plausible but the natural prediction window and features differ (sessions, cart
events). **Assessment:** a second CSV/Excel profile over the commerce module is the
*easiest* extension — still needs its own feature definitions and possibly its own
churn window. Not built.

### 9.2 Subscription (contractual)

Uses the **Subscription module** (*Planned*) and a `TargetDefinition` of
`kind: subscription_ended` (contractual, not inactivity). **Assessment:** the
design seam accommodates it; the engine would need a contractual-churn target path
that does not exist today. Explicitly not claimed.

### 9.3 Telecom / financial services (future)

Telecom: contract + port-out churn; needs usage events and the reserved
`Interaction`/`Session`/`Contract` entities. Financial services: regulated,
sensitive data, different target, privacy constraints the current stack does not
address. **Assessment:** neither is supported; the canonical model *reserves* the
entities they would need, but no telecom or financial support is claimed,
implemented, or validated. Reserved entities are schema placeholders only.

> **Explicit non-claim.** "Designed to be extensible to industry X" is not "supports
> industry X". This document claims only that the *seam* is placed so extension is
> possible without forking the engine. Nothing about retail, e-commerce,
> subscription, telecom or financial behaviour beyond the retail profile is
> implemented or validated.

---

## 10. Configuration versioning and provenance

An `IndustryProfile` is versioned (`id` + semantic `version`), and so is its
`TargetDefinition` (`definition_version`). The import manifest records
`industry_config_version`; each `AnalysisRun` records both the
`industry_config_version` and the `target_definition` it used, and references the
manifest (`ingestion_architecture.md` §7). Consequences:

- A result can be reproduced only with the same profile/target/manifest it was
  produced with; the `AnalysisRun` pins them.
- A profile or target change is a deliberate, versioned act — not silent drift. The
  current project's aversion to methodology drift (UX spec §17 R3) is preserved: if
  an edit would change results, it is a new version, visibly different.

---

## 11. Boundaries this design must not cross

- It must not change any analytical methodology for the default retail profile.
- It must not introduce a universal churn definition; the target is a per-profile
  `TargetDefinition`.
- It must not claim support for any industry beyond retail; reserved entities are
  placeholders, not implementations.
- It must not force any business to fabricate commerce transactions/products to use
  the foundation; modules are optional.
- It must not let profiles silently reinterpret shared concepts (noise, shares,
  causality discipline) — those are fixed.
- It must not add dependencies or implement anything in Stage 12.0.

---

## 12. Remaining open questions (for later stages)

The following were **resolved as recommended owner decisions** (§3.1) and are no
longer open: profile structure (reusable base + adapter children), profile format
(typed dataclasses initially), KPI location (centralised registry by version),
profile editing (guided config with visible defaults/overrides).

Still open:

1. The minimal vs. extended `TargetDefinition` field set — start with the §4.1
   contract; extend when a second industry needs additional fields.
2. Whether `TargetDefinition` and manifests are serialised as JSON in-repo or
   materialised only in memory for the prototype (both defer durable persistence).
3. The concrete base/adapter split boundaries (what belongs in `retail.base` vs
   `retail.online_retail_ii`).

These are recorded as unresolved in `stage_12_0_execution_report.md` and the ADRs.
