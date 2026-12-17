# Stage 12.0 — Execution Report

**Stage:** 12.0 — Data Architecture Assessment and Canonical Data Model Design
(retitled **Stage 12.0 Architecture Review Corrections**, now including the
**Final Consistency Corrections** round)
**Product:** CustomerLens — Behavioural Segmentation & Predictive Customer Intelligence
**Repository:** `C:\Users\atank\Customer-Behaviour-Segmentation-Insight-Discovery-Platform`
**Branch:** `main`
**HEAD (unchanged):** `a64f3cc473ae25560344d5b08651dd09202e074b`
**Date:** 2026-12-01
**Nature:** Documentation refinement only. No application code, tests, config,
workbook, or dependency changed. No commit, no push, no deployment. **Stage 12.1 was
not started.**

---

## 1. What this round did

Revised the six existing Stage 12.0 documents in place (no duplicate replacements),
resolving the architectural ambiguities in corrections **A–H** and the follow-up
**final consistency corrections 1–6** (§2.1), and recording the recommended owner
decisions before any implementation:

1. `stage_12_0_architecture_assessment.md` — current-state assessment (unchanged in
   substance; added a terminology note aligning it with the foundation/module split).
2. `canonical_data_model.md` — revised: foundation vs optional business-domain
   modules (A); transaction-line identity (B); return/refund/monetary semantics (C);
   money/currency decision (D); timestamp/timezone contract (G); cross-cutting
   validation reconciled to the severity matrix (E).
3. `ingestion_architecture.md` — revised: deterministic severity model with
   total-rows validation (E); money/currency and timestamp contracts referenced (D,
   G); `ImportManifest` vs `AnalysisRun` split and re-import semantics (F).
4. `industry_configuration_design.md` — revised: foundation/modules responsibility
   split (A); full versioned `TargetDefinition` contract (H); owner decisions on
   profile structure/format/KPI/editing.
5. `architecture_decision_records.md` — revised: ADR-002 (foundation + modules),
   ADR-003 (`TargetDefinition`), ADR-005 (immutable manifest), ADR-006 (dataclass
   profiles + central KPI registry), ADR-007 (decimal money + timestamp contract);
   new ADR-011 (line identity) and ADR-012 (manifest vs run lifecycle); per-ADR
   **Compatibility implications**; §13 owner-decision table.
6. `stage_12_0_execution_report.md` — this report (rewritten for the revision).

---

## 2. Each issue corrected (A–H)

