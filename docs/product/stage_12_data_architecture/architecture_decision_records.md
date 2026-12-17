# Stage 12.0 — Architecture Decision Records

Status of every ADR below: **Proposed** (design-stage decision; no implementation in
Stage 12.0) unless marked otherwise. Each ADR records the context, the decision,
the alternatives considered, the consequences, the **compatibility implications**
(especially for the protected retail pipeline), and its status.

> **Revision note (Stage 12.0 corrections).** ADR-002 now separates the shared
> foundation from optional business-domain modules; ADR-003 references the full
> `TargetDefinition` contract; ADR-005 and the new ADR-012 separate the immutable
> `ImportManifest` from `AnalysisRun`; ADR-006 records the typed-dataclass profile
> format and centralised KPI registry; ADR-007 records the decimal-safe money
> decision and the timestamp/timezone contract; ADR-011 defines **globally unique**
> transaction-line identity; ADR-012 completes the import-identity digest; the new
> ADR-013 defines an explicit duplicate-row policy. A "Recommended owner decisions"
> section (§13) is added.

Repository facts referenced here were verified against the working tree at
`a64f3cc473ae25560344d5b08651dd09202e074b` (branch `main`). Protected-file
hashes (unchanged by this stage):

- `pyproject.toml` — `898fe273…c681c4e7`
- `uv.lock` — `fa49b774…a7a91f45`
- `data/raw/online_retail_II.xlsx` — `bcbe73b3…2f2e980`
- `README.md` — `7be741a3…17fcdf18`

---

## ADR-001 — Generalise via an adapter seam, not an engine rewrite

**Status:** Proposed (accepted as the design stance for Stage 12).

**Context.** The product must, in future, accept other businesses' data and other
industries. The current analytics engine is already source-agnostic: it consumes
the eight-column canonical frame `TRANSACTION_COLUMNS`
(`src/cbsi/data/schema.py`) and the only source-bound code is the loader
`src/cbsi/data/ingestion.py` (`EXPECTED_SHEETS`, `SOURCE_TO_CANONICAL`, per-sheet
rename + concat). The methodology is protected and must not move.

**Decision.** Introduce a canonical-centred ingestion layer *below* the existing
canonical frame boundary and keep the analytics engine unchanged. The engine keeps
consuming exactly `TRANSACTION_COLUMNS`; a generalised importer produces that frame
(plus extra canonical structure for non-retail sources). The Online Retail II
loader becomes a first-class, hash-gated adapter.

**Alternatives considered.**
- *Rewrite the engine to be config-driven end-to-end.* Rejected: high risk to
  protected methodology and byte-identical results; violates the Stage 12.0 brief.
- *Fork the app per industry.* Rejected: unmaintainable, duplicates methodology,
  and multiplies drift risk the project already works hard to prevent.
- *Keep the loader as-is and only add a new parallel app.* Rejected: does not
  deliver a shared product and re-implements the engine.

**Consequences.** ✅ Minimal risk to the protected engine; results stay reproducible.
⚠ A generalised importer must emit, for Online Retail II, the *identical* frame the
current loader emits (enforced by ADR-008).

**Compatibility implications.** None for retail: the engine is untouched and the
retail adapter's output is hash-gated byte-identical (ADR-008).

**Unresolved.** Whether the Online Retail II adapter is a sibling of, or a special
case inside, the CSV/Excel adapter — a 12.1+ implementation detail.

---

## ADR-002 — Foundation + optional business-domain modules (not a universal transaction core)

**Status:** Proposed.

**Context.** An earlier draft treated Customer, Transaction, TransactionLine and
Product as a universal "core" that every industry must populate. That conflicts
with the goal of supporting businesses whose primary records are subscription
lifecycles, behavioural events, contracts or interactions rather than conventional
purchases. A business should not have to fabricate transactions, products or
invoices merely to use CustomerLens.

**Decision.** The canonical model separates:

- **Shared customer-intelligence foundation** — Customer identity and
  identity-resolution boundary, provenance, validation/data-quality, industry
  configuration, analytical orchestration, feature/target definitions, and
  explainability/reporting contracts. Prerequisite for *any* analytics.
- **Optional business-domain modules** — **Commerce** (Transaction,
  TransactionLine, Product), **Subscriptions** (Subscription), **Behaviour**
  (CustomerEvent); and reserved **Contracts & accounts** (Contract, Account) and
  further future entities (Session, Interaction, Campaign, SupportTicket). A
  business populates only the modules that match its structure.

