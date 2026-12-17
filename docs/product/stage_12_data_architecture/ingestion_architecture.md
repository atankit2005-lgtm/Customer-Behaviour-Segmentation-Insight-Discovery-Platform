# Stage 12.0 — Ingestion Architecture (Design)

Status: **design proposal, not implemented.** This document describes a future
industry-neutral ingestion layer for CustomerLens. It is explicitly separated from,
and must never alter, the existing Online Retail II pipeline. Where this document
describes behaviour, it describes *proposed* behaviour unless it is marked
"current". No code, dependency, or workbook change accompanies this document
(see `stage_12_0_architecture_assessment.md` for the current-state analysis).

> **Revision note (Stage 12.0 corrections).** This version makes the data-quality
> severity model deterministic and total-rows-based, formalises a **non-overlapping
> row-accounting partition** (plus overlapping diagnostics), resolves the
> **duplicate-row policy** (explicit and versioned; default preserve; retail pinned),
> completes the **import-identity** digest (adapter + selected dataset + parsing
> config included), separates the immutable `ImportManifest` from the `AnalysisRun`,
> and makes the money/currency and timestamp/timezone contracts explicit. Nothing in
> the application was changed.

Companion documents:

- `stage_12_0_architecture_assessment.md` — what exists today, source-verified.
- `canonical_data_model.md` — the `cbsi-canonical/1.0.0` target schema (foundation +
  optional business-domain modules) and the money/timestamp contracts.
- `industry_configuration_design.md` — how retail / e-commerce / subscription
  profiles and their industry-specific definitions are externalised.
- `architecture_decision_records.md` — the ADRs referenced below (ADR-00x).

---

## 1. Why a new ingestion layer at all

The current source-specific loader is deliberately narrow and correct:

- `src/cbsi/data/ingestion.py` hard-codes `EXPECTED_SHEETS = ("Year 2009-2010",
  "Year 2010-2011")` and a single `SOURCE_TO_CANONICAL` rename map for the Online
  Retail II workbook (ingestion.py:11, :19-28).
- `load_workbook` / `load_transactions` open exactly one Excel file, read the two
  expected sheets, require the eight Online Retail column headers, coerce
  `invoice_date` with `errors="coerce"`, and concatenate (ingestion.py).
- Below that, the analytics engine is already source-agnostic: it consumes the
  canonical eight-column *commerce* frame defined by `TRANSACTION_COLUMNS`
  (`src/cbsi/data/schema.py`) and has no knowledge of Excel, sheet names, or
  Online Retail column headers.

That separation is the key asset for Stage 12. The analytics engine
(`preprocessing` → `features` → `clustering` → `churn` → `profiling` → `insights`)
only ever sees `TRANSACTION_COLUMNS`. The ingestion layer is the single seam where
"a business's own file" becomes canonical data.

The canonical model distinguishes a shared **foundation** from **optional
business-domain modules** (commerce, subscriptions, events; `canonical_data_model.md`
§2). The ingestion layer generalises the seam so that a business can populate *its*
module. The currently-implemented analytics engine only analyses the **commerce**
module, so for today's engine a retail-like file is required; the design does not
pretend other analytics paths exist. See `canonical_data_model.md` §2.1.

The purpose of the proposed ingestion architecture is therefore **not** to rewrite
the engine. It is to generalise the seam: accept CSV/Excel files, let a user map
their columns to the canonical schema, validate and report honestly, and produce
canonical data the *existing* engine already knows how to consume.

**Decision (ADR-001):** adapter, not rewrite. The existing Online Retail II loader
remains a first-class, hash-gated adapter so that analytical outputs stay
byte-identical. See §9 and §11.

---

## 2. Scope of this design

In scope (designed here, implemented in later stages):

- A user-facing, **multi-step, confirm-before-commit** ingestion flow for CSV and
  Excel.
- A schema-mapping subsystem (auto-suggestion, manual override, ambiguity
  detection, type-compatibility, reusable profiles, confidence).
- A data-quality subsystem with a **deterministic** blocking / warning /
  informational severity model that never silently "fixes" data (§6).
- A provenance / lineage record: an immutable `ImportManifest` and a separate
  `AnalysisRun` record (§7).
- Extension points for future REST / database / event-stream sources (§10).

Out of scope for this design stage (and for the current repo, per the UX spec
§18 non-goals): implementation, persistence, auth, multi-tenancy, scheduling,
live APIs. Those are *assessed* in §10 but not built. No dependency is added in
Stage 12.0.

---

## 3. Layering

```
┌──────────────────────────────────────────────────────────────────────────┐
│  Presentation (Streamlit views)  — reads AnalysisBundle only, never I/O    │
│  Existing pages are unchanged in Stage 12.                                 │
└───────────────▲────────────────────────────────────────────────────────────┘
                │ AnalysisBundle (unchanged contract)
┌───────────────┴────────────────────────────────────────────────────────────┐
│  Analytics engine  — source-agnostic; consumes cbsi-canonical/1.0.0 only    │
│  preprocessing → features → clustering → churn → profiling → insights       │
│  (protected; Stage 12 does not modify it)                                   │
└───────────────▲────────────────────────────────────────────────────────────┘
                │ canonical commerce frame (TRANSACTION_COLUMNS) — today's engine
┌───────────────┴────────────────────────────────────────────────────────────┐
│  NEW ingestion layer (this design)                                         │
│  source adapter → canonical normalizer → validation → import manifest      │
└───────────────▲────────────────────────────────────────────────────────────┘
                │ raw bytes / worksheet cells
┌───────────────┴────────────────────────────────────────────────────────────┐
│  Sources: CSV · Excel · (future) REST · DB · streams                       │
└────────────────────────────────────────────────────────────────────────────┘
```

The new ingestion layer sits **entirely below** the existing canonical frame
boundary. For the commerce module it produces exactly the shape the engine already
consumes. Therefore a generalised importer cannot, by construction, change the
numbers for the Online Retail II dataset *if and only if* the Online Retail adapter
continues to emit the same canonical frame it emits today (ADR-008).

---

## 4. The 14-step ingestion pipeline

The flow is a linear, resumable sequence of steps. Each step has a single
responsibility, an explicit success condition, and a defined failure mode. Steps
that require user input are **gated** (the flow pauses and waits for
confirmation). The engine is never invoked before the final confirmation gate.