| Correction | Problem addressed | Where changed | Resolution |
|---|---|---|---|
| **A. Universal transaction assumption** | Canonical model treated Customer/Transaction/Line/Product as core for every industry, conflicting with subscription/event/contract-centric businesses. | `canonical_data_model.md` §1–§4; `industry_configuration_design.md` §2; ADR-002. | Split into a **shared customer-intelligence foundation** (Customer identity + provenance + validation + config + orchestration + feature/target + explainability) and **optional business-domain modules** (commerce, subscriptions, behaviour; contracts/accounts reserved). A business does not fabricate transactions. Honest note: today's engine only has the commerce path. |
| **B. Transaction-line identity** | `line_id` PK was declared but its generation/stability were unspecified. | `canonical_data_model.md` §4.3; ADR-011. | **Globally unique canonical `line_id`** built over the complete logical import identity (`import_scope` = `ImportManifest.identity_key`) scoped to a transaction: a genuine source id is retained in `external_line_id` and namespaced (`hash(import_scope + transaction_key + source_line_id)`); otherwise a deterministic `hash(import_scope + business_key + occurrence_index)`. Explicitly **does not** assume `(invoice_no, stock_code)` or the source id is globally unique; handles repeated/split/identical lines; documents re-import stability (stable only for an identical import identity; a different selected sheet, mapping/parsing/schema/profile version, or changed file ⇒ different ids) and collision handling. (Refined by corrections 1 and 7.) |
| **C. Return/refund/monetary semantics** | Positive return quantities, header types and signed revenue were not defined consistently. | `canonical_data_model.md` §4.4–4.5; `ingestion_architecture.md` §9. | Quantities are non-negative magnitudes; direction carried by `transaction_type`; `line_revenue = δ × (q·p − discount)` (or an explicit provided amount for un-itemised refunds/adjustments). Return ≠ refund ≠ cancellation ≠ adjustment. Retail adapter preserves current `C`-prefix/negative detection + abs storage and **does not** invent refund/discount; the refund-vs-return-vs-cancellation limitation is documented, not invented. |
| **D. Money/currency** | Decimal-vs-float and currency behaviour were underspecified. | `canonical_data_model.md` §5; ADR-007; `ingestion_architecture.md` §7. | Canonical money `decimal(18,4)` — precision 18 includes 4 fractional digits, so 14 integer digits and max `99,999,999,999,999.9999`; currency explicit or explicitly `unspecified`/`unknown` (never invented); no conversion without declared rate source/time/policy; rounding/precision/overflow documented; **engine stays float** and retail is fed numeric operands so its float math is byte-identical. Engine not converted to Decimal. (Max range corrected in correction 5.) |
| **E. Severity reconciliation** | Severity was described loosely and inconsistently between docs. | `ingestion_architecture.md` §6; `canonical_data_model.md` §7. | One deterministic severity per rule (Blocking/Warning/Informational), with a full rule catalogue and **all-rows validation** for required/structural/referential checks (sampling only for hints/examples). Missing customer id, invalid dates/quantities/prices, duplicates, unknown currency, insufficient history, optional fields, broken references all classified. Exclusions produce a **formal two-layer row accounting** — a **profile-specific** primary mutually-exclusive partition (sums to `input_rows`) plus overlapping secondary diagnostics that are never summed in. Retail precedence/vocabulary preserved. (Row accounting formalised in correction 4; generalised per profile in correction 8; duplicate rule resolved in correction 3.) |
| **F. Manifest vs analysis run** | The "immutable" manifest recorded analysis-run ids — a lifecycle conflict; and the identity key was incomplete. | `ingestion_architecture.md` §7; ADR-005 + new ADR-012. | Immutable `ImportManifest` (source/hash/mapping/validation/row-accounting/versions) + separate `AnalysisRun` (config/target/versions/timestamp/status/outputs) referencing it. Re-import/remap/re-run semantics defined; analysis never mutates the manifest. **Complete import identity** = SHA-256 of a canonical serialisation of content hash + kind/adapter + selected dataset + schema/profile versions + mapping digest + parsing digest; analysis-only config excluded. Storage = versioned JSON design; persistence deferred. (Identity completed in correction 2.) |
| **G. Timestamps/timezone** | "Naive + declared timezone" was imprecise. | `canonical_data_model.md` §6; ADR-007. | Canonical = naive **wall-clock**; source `timezone = declared(<zone>) | unknown`; **no UTC normalisation by default** and **no invented timezone**; DST ambiguous/nonexistent handling specified for the opt-in normalisation case; date-only vs timestamp, exclusive cutoffs, and retail naive preservation defined. |
| **H. TargetDefinition** | Target was a bullet list; needed a practical versioned contract. | `industry_configuration_design.md` §4; ADR-003. | Full 16-field versioned contract (kind/meaning, positive/negative labels, eligible population, cutoff rule, observation window, prediction horizon, required history, sufficiency, event/status interpretation, gross/net, censoring, leakage, evaluation, version). Configurable params vs shared evaluation discipline separated; retail 90-day inactivity pinned byte-exactly. |

### 2.1 Final consistency corrections (this round)