The *currently implemented* analytics engine analyses the **commerce** module only;
that is the only path built today. The split ensures a future subscription-only
business uses its module's analytics path rather than synthesising transactions —
but that path is not built and is not claimed.

**Alternatives considered.**
- *Universal transaction core (the earlier draft).* Rejected: forces fabrication
  for non-commerce businesses; conflicts with the "never invent" stance.
- *Flat single-table canonical schema.* Rejected: cannot express subscriptions,
  line-level detail, or events without lossy squeezing.
- *All entities required.* Rejected: reserves/forces entities no current source
  needs.
- *Fully normalised enterprise schema with everything required.* Rejected as
  over-reach; optional/reserved is the honest middle.

**Consequences.** ✅ Industry-neutral foundation; retail maps losslessly via the
commerce module; non-commerce businesses are not forced to fabricate.
⚠ Adds a module-selection concept to the profile; the engine still only has a
commerce path today.

**Compatibility implications.** Retail maps its transactions through the Commerce
module, whose **flat projection** is exactly today's `TRANSACTION_COLUMNS`; the
engine is unchanged and byte-identical (ADR-008).

**Unresolved.** Where exactly the foundation/module boundary sits for
identity-resolution merging (not implemented) — a future decision.

---

## ADR-003 — Industry-specific definitions are externalised; churn is per-profile via a `TargetDefinition` contract

**Status:** Proposed.

**Context.** Some analytical choices are currently module constants: the single
90-day churn prediction window, the feature set, the clustering candidate set, and
the insight bands `1.20`/`0.80` with the six-category precedence. They are correct
for retail but are *interpretations*, not universal truths. The brief is explicit:
**churn must not have one universal definition.**

**Decision.** Introduce a versioned `IndustryProfile` holding the industry-specific
definitions — active module(s), source adapter specs, column synonyms, required
fields, return rules, feature specs, **`TargetDefinition`** (the full versioned
contract: target kind, labels, eligible population, observation cutoff/window,
prediction horizon, required history, data-sufficiency, event/status
interpretation, gross/net convention, censoring, leakage prevention, evaluation
requirements, version), clustering spec, insight spec, and a **reference** to the
centralised KPI registry. Shared *machinery* stays in the engine. The **default
retail profile transcribes today's constants exactly** (target pinned to the 90-day
inactivity proxy; see `industry_configuration_design.md` §4.3).

**Alternatives considered.**
- *Keep constants in code; document intent.* Rejected: cannot express a second
  industry without forking; the brief forbids a universal churn definition.
- *One global churn definition parameterised only by window length.* Rejected:
  subscription/telecom churn is contractual, not an inactivity proxy; a length
  parameter cannot express that.

**Consequences.** ✅ Different churn definitions become expressible without forking
the engine. ✅ Retail behaviour preserved by a faithful default profile (gated by
ADR-008). ⚠ A malformed profile/target must fail loudly (strict typed load).

**Compatibility implications.** Retail is preserved only if the default retail
profile and its `TargetDefinition` reproduce today's churn (90-day inactivity,
gross proxy, three snapshots) byte-for-byte.

**Unresolved.** The minimal vs. extended `TargetDefinition` field set
(§`industry_configuration_design.md` §12).

---

## ADR-004 — Ingestion is multi-step and user-confirmed; nothing commits before confirmation

**Status:** Proposed.

**Context.** Generalised ingestion must never silently invent data or run analytics
on an unconfirmed interpretation. The project's ethos is "report what you were
given and what you did to it; never fabricate".

**Decision.** A 14-step flow (`ingestion_architecture.md` §4) with three hard
gates: column mapping (step 6), quality review (step 9), final confirmation
(step 12). No analytics run and no persistence occurs before step 12. Blocking
findings cannot be accepted. Warnings require explicit acknowledgement that is
recorded. A failure to proceed is preferred over a guess.

**Alternatives considered.**
- *One-shot "drop file and run".* Rejected: no room to catch mis-mapping before a
  misleading result.
- *Auto-map without a gate.* Rejected: a wrong auto-map would already have produced
  silently wrong analytics before the user saw it.

**Consequences.** ✅ Faithful, auditable imports. ⚠ More user steps; obvious
defaults may be streamlined later (still visible and overridable).