```mermaid
flowchart TD
    S1[1. Source selection] --> S2[2. File reading]
    S2 --> S3[3. Dataset / sheet selection]
    S3 --> S4[4. Schema inspection]
    S4 --> S5[5. Column recognition]
    S5 --> S6[6. User column mapping]
    S6 --> S7[7. Type conversion]
    S7 --> S8[8. Validation]
    S8 --> S9[9. Quality reporting]
    S9 --> S10[10. Canonical normalization]
    S10 --> S11[11. Import preview]
    S11 --> S12[12. User confirmation]
    S12 -->|confirmed| S13[13. Persistence / processing]
    S12 -->|rejected| S1
    S13 --> S14[14. Import history / provenance]
```

Gates (pause for user input): **6** (mapping), **9 → 12** (accept or fix quality
issues), **12** (final confirmation). Every other step is automatic and
deterministic.

### Step 1 — Source selection

The user chooses a source *kind* and supplies it:

- **CSV** — a single delimited text file (encoding + delimiter are part of the
  descriptor).
- **Excel** — a single workbook (`.xlsx` first; the existing stack depends on
  `openpyxl`).
- (Future) REST endpoint / database DSN / event stream — see §10.

Output: an opaque `SourceHandle` (path or, in future, a connector reference) plus
a `SourceDescriptor` describing kind, filename, byte size, and mtime. Nothing is
parsed yet.

Failure mode: source unreachable / unreadable → blocking, flow stops with a clear
message. No partial state is created.

### Step 2 — File reading

The source bytes are read once and fingerprinted (see §7). For CSV, encoding is
auto-detected with an explicit user override; the delimiter is sniffed with an
explicit override. For Excel, the workbook object is opened once so its sheet
inventory can be enumerated. Reading is **pure** — no typing, no coercion.

Output: raw in-memory table(s) plus a file fingerprint (size + mtime + content
hash). The raw bytes are the provenance anchor; everything downstream records
what was done to them.

Failure mode: corrupt/zero-byte/unparsable file → blocking. The fingerprint is
still recorded so a failed import is auditable.

### Step 3 — Dataset / sheet selection

- **CSV:** a single implicit dataset (the whole file).
- **Excel:** the user selects one or more worksheets from the enumerated
  inventory. Concatenation across sheets is allowed only when the user selects
  multiple sheets *and* their headers are compatible (resolved in step 5/6). The
  current Online Retail II adapter concatenates its two year-sheets; the general
  flow generalises this explicitly rather than hard-coding sheet names.

Output: one or more selected source tables, each tagged with its sheet name (or
dataset name).

Failure mode: no sheet selected, selected sheet empty, or selected sheets have
irreconcilable headers → blocking (header reconciliation is re-checked after
mapping).

### Step 4 — Schema inspection

Inspect each selected table without mutating it:

- Column names as they appear in the source.
- Inferred "raw" dtype per column (text / integer / decimal / date-like / mixed /
  empty).
- Non-null counts, distinct-count estimates, and a small sample (bounded rows).
- Presence of a header row (with a user toggle for header-less files).

Output: a `SchemaInspection` record per table. This is *observation only*; no
types are changed here. The sample shown to the user is bounded and clearly
labelled as a sample, never presented as the full dataset. **A bounded sample is
used only for recognition hints; it never substitutes for full-row validation**
(§6.4).

Failure mode: ragged rows / inconsistent field counts in CSV → surfaced as a
Warning here and again in step 8; never auto-padded silently.

### Step 5 — Column recognition (auto-suggestion)

Given `SchemaInspection`, propose a mapping from each source column to a target
canonical field (see `canonical_data_model.md`). Recognition uses deterministic,
inspectable heuristics only — **no hidden model, no network call**:

1. **Name similarity** — normalise (lowercase, strip non-alphanumerics), compare
   against a per-field synonym table (e.g. `customer_id`: `customer id`,
   `customerid`, `cust_id`, `client`; `invoice_date`: `date`, `order_date`,
   `purchase_date`; `unit_price`: `price`, `unit cost`; …).
2. **Value-shape evidence** — e.g. a column that parses as ISO/datetime for the
   majority of a bounded sample supports a date field; a column of positive
   decimals supports `unit_price`; a column with a leading `C`/negative values
   supports return/cancellation which is *not* a mapping but informs step 8.
3. **Uniqueness / width evidence** — a long, high-cardinality integer/string
   column supports an identifier field.

Each suggestion carries a **confidence** score (see §5.3) and the **evidence** that
produced it, so the user can see *why* a column was proposed. Recognition never
*writes* a mapping; it only *suggests*. The synonym table is data, not logic, and
lives in the industry configuration (see `industry_configuration_design.md`).

Output: a list of `FieldSuggestion{source_column, target_field, confidence,
evidence}` and a list of `UnmappedColumns`.

### Step 6 — User column mapping (gate)

The user reviews and edits the proposed mapping. This is the first gate. The
mapping UI must support:

- **Accept / reject** individual suggestions.
- **Manual assignment** of any source column to any canonical field.
- **Unmapped source columns** — allowed (they are ignored downstream) but shown,
  with a warning if a *required* field remains unmapped (see §6).
- **User-typed constants** for a required field absent from the file (e.g. a
  workbook with no country column where the user asserts a single-country
  business). Constants are recorded explicitly in provenance as *user-supplied*,
  never silently invented. A constant that fakes a behavioural field (e.g. a fake
  `customer_id`) is **blocked** (see §6.5).
- **Ambiguity resolution** where two source columns compete for one field, or one
  column could map to several fields (see §5.4).

Output: a `ColumnMapping` — the ordered set of `(source_column → target_field)`
assignments plus any user constants, each with provenance `origin ∈ {suggested,
manual, constant}` and the confidence that applied.

Failure mode: the flow cannot proceed to type conversion until every **required**
canonical field is either mapped or supplied by a constant, and no target field is
double-mapped (see §6). The gate is enforced structurally, not by a warning the
user can click past.

### Step 7 — Type conversion

Convert each mapped column from its raw form to the canonical field's declared
type (see the field tables in `canonical_data_model.md`). Conversions are
**explicit and auditable**:

- **Timestamps → tz-naive wall-clock.** Source timestamps are kept as naive
  wall-clock; tz-aware input is rejected, mirroring the engine's existing
  `require_timezone_naive_dates` policy in `src/cbsi/preprocessing/transactions.py`.
  The manifest records whether the source timezone is declared or **unknown**
  (`canonical_data_model.md` §6).