| # | Issue | Where changed | Resolution |
|---|---|---|---|
| **1. Line-id global uniqueness** | A source line id unique only within its transaction was proposed as the canonical PK, but that is not globally unique. | `canonical_data_model.md` §4.3 (table + body); ADR-011. | Source identity (`external_line_id`, verbatim, not assumed globally unique) kept distinct from canonical identity (`line_id`, always deterministic). Canonical id = transaction-namespaced source id (`hash(import_scope + transaction_key + source_line_id)`) or the deterministic surrogate. Duplicate source line id **within** a transaction = blocking; same id **across** transactions = legitimate (distinct canonical ids). Re-import limits preserved (stable only for an identical import identity; see correction 7). |
| **2. Complete import identity** | `identity_key = (content_hash, canonical_schema_version, industry_config_version, mapping_digest)` omitted the selected dataset and parsing inputs. | `ingestion_architecture.md` §7.3 (and §7.1 fields); ADR-012. | Identity = SHA-256 of a **canonical serialisation** of content hash + kind/adapter + ordered `dataset_selection` + schema version + profile version + `mapping_digest` + `parsing_digest`. Deterministic serialisation defined (UTF-8, sorted keys, order-significant arrays, explicit nulls). Same bytes + different sheet ⇒ distinct import. Analysis-only config excluded (lives in `AnalysisRun`). |
| **3. Duplicate-row policy** | Canonical model allowed legitimate identical lines while ingestion auto-collapsed exact duplicates. | `canonical_data_model.md` §4.3/§4.3.1; `ingestion_architecture.md` §6.2; new ADR-013. | Value equality alone never proves duplication. Duplicate handling is an explicit, versioned source/profile policy; default **preserve** rows; dedup visible/deterministic/counted/recorded; Online Retail II pins the existing `drop_duplicates` behaviour exactly as a compatibility rule. Retail outputs unchanged. |
| **4. Non-overlapping row accounting** | "Exhaustive and non-overlapping" was asserted but not formalised; diagnostics risked double-counting. | `ingestion_architecture.md` §6.3 (and §6.6); `stage_12_0_architecture_assessment.md` §3.2 note. | Primary **mutually-exclusive partition** (the retail profile's buckets: duplicate → missing-customer → return → invalid-date → invalid-quantity → invalid-price → eligible; sums to `input_rows`) + **secondary overlapping diagnostics** (`unusable_return_rows` ⊂ `return_rows`, `usable_return_rows`/`excluded_rows` derived) that are never summed into the partition. `DataQualityReport` vocabulary/precedence preserved. (Generalised per profile in correction 8.) |
| **5. Decimal precision** | `decimal(18,4)` max was stated as ~9,999,999,999,999.9999 (13 integer digits). | `canonical_data_model.md` §5; ADR-007. | Precision 18 includes 4 fractional digits ⇒ **14 integer digits**; max `99,999,999,999,999.9999`. Repeated range references corrected. |
| **6. UTC-normalised timestamps** | The distinction between source-local naive and UTC-normalised naive values was under-specified. | `canonical_data_model.md` §6; ADR-007. | Two explicit modes recorded as `timestamp_mode`: `source_local` (default; local wall-clock, no offset) and `utc_normalized` (opt-in; stored naive value represents **UTC** wall-clock; requires a **declared** source zone; conversion policy recorded). Unknown timezone is never normalised or invented. Retail naive behaviour preserved. |

### 2.2 Import-scoped line identity (this round)

| # | Issue | Where changed | Resolution |
|---|---|---|---|
| **7. Import-scoped canonical line identity** | Canonical line ids were scoped by `import_scope = source.content_hash`, but the complete logical import identity also includes the selected dataset/sheet, adapter, schema version, profile version, mapping digest and parsing digest. Two logically distinct imports can share a content hash (e.g. two worksheets of one workbook), so identical canonical line ids could be produced if transaction/source-line ids overlap — breaking the global-uniqueness claim. | `canonical_data_model.md` §4.3 (identity bullet, `import_scope` definition, stability guarantees); `architecture_decision_records.md` ADR-011 (decision, alternatives, consequences) and §13; this report (§2 row B, §2.1 row 1, §3). | **`import_scope = ImportManifest.identity_key`** (the complete logical import identity, *not* the bare content hash) for **both** the source-namespaced id (`line_id = hash(import_scope + transaction_key + source_line_id)`) and the generated surrogate (`line_id = hash(import_scope + business_key + occurrence_index)`). `external_line_id` remains the verbatim source identity. Stability guarantees made explicit: identical logical import identity ⇒ stable ids; different selected worksheet ⇒ different ids; different mapping/parsing/schema/relevant profile version ⇒ different ids; changed source content ⇒ different identity; cross-import continuity carried by source identifiers and business relationships, **not** by assuming canonical ids stay equal. ADR-012 and `ingestion_architecture.md` §7.3 confirmed to define `identity_key` with the same seven components and deterministic serialisation. |

### 2.3 Row-accounting scope generalisation (this round)

| # | Issue | Where changed | Resolution |
|---|---|---|---|
| **8. Row-accounting taxonomy is retail-specific** | `ingestion_architecture.md` §6.3 described the seven primary row-accounting buckets as if they applied to **every** raw input row. They are the Online Retail II commerce pipeline's taxonomy, not a universal scheme for subscription, customer-event or other industry datasets. | `ingestion_architecture.md` §6.3 (generic contract + retail framing), §6.6, §7.1 `row_accounting`; `industry_configuration_design.md` §3 (profile field) and §8 (retail mapping row); `stage_12_0_architecture_assessment.md` §3.2 (scoping note); this report (§2 row E, §2.1 row 4). | **Generic ingestion contract recorded:** every industry/source profile defines its own **mutually-exclusive primary row-disposition taxonomy** appropriate to its domain; all input rows are accounted for **exactly once** (buckets sum to `input_rows`); bucket **definitions, precedence and exclusions are versioned and recorded**; secondary diagnostics may overlap but are **never added** to primary totals; **structural parse failures that prevent row-level interpretation are accounted for at dataset/import level**, not silently omitted and not forced into a row bucket. A subscription/event dataset needs **no artificial purchase, return or invoice categories**. The seven buckets, vocabulary, precedence, counts and cleaning behaviour are preserved **exactly** — now explicitly labelled the **Online Retail II / retail compatibility** taxonomy (retail profile field `row_disposition`). |

---

## 3. Recommended owner decisions recorded (not implemented)

Recorded in `architecture_decision_records.md` §13 as **recommendations for owner
review**, not built functionality:

| Topic | Recommended decision |
|---|---|
| Profile structure | Reusable industry base with source-specific adapters |
| Profile format | Typed Python dataclasses initially |
| KPI definitions | Centralised existing KPI registry, referenced by version |
| Money | Decimal-safe canonical boundary with explicit retail compatibility conversion |
| Line identity | Globally unique canonical id scoped by the complete logical import identity (`ImportManifest.identity_key`) and the transaction — a namespaced source id where one exists, otherwise a deterministic surrogate over the import identity + business key + occurrence index |
| Duplicate handling | Explicit, versioned source/profile policy; default preserve rows; retail pins the existing `drop_duplicates` collapse |
| Import identity | SHA-256 of a canonical serialisation of content hash + adapter/kind + selected dataset + schema/profile versions + mapping digest + parsing digest; analysis config excluded |
| Profile editing | Guided configuration with visible defaults and explicit overrides |
| Manifest storage | Versioned JSON design; durable persistence deferred |
| TargetDefinition | Explicit, versioned target contract with eligibility, windows, sufficiency and leakage rules |

---

## 4. Method

- **Preflight:** confirmed repo root, branch `main`, HEAD `a64f3cc…`, full
  `git status --short`, every pre-existing modified/staged/untracked file, and the
  protected-file SHA-256 hashes; read all six documents completely; inspected
  source/docs only to verify statements. No reset/clean/stash/discard.
- **Edits were documentation-only**, in `docs/product/stage_12_data_architecture/`.
- Claims about the current implementation remain source-referenced; everything about
  the proposed architecture is labelled *designed / planned / reserved / not
  implemented*.

---

## 5. Files inspected (representative, read-only)

`src/cbsi/data/ingestion.py`, `src/cbsi/data/schema.py`,
`src/cbsi/preprocessing/transactions.py`, `src/cbsi/features/customer.py`,
`src/cbsi/app/{pipeline,main,state}.py`, `src/cbsi/app/views/*`, and (via read-only
exploration) clustering/profiling/churn/EDA/insights/KPI modules and tests;
`docs/product/customerlens_product_ux_spec.md`, `README.md`, `pyproject.toml`, and
the prior performance reports. Protected files were hash-verified (§8).

---

## 6. Key findings (updated)

1. **The engine is source-agnostic after ingestion** — from the commerce frame
   (`TRANSACTION_COLUMNS`) onward no analytics module references Excel/sheets/Online
   Retail headers; the only source-bound code is the loader.
2. **Several industry interpretations are hard-coded constants** (90-day churn
   window, feature set, clustering grid, `1.20`/`0.80` insight bands), to be
   externalised into a versioned profile whose default reproduces them exactly.
3. **Churn is retail-specific and must not be universal** — the target becomes a
   per-profile `TargetDefinition`, with the shared evaluation machinery unchanged.
4. **The model is a foundation plus optional modules** — commerce transactions are
   a *module*, not a universal requirement; the current engine consumes only that
   module today.
5. **Provenance needs two records** — an immutable content-hashed `ImportManifest`
   and separate `AnalysisRun`s; the cache key is insufficient for provenance.
6. **Retail preservation is enforceable** — workbook SHA-256, exact row-count
   invariants (raw 1,067,371 → eligible 779,425 → 5,878 customers), and frozen
   bundle hashes form a machine-checkable gate.

---

## 7. Design decisions (see `architecture_decision_records.md`)

- **ADR-001** Adapter seam, not engine rewrite.
- **ADR-002** Foundation + optional business-domain modules (no universal
  transaction core).
- **ADR-003** Externalise industry definitions; per-profile `TargetDefinition`.
- **ADR-004** 14-step, gated, confirm-before-commit ingestion.
- **ADR-005** Immutable import manifest anchored by content hash.
- **ADR-006** Existing stack; typed-dataclass profiles; centralised KPI registry;
  defer DB/columnar.
- **ADR-007** Decimal-safe money + explicit retail float conversion; naive
  timestamps + declared/unknown timezone.
- **ADR-008** Online Retail II adapter reproduces byte-identical outputs (hash-gated).
- **ADR-009** No new dependency in Stage 12.0. *(Accepted.)*
- **ADR-010** Multi-tenancy/auth/RBAC/audit/API/scheduling/model-versioning/cloud
  deferred.
- **ADR-011** Transaction-line identity: globally unique canonical id scoped by the
  complete import identity (`identity_key`) + transaction (namespaced source id, else
  deterministic surrogate).
- **ADR-012** `ImportManifest` (immutable) and `AnalysisRun` (separate) lifecycles;
  complete import-identity digest.
- **ADR-013** Duplicate handling is an explicit, versioned source/profile policy;
  default preserve; retail pins `drop_duplicates`.

---

## 8. Verification evidence

**Repository state (recorded at end of this round):**

- Branch: `main`; HEAD: `a64f3cc473ae25560344d5b08651dd09202e074b` (unchanged).
- Nothing staged (no staged entries); nothing committed; nothing pushed.
- **Protected files byte-identical** (SHA-256):

  | File | Expected | Actual | Match |
  |---|---|---|---|
  | `pyproject.toml` | `898fe273…c681c4e7` | `898fe273f98ec24621044ba4b69655043d9dc533581499a100f29782c681c4e7` | ✅ |
  | `uv.lock` | `fa49b774…a7a91f45` | `fa49b774cdf83ad4bd0d0d2371067d0cf177b8f871fce5e81333b92ca7a91f45` | ✅ |
  | `data/raw/online_retail_II.xlsx` | `bcbe73b3…2f2e980` | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` | ✅ |
  | `README.md` | `7be741a3…17fcdf18` | `7be741a389547de062cad7e986858b4261681d60535208d84e6b105817fcdf18` | ✅ |

  (`README.md` shows as ` M` relative to the last commit; its working-tree content
  matches the recorded protected hash — the pre-existing state this round preserved.
  It was not edited here.)

- **Pre-existing work preserved:** all pre-existing modified/untracked files listed
  at preflight remain intact, including Stage 11.2 / 11.2.2 work
  (`src/cbsi/churn/models.py`, `tests/test_churn_calibration.py`, theme/assets,
  presentation/performance tests, performance reports). No unrelated file was
  changed; only the six Stage 12.0 documents were edited.

- **Row-count invariants** (source-confirmed; cited in the design): raw 1,067,371 →
  eligible 779,425 → 5,878 full-history customers (`tests/test_real_workbook.py`;
  prior performance reports). Not invented by this stage.

**No application tests were run and none are claimed to have passed**, because no
application code was changed in this round; the only edits were to Markdown under
`docs/product/stage_12_data_architecture/`.

---

## 9. Remaining unresolved decisions

Resolved by §3 (owner recommendations): profile structure, profile format, KPI
location, money representation, line identity strategy, **duplicate handling**,
**import identity**, profile editing, manifest storage design, `TargetDefinition`
contract shape.

Resolved by this round's corrections (§2.1): line-id global uniqueness; complete
import identity; duplicate-row policy; formal non-overlapping row accounting;
`decimal(18,4)` max range; source-local vs UTC-normalised timestamp modes.

Resolved by the follow-up correction (§2.2): canonical line identity is scoped by the
complete logical import identity (`import_scope` = `ImportManifest.identity_key`), for
both the source-namespaced and generated-surrogate ids.

Resolved by the row-accounting generalisation (§2.3): the seven-bucket partition is
recorded as the **retail profile's** taxonomy; every industry/source profile defines its
own versioned, mutually-exclusive primary row-disposition taxonomy (all rows accounted
exactly once; diagnostics never additive; structural parse failures accounted at
dataset/import level).

Still open (implementation-stage decisions, not blocking the design):

1. Exact JSON schema for `ImportManifest` and `AnalysisRun`.
2. Minimal vs. extended `TargetDefinition` field set (start with §4.1's contract).
3. Concrete `retail.base` vs `retail.online_retail_ii` boundary.
4. Where frozen ADR-008 baseline bundle hashes are stored as test fixtures.
5. Whether the retail adapter stores money as float (status quo) or a decimal form
   that serialises identically to the engine (equivalence test in 12.1+).
6. Concrete `transaction_key` choice and business-key field set for surrogate
   `line_id`; the duplicate-policy object shape (key selection, tie-breaks).
7. Stage 12.1 scope confirmation (which items to resolve first; whether ingestion
   implementation is in scope for 12.1).

---

## 10. Recommended implementation sequence (for later stages — NOT started)

1. **12.1 — Profile extraction (behaviour-preserving).** Lift today's constants into
   a typed `IndustryProfile` (base + adapter) and `TargetDefinition` reproducing the
   retail values; prove byte-identical retail bundle against the ADR-008 gate.
2. **12.2 — Canonical boundary + Online Retail adapter.** Canonical frame mapping;
   adapter reproduces today's `load_transactions` output; engine keeps consuming
   `TRANSACTION_COLUMNS`; re-prove byte-identical.
3. **12.3 — CSV/Excel ingestion (read-only preview).** Implement steps 1–11 with no
   persistence; validate against the retail adapter for equivalence.
4. **12.4 — Mapping + validation UX.** Mapping gate, ambiguity detection, severity
   report, confirmation gate (step 12).
5. **12.5 — Provenance + manifest.** Emit immutable `ImportManifest` and separate
   `AnalysisRun` records; in-session history (persistence deferred).
6. **Later** — other business-domain modules (subscription/event) and production
   concerns (ADR-010), each behind its own dependency/architecture decision.

Each stage must keep the suite green and the retail bundle byte-identical.

---

## 11. Stop condition

This documentation round is **complete and stopped** for owner review. Stage 12.1 was
**not** started, and no upload/ingestion capability was implemented. Awaiting
explicit owner approval of the revised documents and recommendations before any
implementation stage proceeds.