**Compatibility implications.** None for retail: the Online Retail path and its
outputs are unchanged; the flow formalises what the current app already does
(load → explicit "Run analysis" → display).

**Unresolved.** Exact UX of gates; whether low-confidence required fields can be
pre-selected (design says default-with-visible-override, never implicit).

---

## ADR-005 — Provenance is anchored by a content hash in an immutable import manifest

**Status:** Proposed.

**Context.** Reproducibility requires answering "which exact file, mapped how, with
which definitions, produced these numbers?" The current Streamlit cache keys on
`(resolved_path, size, mtime_ns)` — adequate for caching, insufficient for
provenance (a different file can share size+mtime; a moved file changes path).

**Decision.** Every confirmed import produces an immutable `ImportManifest`
(`ingestion_architecture.md` §7.1) recording: source kind + adapter id/version,
filename, size, mtime, **SHA-256 content hash**, source timezone status and
`timestamp_mode`, import time, the ordered `dataset_selection`, source columns + raw
dtypes, the full mapping (with origin + confidence), any mapping profile name+version,
the `parsing_config` (+ duplicate policy), validation findings + acknowledged
warnings, cleaning transforms, the row-accounting partition and diagnostics, canonical
schema version, and industry config version. The content hash is the integrity anchor,
and the import's `identity_key` (§7.3) is a deterministic digest over these binding
inputs. The manifest does **not** contain analysis results or analysis-run ids (those
are in `AnalysisRun`, ADR-012). **Manifest storage:** a versioned-JSON design; durable
persistence is deferred.

**Alternatives considered.**
- *Reuse the cache key (path/size/mtime).* Rejected: not tamper-evident; collides;
  breaks on move.
- *Fold analysis results into the manifest.* Rejected: would force mutation of an
  "immutable" record and conflate provenance with results (ADR-012).

**Consequences.** ✅ Import → number traceability. ✅ Detects a swapped source file.
⚠ Requires hashing the raw source (cheap here) and a place to store manifests
(future persistence; in-session only for a prototype).

**Compatibility implications.** Purely additive to retail; the workbook's tracked
SHA-256 (`bcbe73b3…`) is the existing gate this extends.

**Unresolved.** Exact JSON schema of the manifest; retention policy interaction
with byte-reproducibility.

---

## ADR-006 — Use the existing stack; typed-dataclass profiles; centralised KPI registry; defer DB/columnar

**Status:** Proposed.

**Context.** The current stack is Python 3.11–3.14, pandas, scikit-learn, numpy,
matplotlib, openpyxl, streamlit. Any new dependency is out of scope for Stage 12.0.

**Decision.** Design ingestion and the canonical model on the existing stack:
canonical tables as pandas DataFrames; CSV via pandas; Excel via `openpyxl`.
**Profile format: typed Python dataclasses initially** (strict, validated, no new
dependency); JSON is used only as the serialisation format for the manifest and
`TargetDefinition` transport. **KPI definitions live in the existing
`cbsi.profiling.kpis` registry, referenced by version** — not duplicated in the
profile. Do **not** introduce a database, ORM, or columnar/Parquet layer now.

**Alternatives considered.**
- *Adopt SQLite/DuckDB/Postgres now.* Rejected: new dependencies; not needed to
  design the model; the brief forbids dependency changes.
- *Parquet/Arrow store.* Rejected now: dependency; valuable only at scale later.
- *YAML profiles.* Rejected: no YAML in stdlib; dataclasses/JSON avoid a dependency.
- *Inline KPI definitions in the profile.* Rejected: duplicates the existing
  registry and invites drift.

**Consequences.** ✅ No dependency churn; design implementable on today's stack.
⚠ Large-scale deployment will eventually need a real store (later decision).

**Compatibility implications.** None: KPI formulas stay in the registry the current
dashboard already uses; retail numbers unchanged.

**Unresolved.** When/whether to adopt a durable store.

---

## ADR-007 — Money is decimal-safe at the canonical boundary with an explicit retail float conversion; timestamps are tz-naive with declared-or-unknown timezone

**Status:** Proposed.

**Context.** The current dataset has `unit_price` as a float and naive invoice
timestamps; the engine rejects timezone-aware input (`require_timezone_naive_dates`
in `src/cbsi/preprocessing/transactions.py`) and computes monetary as
`quantity * unit_price`. Floating-point money can drift; naive dates are only safe
if the timezone is declared or explicitly unknown.