- **Money → `decimal(18,4)`** with currency `declared | unspecified | unknown`
  (`canonical_data_model.md` §5). No currency is invented; no conversion is
  performed.
- **Quantities / prices → numeric, preserving the source sign** at this step (so
  returns stay negative until step 8/10 classifies them; classification uses the
  profile's rules — see §6).
- **Identifiers → strings**, with no numeric coercion that would drop leading
  zeros.
- **Text → strings**, trimmed of surrounding whitespace only if the user opts in;
  otherwise preserved verbatim (whitespace-affecting choices are recorded).

Every per-cell conversion outcome is one of: *converted cleanly*, *failed* (value
unparseable → becomes an integrity finding in step 8), or *empty* (missing).
**No value is silently dropped or imputed here.** The conversion step produces, per
field, a `ConversionReport{converted, failed, empty}` and never mutates the raw
values used for provenance.

Failure mode: a conversion strategy cannot be applied at all (e.g. a date column
with zero parseable cells) → blocking, with counts.

### Step 8 — Validation

Apply the industry configuration's validation rule set and the canonical schema's
structural rules. Rules are grouped by severity (§6). Validation is **pure and
total** — every rule reports a count and examples; nothing is corrected here.
Return/cancellation/refund classification, sign conventions, and required-field
presence are all evaluated and reported, not enforced-and-forgotten.

**All-rows requirement.** Required-field presence, structural integrity, and
referential integrity are validated over **every row** (a full pass), not a
sample. Sampling is permitted only for *recognition hints* (step 5) and for
*examples* shown to the user; it is never the basis for deciding that a required
field is satisfied or that a structural check passed (§6.4).

Output: a `ValidationResult` — an ordered list of `Finding{rule_id, severity,
affected_rows, affected_columns, message, example_rows}`, plus per-field integrity
counts. This object is the input to step 9 (user-facing report) and to the import
manifest (§7).

Failure mode: any **blocking** finding with `affected_rows > 0` stops the flow at
gate 9→12 unless the user resolves the underlying mapping/type choice and
re-runs. A blocking finding cannot be "accepted".

### Step 9 — Quality reporting (gate)

Present the quality report to the user, grouped by severity:

- **Blocking** — must be fixed before the import can proceed. The report explains
  what to change (which mapping/type/constant) and offers to return to the
  relevant step.
- **Warning** — the import may proceed, but the user must *see and acknowledge*
  the warning. Acknowledgement (rule id + affected count + timestamp) is recorded
  in the manifest. A warning describes an observed condition and its consequence;
  it **never** silently becomes a correction or a blocking error. For example
  "1,204 rows have a missing customer identifier and will be excluded from
  customer features" states the consequence; it does not quietly drop the rows.
- **Informational** — descriptive facts (row counts, date range, detected
  currency-looking columns, return-row counts) that require no action.

The severity model and its deterministic assignment are defined in §6. The user
acknowledges warnings and proceeds to step 10, or fixes blocking issues and loops
back.

### Step 10 — Canonical normalization

Produce the canonical table(s) in `cbsi-canonical/1.0.0` for the module(s) the
source populates:

- For commerce: emit the transaction/line/product structure with canonical fields,
  including a globally unique `line_id` (source id namespaced by transaction, or a
  generated surrogate — per `canonical_data_model.md` §4.3), the money semantics of
  §4.4, and a `customer` reference.
- Apply the industry configuration's **eligibility** interpretation (e.g. which
  rows are sales vs returns vs cancellations) as *classification*, not deletion —
  the canonical stream may legitimately contain return rows, and the existing
  engine's split step is what partitions them. For retail, this keeps the classic
  "eligible purchase vs return" partition downstream, exactly as
  `split_transactions` does today.
- Attach the `ImportManifest` (immutable record; §7.1) to the frame. The
  `AnalysisRun` is a *separate* later record (§7.2) and is not written here.

Crucially, normalization does **not** compute features, aggregations, recency, or
any analytical output — those remain the engine's job. Normalization only relabels
and types columns into the canonical contract.

Output: canonical table(s) + manifest, ready for the engine or for persistence.

Failure mode: any structural violation of the canonical schema (e.g. a duplicate
**source** line id *within one transaction*, an unmappable required field) →
blocking; normalization refuses to emit an invalid canonical frame. (The same source
line id in *different* transactions is legitimate — each gets a distinct namespaced
canonical id.)

### Step 11 — Import preview

Show the user a **bounded** preview of the canonical result — a sample of rows, the
canonical field list, dtypes, row count, date span, and a summary that mirrors the
existing `DataQualityReport` vocabulary (eligible vs excluded, returns vs
purchases) where applicable. The preview is clearly labelled as a *preview/sample*
and is never presented as the full dataset or as analytical results.

Output: a rendered preview for confirmation.

### Step 12 — User confirmation (gate)

The final gate. The user confirms the canonical import. Until confirmation, no
analytics run is triggered and nothing is persisted. On **reject**, the flow
returns to step 1 (or the relevant fix step) with the attempt recorded so it is
auditable.

Output: a confirmed, **immutable** `ImportManifest` bound to the canonical frame.

### Step 13 — Persistence / processing

Two responsibilities, kept distinct:

- **Processing (in-memory)** — hand the canonical frame to the existing engine
  unchanged. The engine produces an `AnalysisBundle` exactly as today; the
  ingestion layer does not touch the bundle contract. Producing a bundle creates
  an `AnalysisRun` record (§7.2) that references the manifest; it does **not**
  mutate the manifest.
- **Persistence (future)** — store the canonical frame + manifest so the import
  is reproducible without the original file (subject to retention policy, §10).
  In Stage 12.0 this is *designed*, not built; today nothing is persisted (per UX
  spec §18 non-goals and README).

Failure mode: engine error → surfaced as an analysis error (the existing
`analysis_error` state), recorded as a failed `AnalysisRun` status; the manifest
is retained so the failure is traceable to a specific import.

### Step 14 — Import history / provenance

Record the completed import in an **import history**: an append-only list of
`ImportManifest` records (one per distinct import; §7.3), plus the `AnalysisRun`
records produced from each. The history is what makes "which numbers came from
which mapping of which file, under which analysis" answerable later (§7).

Output: a persisted (future) or in-session (current prototype) manifest appended
to history, with analysis runs listed separately against it.