**Decision.**
- **Money:** canonical monetary values use decimal-safe representation
  (`decimal(18,4)`); currency is explicit when known and `unspecified`/`unknown`
  otherwise — never an invented ISO code; no currency conversion without a declared
  exchange-rate source, timestamp and policy. **The float-based engine is fed by a
  documented adapter**: for Online Retail II the adapter passes numeric `quantity`
  and `unit_price` so the engine performs its **own float arithmetic exactly as
  today**; canonical decimal `line_revenue` is a stored derived field, not the
  engine's monetary source for retail. The engine is **not** converted wholesale to
  Decimal. Rounding (4 dp, round-half-to-even), precision and overflow boundaries
  are recorded: `decimal(18,4)` has precision 18 including four fractional digits,
  so it leaves **fourteen integer digits** and a maximum magnitude of
  `99,999,999,999,999.9999`.
- **Timestamps:** canonical timestamps are always stored **naive**, but the meaning
  of the naive value is recorded explicitly as `timestamp_mode`:
  - **Default — `source_local`:** the value is the source's local wall-clock time;
    the manifest records `source.timezone = declared(<zone>)` or `unknown`. For
    Online Retail II the timezone is **unknown** and is **not** assumed; no
    normalisation is performed (normalising would change day boundaries).
  - **Opt-in — `utc_normalized`:** the source-local instant is converted to UTC and
    the result stored naively, so the stored value represents **UTC wall-clock
    time** (not local time); this mode requires a **declared** source timezone
    (never an unknown one), and the declared zone + conversion policy are recorded.
  In either mode, ambiguous (DST fall-back) and nonexistent (spring-forward) local
  times are handled explicitly when a conversion is performed — never silently. A
  timezone is never invented. Exclusive cutoffs compare strictly on the stored naive
  timestamp; day-granularity features compare normalised dates, exactly as today.

**Alternatives considered.**
- *Plain floats everywhere.* Loses precision guarantees for other sources;
  documented limitation rather than pretending.
- *Full `Decimal` engine.* Rejected: perturbs byte-identical retail results; large
  change. Decimal is used at the canonical boundary only.
- *Assign UTC to every source.* Rejected: would invent a timezone the source did not
  declare and change day boundaries/results.

**Consequences.** ✅ Decimal safety for future sources; explicit, non-invented
timezones. ✅ Retail preserved. ⚠ The decimal↔float boundary must be documented and
tested for serialisation identity where it applies beyond retail.

**Compatibility implications.** Retail money is float-identical (engine computes
its own float from numeric inputs) and retail timestamps stay naive; both required
by ADR-008.

**Unresolved.** Whether the retail adapter stores money as float (status quo) or a
decimal representation that serialises identically when handed to the engine —
decide with an equivalence test in 12.1+.

---

## ADR-008 — Online Retail II adapter reproduces byte-identical outputs (hash-gated)

**Status:** Proposed.

**Context.** The single hardest constraint is that generalising ingestion must not
change the current results.

**Decision.** The Online Retail II adapter must produce, for the engine, the exact
canonical frame `load_transactions` produces today, and the resulting
`AnalysisBundle` must be byte-identical to the pre-Stage-12 baseline. The gate is:
workbook SHA-256 `bcbe73b3…2f2e980`; row-count invariants raw 1,067,371 → eligible
779,425 → 5,878 customers; and frozen bundle hashes compared before/after (the same
discipline the UX spec §16.2.4 requires for presentation work).

**Alternatives considered.**
- *"Close enough" equivalence.* Rejected: the project treats exact equality as the
  bar; frozen gold hashes make regressions impossible to wave through.

**Consequences.** ✅ Any ingestion work that perturbs retail results fails fast.
✅ Reproducibility is machine-checkable.

**Compatibility implications.** This ADR *is* the retail compatibility guarantee;
the adapter must transcribe the current loader precisely (including
`errors="coerce"` date handling, two-sheet concat, return detection and magnitude
storage, and float money).

**Unresolved.** Where the frozen baseline bundle hashes are stored as fixtures
(likely a small hash file committed with the implementation, not in Stage 12.0).

---

## ADR-009 — No new dependencies in Stage 12.0

**Status:** Accepted (binding for this stage).

**Context.** The brief forbids dependency changes; `pyproject.toml` and `uv.lock`
are protected files with recorded hashes.

**Decision.** Stage 12.0 adds no dependency; the design uses only the existing
stack. Any future dependency (DB driver, Parquet, scheduling, auth) is a separate,
justified decision in a later stage with its own ADR.

**Alternatives considered.** *Add a convenience dependency now.* Rejected: violates
the brief and the protected-hash contract.

**Consequences.** ✅ Zero dependency risk in the design stage. ✅ `uv lock --check`
stays green. ⚠ Some production concerns are deferred (ADR-010).

**Compatibility implications.** None; `pyproject.toml`/`uv.lock` hashes are
protected and must remain unchanged.

**Unresolved.** None for this stage; each future dependency needs its own ADR.

---

## ADR-010 — Multi-tenancy, auth, RBAC, secure storage, audit, API, scheduling, model versioning and cloud are deferred

**Status:** Proposed (assessed, not implemented).

**Context.** A production product servicing multiple businesses needs workspaces,
tenant isolation, authentication, role-based access control, secure
credential/data-at-rest storage, deletion/retention policy, a tamper-evident audit
log, a service API, scheduled and incremental imports, model versioning/registry,
and cloud deployment. The current application is explicitly single-user, in-memory,
no-persistence, no-auth (UX spec §18 non-goals).

**Decision.** Design the seams so these can be added later, but implement none of
them in Stage 12.0. Specifically: the `ImportManifest`, `AnalysisRun` and
`IndustryProfile`/`TargetDefinition` versioning already carry the identifiers a
future audit/RBAC/model-registry layer would key on; tenant scoping would wrap the
ingestion + persistence layer and not touch the engine; do **not** add auth, a
database, secrets handling, an API server, a scheduler, or cloud infra now.

**Alternatives considered.**
- *Build a minimal backend now.* Rejected: out of scope, adds dependencies, risks
  destabilising the protected app.
- *Ignore these concerns.* Rejected: a design that cannot host them would need
  re-architecture; recording the seams now is cheap.

**Consequences.** ✅ Honest scope; no pretence of production readiness. ⚠ The product
is not multi-tenant yet; stated wherever relevant.

**Compatibility implications.** None for the current app (these are non-goals today).

**Unresolved.** Sequencing/precedence for 12.1+; whether any becomes a dependency
decision (ADR-009).

---

## ADR-011 — Transaction-line identity: a globally unique canonical id built from a transaction namespace (source id namespaced) or a deterministic surrogate

**Status:** Proposed.

**Context.** `line_id` is a primary key but its generation was underspecified, and an
earlier draft risked using a source line id — which may be unique only *within its
transaction* — as the canonical key, which is not globally unique.
`(invoice_no, stock_code)` is **not** unique either: invoices routinely repeat a
product on multiple lines, and identical repeated lines can occur.

**Decision.** Two identities are kept distinct (`canonical_data_model.md` §4.3):

- **Source identity** = `external_line_id`, the genuine source line id retained
  verbatim. It is **not** assumed globally unique and is **not** the canonical key.
- **Canonical identity** = `line_id`, always a deterministic construct scoped by the
  **complete logical import identity** (`import_scope` = `ImportManifest.identity_key`,
  ADR-012) **and** the transaction, generated in priority order:
  1. **Source id, namespaced** when the source provides a per-transaction line id:
     `line_id = hash(import_scope + transaction_key + source_line_id)`,
     `line_id_source = source_namespaced`. The same source id in a different
     transaction yields a **different** canonical id.
  2. **Generated surrogate** otherwise: `hash(import_scope + business_key +
     occurrence_index)`, where `import_scope` = `ImportManifest.identity_key` (the
     **complete logical import identity**, *not* the bare source content hash), the
     **business key** is (transaction external id, product external id, exact decimal
     unit price, quantity magnitude, discount, optional description hash), and the
     **occurrence index** is the 0-based rank among identical business keys within the
     transaction; `line_id_source = generated_business_key`.

`import_scope` is the complete logical import identity, so two logical imports that
share a content hash — e.g. two different worksheets of one Excel workbook — still
produce **different** canonical ids for otherwise-identical source or business keys.
The occurrence index and the transaction namespace disambiguate repeated products,
split lines, identical line values and duplicate-looking rows without assuming any
natural key is unique. A duplicate **source** line id **within one transaction** is a
**blocking** error (no silent overwrite); the same source line id across *different*
transactions is legitimate and produces distinct canonical ids.