---

## 5. Schema mapping design

### 5.1 What mapping is

Mapping is a total function from *selected source columns* to *canonical target
fields*, plus a set of *user-supplied constants* for required fields not present in
the file. It is represented as an explicit, serialisable `ColumnMapping` so it can
be reused, diffed, and stored in provenance.

### 5.2 Auto-suggestion

Auto-suggestion (step 5) is **advisory only**. It produces ranked
`FieldSuggestion`s with evidence and confidence. It never commits a mapping and
never fills a required field on its own authority. The synonym tables and
value-shape rules are configuration data sourced from the industry profile (see
`industry_configuration_design.md`), so a subscription profile can suggest
`subscription_start_date` while a retail profile would not.

### 5.3 Confidence

Each suggestion carries a confidence in `[0, 1]` computed from inspectable signals
(name-match strength, share of value-shape-conforming cells in the sample,
uniqueness). Confidence is used to:

- **Rank** suggestions for the user.
- **Pre-select** the highest-confidence suggestion per required field *as a
  default the user can override* — **not** as an implicit commitment.
- **Flag low confidence** (below a configurable band) so the user's attention is
  drawn to it.

Confidence never overrides a user's explicit choice and never substitutes for the
step-6 gate. A required field is "satisfied" only by an explicit mapping or an
explicit constant, regardless of suggestion confidence.

### 5.4 Ambiguity detection

Three ambiguity classes are detected and surfaced:

- **Many-source-to-one-field** — two or more source columns could map to the same
  target field. The user must pick one (or explicitly construct a derived value,
  if a future stage supports it); the flow will not arbitrarily pick.
- **One-source-to-many-fields** — a source column plausibly fits several target
  fields (e.g. a single `Amount` column that could be `line amount` or
  `unit_price`). The user resolves it.
- **Type-incompatible assignment** — a source column whose value shape contradicts
  the target field's declared type (e.g. free text assigned to a decimal money
  field). This is surfaced at mapping time and blocks the gate if the field is
  required and the contradiction cannot be converted (step 7/8).

Ambiguity is never "resolved" by guesswork that the user cannot see. Every
resolution is an explicit, recorded choice.

### 5.5 Required-field validation