Whether identical rows are collapsed is a separate, explicit, versioned **duplicate
policy** (ADR-013) — value equality alone never proves duplication.

**Alternatives considered.**
- *Use the source line id directly as the canonical key.* Rejected: it may be unique
  only within its transaction, so it is not globally unique.
- *Assume `(invoice_no, stock_code)` is unique.* Rejected: false in the data.
- *Use raw row position.* Rejected: changes when rows reorder; the namespaced /
  business-key + occurrence scheme is order-independent.
- *Scope by the bare source content hash.* Rejected: two distinct logical imports can
  share a content hash — e.g. two worksheets of one workbook — and would collide; the
  scope must be the complete logical import identity (`identity_key`).
- *Use size/mtime as scope.* Rejected: not tamper-evident; use the content hash inside
  the identity key.

**Consequences.** ✅ Globally unique canonical ids across transactions, worksheets and
imports; stable for an identical logical import identity; robust to repeats and
reordering. The scope yields these guarantees:
- *Identical logical import identity* (`identity_key` unchanged) → **stable** canonical
  line ids across re-imports and row reorderings.
- *Different selected dataset/sheet* → **different** canonical line ids, even when the
  content hash is shared.
- *Different mapping digest, parsing digest, canonical schema version or relevant
  industry-config version* → **different** `identity_key` and therefore **different**
  canonical line ids.
- *Changed source content* (different content hash) → a different logical import and
  **different** canonical line ids.
- *Cross-import continuity* is represented through source identifiers
  (`external_line_id`) and business relationships, **not** by assuming canonical line
  ids stay equal across imports.
⚠ Stable canonical ids are promised only for an identical `identity_key`; they are not
a cross-import linkage mechanism.

**Compatibility implications.** None for retail: the engine does not consume
`line_id`; it groups the flat frame by invoice. Line identity is internal to the
canonical layer.

**Unresolved.** None blocking; the hash algorithm (e.g. SHA-256), the
`transaction_key` choice, and the business-key field set are implementation details
for 12.1+.

---

## ADR-012 — Import provenance and analysis runs have separate lifecycles

**Status:** Proposed.

**Context.** An earlier draft had the "immutable" `ImportManifest` also record
analysis-run ids, which would force mutation of an immutable record every time a new
analysis ran — a lifecycle conflict.

**Decision.** Two distinct records (`ingestion_architecture.md` §7):

- **`ImportManifest`** — **immutable after a confirmed import**; describes *what was
  imported and how* (source identity + SHA-256, source metadata, mappings + origins,
  schema/profile versions, validation findings + acknowledged warnings, import-time
  transformations, row accounting, import identity and timestamps).
- **`AnalysisRun`** — a **separate** record that *references* the manifest;
  describes *one analysis* (analysis config + version, `TargetDefinition` + params,
  `industry_config_version`, schema version, execution timestamp/status, output
  references, model/software versions).

**Import identity & re-import semantics.** An import's `identity_key` is the SHA-256
of a **deterministically serialised** identity document covering every input that
materially determines the canonical import (`ingestion_architecture.md` §7.3):
`source.content_hash`; `source.kind` + `source.adapter` (id + version);
`dataset_selection` (ordered worksheet/table/dataset ids); `canonical_schema_version`;
`industry_config_version` (profile id + version used for normalization);
`mapping_digest` (confirmed `ColumnMapping`); and `parsing_digest`
(`parsing_config` + version: encoding, delimiter, header handling, date-parse
policy, duplicate policy). Deterministic serialisation = UTF-8, sorted keys,
order-significant arrays, explicit nulls, no insignificant whitespace — so equal
inputs → equal key and any changed input → different key.

Because `dataset_selection` is included, the **same workbook bytes with a different
selected sheet are distinct logical imports**. Analysis-only configuration (target/
`TargetDefinition`, clustering/feature config, thresholds, model choice) is
**excluded** from `identity_key` and lives in `AnalysisRun`: same import + different
target → same manifest, new run; selected sheet/mapping/parsing/adapter/profile/schema
changed → new import (new manifest), old one untouched; source file changed
(different content_hash) → new import; new analysis on an existing import → new
`AnalysisRun`, manifest untouched.

**Alternatives considered.**
- *One mutable record carrying both import and run data.* Rejected: violates
  immutability and conflates provenance with results.
- *Make the manifest mutable.* Rejected: undermines the tamper-evidence the content
  hash is meant to provide.

**Consequences.** ✅ Clean lifecycle; many runs per import; auditable re-mapping.
⚠ Requires two record stores (both persistence-deferred in 12.0).

**Compatibility implications.** None for retail; additive provenance only.

**Unresolved.** Persistence home and JSON schema for both records (deferred).

---

## ADR-013 — Duplicate handling is an explicit, versioned source/profile policy, not inferred from value equality

**Status:** Proposed.

**Context.** The canonical model recognises that identical repeated transaction lines
can be *legitimate* separate source records (repeated products, split lines), while an
earlier ingestion draft automatically collapsed exact duplicate rows. Collapsing on
value equality alone contradicts the canonical model and can destroy genuine data.

**Decision.** Row equality is **not**, by itself, proof of accidental duplication.
Whether repeated rows are collapsed is an explicit, versioned policy carried by the
source adapter / industry profile (`canonical_data_model.md` §4.3.1):

- **Default for a new source: preserve rows** unless a reliable duplicate identity or
  an explicit policy establishes duplication. Identical transaction lines stay
  distinguishable.
- **Deduplication is visible, deterministic, counted and recorded** — the rule it
  keys on, the rows removed, and the resulting accounting live in the manifest
  (`ingestion_architecture.md` §6.3, §7.1).
- **Online Retail II compatibility:** the retail path preserves the existing pipeline's
  exact duplicate collapse (`drop_duplicates`) **exactly** — neither moved, added nor
  altered — as a dataset-specific compatibility rule, keeping current cleaning
  precedence, the `duplicate_rows` count, and outputs byte-identical (ADR-008). This is
  a compatibility statement, not a general default.

**Alternatives considered.**
- *Always collapse exact duplicates (earlier draft).* Rejected: deletes legitimate
  repeat lines; conflicts with the canonical model's line identity.
- *Never collapse.* Rejected: some sources do emit accidental duplicates; a policy is
  the honest way to handle them without guessing.

**Consequences.** ✅ No silent data loss; deduplication is auditable and reversible in
principle; retail behaviour preserved. ⚠ A per-source policy must be authored and
versioned before a non-retail dedup can occur.

**Compatibility implications.** None for retail beyond pinning the existing collapse
behaviour; the engine is unaffected (it works on the flat frame produced by the
adapter).

**Unresolved.** The exact policy object shape (key selection, tie-breaks) for future
sources — implementation detail for 12.1+.

---

## 13. Recommended owner decisions (for review, not implemented)

These are **recommendations for owner approval**, not implemented functionality.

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

(These resolve the corresponding items previously listed as open in
`stage_12_0_execution_report.md` §8.)

---

## 14. Decision summary

| ADR | Decision | Status | Retail impact |
|---|---|---|---|
| 001 | Adapter seam, not engine rewrite | Proposed | None (engine untouched) |
| 002 | Foundation + optional modules (no universal transaction core) | Proposed | Maps via Commerce; lossless |
| 003 | Externalise defs; per-profile `TargetDefinition` | Proposed | Default profile = today |
| 004 | 14-step, gated, confirm-before-commit ingestion | Proposed | Online Retail path unchanged |
| 005 | Immutable manifest anchored by content hash | Proposed | Additive |
| 006 | Existing stack; dataclass profiles; central KPI registry; defer DB/columnar | Proposed | None |
| 007 | Decimal-safe money + retail float conversion; naive timestamps + declared/unknown tz | Proposed | Float/naive preserved |
| 008 | Online Retail II adapter byte-identical (hash-gated) | Proposed | **Enforced** |
| 009 | No new dependency in 12.0 | Accepted | None |
| 010 | Multi-tenancy/auth/RBAC/audit/API/etc. deferred | Proposed | None (out of scope) |
| 011 | Line identity: globally unique canonical id scoped by the complete import identity (`identity_key`) + transaction — namespaced source id, else deterministic surrogate | Proposed | None (engine ignores `line_id`) |
| 012 | ImportManifest (immutable) and AnalysisRun (separate) lifecycles; complete import-identity digest | Proposed | Additive |
| 013 | Duplicate handling is an explicit, versioned policy; default preserve; retail pins `drop_duplicates` | Proposed | Retail collapse preserved |

No ADR changes the protected methodology, the workbook, or any protected file.