A required field (per the industry profile; for retail's commerce module, at
minimum the transaction identity, customer identity, date, quantity, unit price,
and the fields that feed the engine's `TRANSACTION_COLUMNS`) must be satisfied by a
mapping or a user constant before step 7. The mapping gate is structural:
proceeding is impossible while a required field is unsatisfied. Missing
**optional** fields are allowed; the downstream consequence (a disabled capability,
not a fabricated value) is shown.

### 5.6 Type compatibility

For every proposed or chosen assignment, the system checks the target field's
declared type against the observed value shape. An assignment that is obviously
incompatible is flagged (and blocks the gate if required). The actual conversion
is attempted only in step 7, and its failures become step-8 integrity findings —
so "compatible enough to try" and "converted successfully" are distinct,
auditable states.

### 5.7 Overrides

Any auto-suggestion may be overridden by the user. Overrides are first-class and
recorded: the manifest stores both the suggestion that was present and the user's
final choice, so a later reviewer can see that a non-default mapping was applied.

### 5.8 Reusable mapping profiles

A confirmed `ColumnMapping` can be saved (future) as a named **mapping profile**
keyed by source signature (column-name set + optional header hash). On a later
import with a matching signature, the profile is offered as the preferred starting
mapping — still through the step-6 gate. Profiles are versioned and recorded in
provenance by name+version; they are never applied silently. A profile that no
longer matches the file's columns is rejected and the user re-maps.

### 5.9 The "never silently invent" invariant

This is the load-bearing rule of the whole mapping subsystem:

> The system may **suggest**, **default-with-visible-override**, and **request a
> user-supplied constant** — but it may never **invent** data the user did not
> provide or confirm.

Concretely: no silent imputation of missing customers, no fabricated dates, no
assumed country, no synthesised quantity, no invented currency. If a required
field is absent and the user does not supply a constant, the import is blocked. If
an optional field is absent, the dependent capability is disabled and said so —
the field is not back-filled. A business without commerce is **not** made to
fabricate transactions (`canonical_data_model.md` §2.1).

---

## 6. Data quality and integrity

### 6.1 Deterministic severity model

Every finding has exactly one severity, assigned by rule category. The assignment
is **deterministic and authoritative here**: the same rule has the same severity in
every step and in every other document. There is no "sometimes blocking" rule and
no severity that changes between the ingestion layer and the canonical model.

| Severity | Deterministic criterion | Effect | User action |
|---|---|---|---|
| **Blocking** | The import would violate the canonical schema, a required structural contract, referential integrity, or an exactness invariant that cannot be reconciled. | Flow stops. Cannot be accepted. | Fix mapping / type / constant / reference; re-run. |
| **Warning** | A per-row condition that changes the result if ignored and is handled by **exclusion or a disclosed transformation**, with counts reported. | Proceeds **only after explicit acknowledgement**, recorded in the manifest. | Read and acknowledge. |
| **Informational** | A descriptive fact requiring no action, or a capability that is simply disabled by a missing optional input. | None. | None. |

A **warning never silently becomes a correction or a blocking error** elsewhere.
It describes a consequence (e.g. "N rows excluded", "duplicate rows collapsed",
"currency unknown — no cross-currency aggregation"), and the consequence is
performed *as a disclosed, recorded action* — never as an undisclosed fix.

### 6.2 Rule catalogue (deterministic assignment)

| Condition | Severity | Rationale / effect |
|---|---|---|
| Required column unmapped / required field structurally absent | **Blocking** | The dataset cannot satisfy the contract. |
| Double-mapped target field | **Blocking** | Ambiguous interpretation. |
| Duplicate **source** line id **within one transaction** | **Blocking** | Identity collision; no silent overwrite (§4.3 of canonical model). The same source id across *different* transactions is legitimate and not an error. |
| Broken relationship / invalid reference (FK to a missing parent) | **Blocking** | Referential integrity. |
| Canonical schema structural violation at normalization | **Blocking** | Refuse to emit an invalid frame. |
| Timezone-aware source dates when the profile mandates tz-naive | **Blocking** | Mirrors `require_timezone_naive_dates`; cannot be silently stripped. |
| Mixing currencies without a declared exchange-rate source/time/policy | **Blocking** | No silent conversion (§5 canonical). |
| Money overflow beyond `decimal(18,4)` | **Blocking** | Unrepresentable amount. |
| Missing customer identifier (per-row) | **Warning** | Rows are excluded from customer-level features and **counted** (matches `missing_customer_rows`). The profile may *elevate* this to Blocking if it declares identity mandatory-clean. |
| Invalid date values (some rows) | **Warning** | Rows excluded and counted (matches `invalid_date_rows`); never auto-corrected. |
| Invalid quantity/price in non-return rows | **Warning** | Rows excluded and counted (matches `invalid_quantity_rows`/`invalid_price_rows`). Blocking only if the profile declares the field mandatory-clean. |
| Exact-duplicate rows **under an active dedup policy** | **Warning** | Rows are collapsed **only** when an explicit, versioned dedup policy (or a reliable duplicate identity) establishes they are duplicates — never merely because values match. The collapse is a disclosed, counted, recorded transformation; the count is shown and acknowledged (§6.3). Default for a new source is **preserve** (canonical §4.3.1). |
| Identical rows, **no** dedup policy active | **Informational** | Rows are preserved as distinct source records; counted, not collapsed. |
| Returns / cancellations / refunds present | **Informational** | Classified and counted; not an error. A *usable*-return issue (bad date/magnitude) is a Warning. |
| Unknown / `unspecified` currency with amounts present | **Warning** | No cross-currency aggregation is permitted; no rate is guessed. Informational if no amounts. |
| Insufficient history for observation + prediction window | **Warning** | The churn/forecast capability is disabled for that dataset; stated, not guessed. |
| Missing optional field / column | **Informational** | Dependent capability is disabled; never back-filled. |
| Unmapped extra source column | **Informational** | Ignored. |
| Ragged rows / inconsistent field counts | **Warning**; **Blocking** if it prevents parsing a required field | Surfaced, never auto-padded. |

> **Retail dedup realisation.** For Online Retail II the active dedup policy is
> `collapse_exact`, and it is realised at the **same stage as today** (the existing
> pipeline's `drop_duplicates` inside `split_transactions`, `src/cbsi/preprocessing/
> transactions.py`). Whether the collapse occurs in the adapter or in the existing
> preprocessing step, the reconciliation is with the engine's `duplicate_rows` bucket
> — it is **not** treated as a divergence. The default-preserve rule applies to new
> sources, not to the preserved retail path.

### 6.3 Exclusions and row accounting (formal partition)

Row accounting uses **two distinct layers**: a **primary disposition** (a strictly
mutually-exclusive partition) and **secondary diagnostics** (overlapping counters). Do
not mix them, and do not add diagnostics into the partition sum.

**Generic contract (every industry and source profile).** The seven buckets in (a)
below are the **Online Retail II / retail compatibility** taxonomy — they describe the
existing commerce pipeline and are **not** a universal taxonomy for other industries.
Every industry/source profile instead **defines its own** primary row-disposition
taxonomy appropriate to its data domain, subject to these invariants:

- **Mutually exclusive.** The profile's primary buckets partition the input: every row
  is assigned to **exactly one** bucket by that profile's cleaning precedence (the
  first matching rule wins).
- **Total.** **All input rows are accounted for exactly once** in the profile's primary
  partition; the primary buckets sum exactly to `input_rows`.
- **Versioned and recorded.** The bucket **definitions, precedence and exclusion rules**
  are part of the versioned profile (and schema) and are recorded in the manifest's
  `row_accounting`.
- **Diagnostics stay separate.** Secondary diagnostics may overlap but are **never**
  added to primary partition totals (see (b)).
- **Structural parse failures are not row buckets.** A structural failure that prevents
  row-level interpretation (an unreadable sheet, a broken record layout, a file that
  will not parse) is accounted for **separately at dataset/import level** — never
  silently omitted and never forced into a row bucket (see (c)).
- **No fabricated categories.** A profile does not invent categories its domain lacks:
  a subscription or customer-event dataset defines its own buckets and needs **no
  artificial purchase, return or invoice categories**.

**(a) Primary disposition for the retail profile — a strictly mutually-exclusive
partition.** For Online Retail II / the retail compatibility profile, every raw input
row belongs to **exactly one** primary bucket, assigned by the cleaning **precedence**
(the first matching rule wins, as `split_transactions` does today):

| # | Primary disposition (mutually exclusive) | Engine `DataQualityReport` field |
|---|---|---|
| 1 | Duplicate (collapsed by the active dedup policy) | `duplicate_rows` |
| 2 | Missing customer identifier | `missing_customer_rows` |
| 3 | Return / cancellation | `return_rows` |
| 4 | Invalid date | `invalid_date_rows` |
| 5 | Invalid quantity (non-return) | `invalid_quantity_rows` |
| 6 | Invalid price (non-return) | `invalid_price_rows` |
| 7 | Eligible purchase | `eligible_purchase_rows` |

Invariant: **rows 1–7 sum exactly to `input_rows`** — no row is in two primary
buckets, none is omitted. The precedence (duplicate → missing-customer →
return → invalid-date → invalid-quantity → invalid-price → eligible) is the
existing Online Retail II precedence and is preserved unchanged — categories,
vocabulary, counts and cleaning behaviour included. A row that is,
say, both a duplicate *and* has a missing customer id is counted **once**, as a
duplicate (precedence), not twice.

**(b) Secondary diagnostics — may overlap; never additive.** Some counts describe
a *property* of rows that are already in a primary bucket, so they are
**diagnostics, not partition buckets**. This rule holds for every profile, and each
profile names its own such counters. They must never be summed with the primary
buckets. For retail:

- `unusable_return_rows` — a **subset of `return_rows`** (returns whose date or
  magnitude is unusable). It is *inside* bucket 3, not a separate bucket.
- `usable_return_rows` = `return_rows − unusable_return_rows` — **derived**, not
  an independent count.
- `cancellation_rows` — the `C`-prefix subset *inside* `return_rows`.
- `return_missing_customer_rows`, `negative_quantity_return_rows`, and similar —
  subset diagnostics.
- `excluded_rows` = buckets 1–6 summed — a **derived total**, not a bucket.

An overlapping diagnostic (e.g. `unusable_return_rows`) is presented as a
breakdown of its parent bucket and labelled as such; the UI and manifest show the
partition and the diagnostics in separate groups.

**(c) Recording and reconciliation.** Nothing is silently dropped: each primary
bucket and each diagnostic is shown in the preview and written to the manifest's
`row_accounting` (partition) and `row_diagnostics` (overlapping counters), together
with the profile/schema version that fixes the taxonomy. **Structural parse failures
that prevent row-level interpretation are recorded at dataset/import level** (e.g. a
per-dataset/sheet parse-error entry that fails the dataset or blocks the import),
separately from the row partition — they are neither dropped nor counted as rows. For
retail, the ingestion partition must reconcile with the engine's
`DataQualityReport`, **after accounting for where the profile's dedup policy is
realised** (the retail `collapse_exact` happens inside the existing preprocessing —
see the note in §6.2 — so it is reconciled, not flagged); any *unexplained* divergence
is surfaced as a Warning (it indicates a conversion discrepancy). The vocabulary and precedence of `DataQualityReport`
(`eligible_purchase_rows`, `missing_customer_rows`, `return_rows`,
`invalid_date_rows`, `invalid_quantity_rows`, `invalid_price_rows`, …) are
preserved exactly; the existing counters that overlap (e.g. `unusable_return_rows`
vs `return_rows`) are documented here as **diagnostics, not additive partition
buckets**.

### 6.4 All-rows vs sampling

- **Full pass (never sampled):** required-field presence, structural integrity,
  referential integrity, duplicate-line-id detection, currency-consistency, and
  money-range checks.
- **Sample permitted (bounded):** recognition hints (step 5) and the *examples*
  attached to a finding for display.
- A required field is never declared "satisfied" and a structural check is never
  declared "passed" on the basis of a sample.

### 6.5 Anti-fabrication rules (blocking)

- A user constant may fill a *descriptive* required field (e.g. `country =
  "United Kingdom"` for a single-country business) but may **not** fabricate a
  *behavioural identity* (a constant `customer_id` for all rows is blocked, because
  it would collapse every customer into one and produce meaningless features).
- A constant may not override a source column's real values for an identity or
  measure field; constants fill *absent* fields only.
- Imputation, back-fill, "smart fill", and synthesised transactions/products for a
  business that lacks them are explicitly out of scope and blocked.

### 6.6 Relationship to the existing `DataQualityReport`

The existing engine already produces a mutually-exclusive row accounting
(`input_rows`, `duplicate_rows`, `missing_customer_rows`, `return_rows`,
`invalid_date_rows`, `invalid_quantity_rows`, `invalid_price_rows`,
`eligible_purchase_rows`, `unusable_return_rows`). For the retail profile, the first
seven exclude/eligible counts form the **mutually-exclusive partition** (sum =
`input_rows`); fields such as `unusable_return_rows` and `usable_return_rows` are
**derived diagnostics inside a bucket, not additive partition entries** (§6.3). The
ingestion quality layer **reuses this vocabulary** for retail so pre-engine and
post-engine counts reconcile; the existing cleaning precedence and eligibility rules
are preserved unchanged by the retail adapter (§9). This seven-count partition is the
**retail profile's** primary taxonomy, not a universal scheme: every other industry
profile defines its own mutually-exclusive primary disposition taxonomy under the
generic contract in §6.3.

---

## 7. Provenance and reproducibility

Two distinct conceptual records, with separate lifecycles:

- **`ImportManifest`** — immutable after a confirmed import; describes *what was
  imported and how*.
- **`AnalysisRun`** — a separate record that *references* a manifest; describes
  *one analysis performed on that import*.

An analysis never mutates the manifest it references.

### 7.1 `ImportManifest` (immutable)

Every confirmed import produces an immutable `ImportManifest` (a design object;
nothing is persisted in Stage 12.0). It records what is needed to reproduce the
canonical data from the raw source:

| Field | Content | Purpose |
|---|---|---|
| `manifest_version` | Manifest schema version | Evolve the manifest safely |
| `import_id` | Stable identity of this import (`identity_key`, §7.3) | Reference target for analysis runs |
| `source.kind` | `csv` / `excel` / (future `rest`/`db`/`stream`) | Source class |
| `source.adapter` | Adapter id + version (e.g. `online_retail_ii/1.0`, `csv/1.0`) | Which adapter interpreted the bytes |
| `source.filename` | Original filename | Human traceability |
| `source.byte_size` | Size in bytes | Fingerprint component |
| `source.mtime_ns` | Modification time (ns) | Fingerprint component |
| `source.content_hash` | SHA-256 of raw bytes | **Strong** fingerprint |
| `source.timezone` | `declared(<zone>)` or `unknown` | Timestamp interpretation (canonical §6) |
| `timestamp_mode` | `source_local` or `utc_normalized` | What the naive timestamps mean (canonical §6) |
| `imported_at` | UTC timestamp | When the import ran |
| `dataset_selection` | Ordered worksheet name(s) (Excel) / table or dataset identifier (CSV/DB) actually imported | Which data slice was read |
| `source_columns` | Source header names + inferred raw dtypes | Mapping context |
| `mapping` | `(source_column → target_field)` + constants, each with origin & confidence | Exactly how columns were interpreted |
| `mapping_profile` | Name+version of a reused profile, if any | Reproducible reuse |
| `parsing_config` | Parsing/transformation configuration + version: encoding, delimiter, header-row handling, date-parse policy, **duplicate-handling policy** (default preserve; retail compatibility collapse) | Deterministic, reproducible interpretation |
| `validation_results` | All `Finding`s (rule, severity, counts, examples) + `acknowledged_warnings` | What was observed & accepted |
| `cleaning_transformations` | Ordered, explicit transforms applied (trim, encoding, delimiter, date parse policy, duplicate collapse) | No hidden steps |
| `row_accounting` | Primary mutually-exclusive partition counts for the active profile's taxonomy (retail: the seven buckets; sum = `input_rows`), plus the profile/schema version that fixes it | Reconciles with engine report (§6.3) |
| `row_diagnostics` | Secondary overlapping diagnostic counters (e.g. `unusable_return_rows`), labelled non-additive | Breakdown, never summed into the partition |
| `canonical_schema_version` | `cbsi-canonical/1.0.0` | Downstream contract version |
| `industry_config_version` | Profile id + version used | Which definitions applied |

The manifest does **not** contain analysis results, analysis configuration, or
analysis run ids; those live in `AnalysisRun`.

### 7.2 `AnalysisRun` (separate, references a manifest)

Each time an analysis is performed on an import, a separate `AnalysisRun` record
is created:

| Field | Content | Purpose |
|---|---|---|
| `analysis_run_id` | Stable id of this run | Reference by outputs |
| `import_id` | FK → the `ImportManifest` | Which import was analysed |
| `analysis_config` | Config + version (e.g. `AnalysisConfig`) | Reproducible parameters |
| `target_definition` | Target kind + all params + version (see `industry_configuration_design.md` §4) | Which target produced the labels |
| `industry_config_version` | Profile id + version | Which definitions applied |
| `canonical_schema_version` | Schema version consumed | Downstream contract |
| `executed_at` | UTC timestamp | When the run happened |
| `status` | `ok` / `error` (+ reason) | Outcome |
| `output_refs` | References to result objects / bundle fingerprint | Result provenance |
| `model_versions` | Selected model + library/software versions | Model provenance |

Multiple `AnalysisRun`s may reference the same `ImportManifest` (e.g. re-running
with a different target). The manifest is never modified by any of them.

### 7.3 Import identity and re-import semantics

An import's identity (`identity_key`) captures **every input that materially
determines the canonical import** — not just the file bytes. Omitting any of these
would let two genuinely different imports collide. The identity is the SHA-256 of
a **deterministically serialised** identity document containing:

| Component | Field | Why it is in the identity |
|---|---|---|
| Source bytes | `source.content_hash` | Different bytes are a different import |
| Source class + adapter | `source.kind`, `source.adapter` (id + version) | Same bytes parsed by a different adapter version can produce different canonical data |
| Selected data slice | `dataset_selection` (ordered worksheet/table/dataset ids) | The *same bytes* with a *different sheet selected* are a different import |
| Canonical contract | `canonical_schema_version` | A schema change alters normalization |
| Industry definitions | `industry_config_version` (profile id + version used for **normalization**) | Different profile/version alters canonical output |
| Column interpretation | `mapping_digest` = hash of the confirmed `ColumnMapping` (assignments + constants + origins) | Different mapping = different import |
| Parsing/transformation | `parsing_digest` = hash of `parsing_config` + version (encoding, delimiter, header handling, date-parse policy, duplicate-handling policy) | Same bytes → different interpretation ≠ same import |

**Deterministic serialisation before hashing.** The identity document is serialised
in a canonical form — UTF-8, keys sorted lexicographically, arrays order-significant,
explicit `null`s, no insignificant whitespace, no locale-dependent formatting — and
then hashed with SHA-256 to produce `identity_key`. Because the serialisation is
canonical, the same logical inputs always yield the same key and any changed input
yields a different key. (`mapping_digest` and `parsing_digest` are themselves
canonical hashes of their sub-objects, so the identity is a hash of hashes.)

**Identical bytes, different selected sheet → distinct logical imports.** Because
`dataset_selection` is part of the identity, importing sheet `Year 2010-2011` from a
workbook is a different `identity_key` from importing sheet `Year 2009-2010` from the
**same bytes**. They are two imports with the same `content_hash` but different
`dataset_selection` — correctly treated as distinct, not conflated.

**Analysis-only configuration is excluded.** Analysis parameters — target selection
and `TargetDefinition`, clustering/feature configuration, thresholds, model choice —
do **not** enter `identity_key`; they live in `AnalysisRun` (§7.2). Two analyses with
different targets over the same confirmed import share one manifest and differ only
in their runs.

Consequences:

- **Same file, same adapter, same sheet(s), same mapping, same parsing config, same
  versions imported again** → the same `identity_key`; recognised as an
  *already-imported* dataset (reuse offered). Running analytics again creates a new
  `AnalysisRun`, not a new manifest.
- **Selected sheet / mapping / parsing / adapter / profile / schema changed** → a
  **different** component → a **new** `identity_key` → a **new** `ImportManifest`;
  the old manifest is untouched. Every re-interpretation is auditable.
- **Source file changed** (different `content_hash`) → a **new** import, even if the
  filename matches (§7.4).
- **New analysis on an existing import** → a new `AnalysisRun` referencing the same
  manifest; the manifest is never mutated.

### 7.4 Reproducibility contract

Given the manifest **and** the original raw source (matched by `content_hash`), the
canonical data — and therefore any `AnalysisRun` recorded against it — is
reproducible. If the raw source is unavailable (retention expiry), the manifest
still proves *what* was imported and *how*, even though byte-reproduction is no
longer possible; this limitation is stated wherever a restored-from-manifest
result is shown.

The content hash is the integrity anchor: if a file's `content_hash` differs from
the manifest, it is a *different dataset* and must not be treated as the same
import even if the filename matches. Size+mtime alone are insufficient (they match
the existing cache key in the current app, which is appropriate for *caching* but
not for *provenance*); provenance requires the content hash (ADR-005).

### 7.5 Mapping the current cache key

The current Streamlit cache (`st.cache_data(max_entries=2)`, keyed on
`resolved_path, size, mtime_ns`) is a **performance** cache, not a provenance
record. The manifest deliberately uses a stronger content hash and additional
fields. The two coexist: the cache decides *whether to recompute*; the manifest
decides *what an import was*. Stage 12.0 does not change the cache.

---

## 8. Error-handling boundaries

- **Ingestion errors** (file unreadable, mapping invalid, blocking validation)
  are handled *inside* the ingestion layer and never reach the engine. They are
  presented in the flow with a fix path.
- **Engine errors** (e.g. insufficient class diversity, empty eligible set) are
  surfaced through the existing `analysis_error` state and are *not* re-wrapped or
  reinterpreted by ingestion. They are recorded as a failed `AnalysisRun`; the
  manifest is retained so the failure is attributable to a specific import.
- **No silent recovery.** Every recovery action (override, constant, acknowledged
  warning, re-map, duplicate collapse) is an explicit recorded event. There is no
  "auto-fix and continue".
- **Fail-closed on ambiguity.** When the system cannot proceed faithfully, it stops
  rather than guessing.

This mirrors the current project's hard stance (README "Interpretation notes";
UX spec §14.2 caveat registry): the system reports what it was given and what it
did to it, and refuses to fabricate.

---

## 9. Preserving the Online Retail II implementation

The design is only acceptable if it cannot perturb the existing numbers. The
compatibility contract (also in `canonical_data_model.md` §8 and ADR-008):

1. **Online Retail II is an adapter, not a special case in the engine.** The
   adapter reads the two year-sheets, applies the existing eight-column rename,
   coerces dates with `errors="coerce"`, and concatenates — producing the *same*
   canonical frame `load_transactions` produces today.
2. **Analytical outputs are gated by hashes.** The workbook SHA-256
   (`bcbe73b3…2f2e980`) and the exact counting invariants
   (raw 1,067,371 → eligible 779,425 → 5,878 customers) are the acceptance gate:
   any future ingestion work must leave the Online Retail II `AnalysisBundle`
   byte-identical, checked against frozen gold hashes.
3. **No engine change.** The engine continues to consume exactly
   `TRANSACTION_COLUMNS`. The generalised importer additionally emits canonical
   line-level and reference structure for *other* sources, but for Online Retail II
   it emits the identical transaction frame the engine has always consumed.
4. **Return semantics preserved.** The retail adapter reproduces the current
   `"C"`-prefix / negative-quantity detection and absolute-quantity return storage
   exactly; it does not assign `refund` or invent discounts the source lacks
   (`canonical_data_model.md` §4.5).
5. **Money stays float-identical.** The retail boundary passes the numeric
   `quantity`/`unit_price` so the engine's own float arithmetic is unchanged
   (`canonical_data_model.md` §5); canonical decimal money is a stored derived
   representation, not the engine's monetary source for retail.
6. **Regression proof.** A future implementation is "done" only when the real
   workbook produces byte-identical bundle outputs against the pre-Stage-12
   baseline (the same fixture-comparison discipline the UX spec §16.2.4 already
   requires for presentation work).

Nothing in this document authorises changing the workbook, its row counts, the
cleaning/eligibility rules, feature definitions, clustering, the churn target or
any other protected aspect listed in the Stage 12.0 brief.

---

## 10. Future integration extension points (assessed, not built)

The 14-step flow is deliberately source-shaped at step 1–3 and source-agnostic
from step 4 onward. This is the extension seam for non-file sources.

### 10.1 REST APIs

A future `RestSourceAdapter` would: authenticate (out-of-band secret), paginate a
resource, land the pages as one or more raw tables, then hand them to step 4
(schema inspection) unchanged. Steps 4–14 are identical. The manifest records the
endpoint (redacted), query parameters, page count, and a content hash of the
landed payload instead of a file hash. **Assessment:** feasible with the current
generic steps; blocked on auth/secret handling and rate-limit policy (out of scope
here). No new dependency required in principle (stdlib HTTP), but a production
connector would likely justify one — deferred (ADR-006/ADR-010).

### 10.2 Database connectors

A `DatabaseSourceAdapter` would run a parameterised query, land the result set as a
raw table, and hand it to step 4. Steps 4–14 unchanged. The manifest records a
**query fingerprint** (normalised SQL hash + parameters hash) instead of a file
hash, plus the connection's database/schema identifiers (not credentials).
**Assessment:** feasible; blocked on connection/secret management, and on
read-only enforcement and row-limit policy. A DB-API driver would be a new
dependency — deferred.

### 10.3 Event streams

An `EventStreamSourceAdapter` is the most divergent: events arrive incrementally
and must be windowed before the batch-oriented engine can consume them.
Assessment: the canonical model's Behaviour module (`CustomerEvent`) is *Planned*
and reserves the necessary structure, so *storage* of events is modelled; but the
*engine* is built for batch snapshots. A future stage would materialise a window of
events into canonical transaction lines before step 4, plus define watermarks and
late-arrival handling. **Assessment:** a genuine future extension, not a near-term
one; explicitly not claimed as supported.

### 10.4 What stays unchanged

For all future sources, steps **4–14** (inspection, recognition, mapping,
conversion, validation, reporting, normalization, preview, confirmation,
persistence, provenance) are source-independent. Only step 1–3 (acquire + select)
and the "fingerprint" definition in the manifest vary by source. This is the
architectural payoff of a canonical-centred design.

### 10.5 Production concerns flagged for later stages (not built)

Multi-business workspaces; tenant isolation; authentication; role-based access
control; secure credential & data-at-rest storage; deletion/retention policy;
tamper-evident audit log; a service API; scheduled and incremental imports; model
versioning & registry; cloud deployment. Each is a real requirement for a
multi-tenant product; each is out of scope for Stage 12.0 and is assessed (not
implemented) in `architecture_decision_records.md` (ADR-010) and
`stage_12_0_execution_report.md`. The current repo's UX spec §18 lists most of
these as explicit non-goals *for the current application*, which the design stage
respects: this document does not add any of them to the current app.

---

## 11. Design invariants (summary)

1. **Adapter, not rewrite** — the engine is untouched; Online Retail II is
   hash-gated to byte-identical outputs. (ADR-001, ADR-008)
2. **Canonical frame is the engine's input** — `cbsi-canonical/1.0.0`'s commerce
   module maps onto `TRANSACTION_COLUMNS`; other modules are optional and not
   force-fitted into transactions. (ADR-002)
3. **Confirm before commit** — no analytics run and no persistence before step 12.
   (ADR-004)
4. **Never silently invent** — suggest/default/request, never fabricate; missing
   required → block; missing optional → disable capability and say so.
5. **Deterministic severity, count and disclose** — one severity per rule; warnings
   describe consequences and are acknowledged; exclusions are counted; nothing is
   silently fixed. (§6)
6. **Fail closed on ambiguity** — stop rather than guess.
7. **Provenance is content-hashed and split** — an immutable `ImportManifest`
   (content hash) and separate `AnalysisRun` records; analysis never mutates the
   manifest. (ADR-005)
8. **Explicit money and timezone contracts** — decimal-safe money, no invented
   currency, no invented timezone; retail float/naive behaviour preserved.
   (ADR-007)
9. **No new dependency in Stage 12.0** — the design uses the existing stack; any
   future dependency is a separate, justified decision. (ADR-009)

---

## 12. What this stage does and does not do

- **Does:** specify the ingestion flow, mapping, deterministic severity model,
  split provenance, money/timezone contracts, and extension points; establish the
  adapter compatibility contract.
- **Does not:** implement any of it; add dependencies; modify the engine, the
  workbook, the application pages, or any protected file; persist anything; touch
  auth/db/deployment.

See `stage_12_0_execution_report.md` for the verification that this document
matches the current source and that no prohibited file was modified.
