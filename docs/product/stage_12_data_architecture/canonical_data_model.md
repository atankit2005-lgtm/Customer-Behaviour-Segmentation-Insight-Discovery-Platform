# Canonical Data Model — CustomerLens

Status: **proposed design** (Stage 12.0, revised). Not implemented. Schema identifier:
`cbsi-canonical/1.0.0`. This document defines a reusable, industry-neutral model that the current
Online Retail II pipeline and future CSV/Excel sources normalise into.

> **Revision note (Stage 12.0 corrections).** This version removes the earlier assumption that
> commerce transactions are universal, defines **globally unique** transaction-line identity
> (source id namespaced by transaction, else a deterministic surrogate) with an explicit
> **duplicate-row policy**, specifies return/refund/monetary semantics, records the decimal-safe
> money decision (with the corrected `decimal(18,4)` range), and makes the timestamp/timezone
> contract explicit (source-local vs. UTC-normalised modes). Nothing in the application was
> changed.

---

## 1. Design principles

1. **A shared foundation, plus optional business-domain modules.** Every business shares a
   customer-intelligence *foundation* (customer identity, provenance, validation, industry
   configuration, analytical orchestration, feature/target definitions, explainability). The
   *concrete analytical inputs* differ by business and live in **optional modules**: commerce
   transactions/lines/products, subscriptions/billing, customer events/sessions, and future
   industry entities. A business that has no purchases, invoices or products does **not** have to
   fabricate them to use the foundation; it populates the module that matches how it actually
   earns or loses customers. (See §2.1.)
2. **Line-level truth where commerce exists.** When a business has commerce transactions,
   monetary value must be reconstructable from durable line records, not only pre-aggregated
   headers. Where a business has no commerce, there are no commerce lines — and none are invented.
3. **Money is decimal + currency.** Canonical amounts are decimal-safe (`decimal(18,4)`); currency
   is explicit when known and explicitly *unknown* otherwise (never an invented ISO code). See §5.
4. **Timestamps are timezone-naive wall-clock, with the source timezone declared or explicitly
   unknown.** The existing engine rejects tz-aware input and uses naive cutoffs; canonical
   timestamps keep that behaviour and carry provenance saying whether a source timezone is known.
   No timezone is ever assigned silently. See §6.
5. **Identifiers are explicit.** Source ids are typed as strings (they may mix integers and
   text). Generated identities are distinguished from genuine source identifiers (see §4).
6. **Nullability is declared, not incidental.** A structurally required field that is missing is
   a blocking validation error (§7); a per-row invalid *value* is a counted, disclosed warning
   (matching the current engine, which excludes and reports rather than aborting).

### 1.1 Capability-status vocabulary used throughout

- **Implemented** — present in the current codebase today.
- **Designed** — specified in the Stage 12.0 documents; not built.
- **Planned** — designed but deferred; contract sketched, not built.
- **Reserved** — named as a future placeholder only; no design beyond the namespace.

None of the canonical entities below is "Implemented" as a canonical object; the current engine
implements a *flat transaction frame* and derived features (see the assessment). Every entity in
this document is at most **Designed**; modules marked Planned/Reserved are not built.

## 2. Foundation vs. business-domain modules

### 2.1 The split

**Shared customer-intelligence foundation** (prerequisite for *any* analytics):

- Customer identity and identity-resolution boundaries (how source customers become canonical
  customers, and how unresolved/anonymous identities are represented).
- Dataset and source provenance (import manifest; see `ingestion_architecture.md`).
- Validation and data-quality reporting.
- Industry configuration (see `industry_configuration_design.md`).
- Analytical orchestration (the shared engine mechanics).
- Feature and target definitions (parameters come from the profile; mechanics are shared).
- Explainability and reporting contracts (the `AnalysisBundle`/view boundary that already exists).

**Optional business-domain modules** (a business populates only the ones that match its structure):

| Module | Entities | A business uses it when it has… | Status |
|---|---|---|---|
| Commerce | Transaction, TransactionLine, Product | purchases, orders, invoices, itemised sales | Designed (the **flat projection** is Implemented for retail) |
| Subscriptions | Subscription | recurring plans, renewals, cancellations | Planned |
| Behaviour | CustomerEvent | app/web/support/campaign events or sessions | Planned |
| Contracts & accounts | Contract, Account | B2B contracts / account hierarchies | Reserved |
| Other (future) | Campaign, SupportTicket, Interaction, Session | marketing, support, telemetry | Reserved |

**Important honesty constraint.** The *currently implemented* analytics engine only has a
commerce/retail path; it consumes commerce transactions. So *today*, using CustomerLens requires
the commerce module because that is the only analytical path built. The design goal of the split
is that a **future** subscription-only or event-only business would use *its* module's analytics
path (not built) rather than synthesise transactions. This document does not claim that such a
path exists.

### 2.2 Entity overview

```mermaid
erDiagram
  CUSTOMER ||--o{ TRANSACTION : "places (commerce)"
  CUSTOMER ||--o{ SUBSCRIPTION : "holds (subscription)"
  CUSTOMER ||--o{ CUSTOMER_EVENT : "emits (behaviour)"
  TRANSACTION ||--o{ TRANSACTION_LINE : "contains (commerce)"
  PRODUCT ||--o{ TRANSACTION_LINE : "referenced by (commerce)"
  PRODUCT ||--o{ SUBSCRIPTION : "plan of (subscription)"

  CUSTOMER {
    string customer_id PK
    string external_customer_id
    timestamp created_at
    enum status
    json attributes
    string import_id FK
  }
  TRANSACTION {
    string transaction_id PK
    string external_transaction_id
    string customer_id FK
    timestamp transaction_timestamp
    enum transaction_type
    string currency
    decimal net_amount
    string import_id FK
  }
  TRANSACTION_LINE {
    string line_id PK
    string external_line_id
    string line_id_source
    string transaction_id FK
    string product_id FK
    decimal quantity
    decimal unit_price
    decimal discount_amount
    decimal line_revenue
  }
  PRODUCT {
    string product_id PK
    string external_product_id
    string name
    enum type
    string import_id FK
  }
  SUBSCRIPTION {
    string subscription_id PK
    string customer_id FK
    string product_id FK
    date start_date
    date cancellation_date
    enum status
    decimal recurring_amount
    string currency
    string import_id FK
  }
  CUSTOMER_EVENT {
    string event_id PK
    string customer_id FK
    enum event_type
    timestamp event_timestamp
    string import_id FK
  }
```

Legend: `CUSTOMER` is the **shared foundation** entity (required by every dataset). `TRANSACTION`,
`TRANSACTION_LINE`, `PRODUCT` form the **optional commerce module**; `SUBSCRIPTION` and
`CUSTOMER_EVENT` are optional modules. `ACCOUNT`, `CONTRACT`, `SESSION`, `INTERACTION`,
`CAMPAIGN`, `SUPPORT_TICKET` are **reserved** (not drawn). The ER edges from `CUSTOMER` exist only
when the corresponding optional module is populated.

## 3. Foundation entity and provenance

Logical types: `string`, `id` (opaque string), `timestamp` (naive wall-clock; §6), `date`,
`decimal(18,4)` (§5), `integer`, `enum(...)`, `json` (typed attribute map), `bool`. Every row
carries `import_id`, which references the immutable import manifest; analysis runs reference the
manifest separately (`ingestion_architecture.md` §7).

### 3.1 Customer — **shared foundation** (Designed)

Purpose: the unit of analysis (segmentation, churn, profiles are per customer).

| Field | Type | Req. | Null | Uniqueness | Notes |
|---|---|---|---|---|---|
| `customer_id` | id | ✅ | no | PK | Canonical surrogate; stable within an import scope keyed by `(import scope, external_customer_id)` |
| `external_customer_id` | string | ✅ | no | unique per source | Source id (`Customer ID` for Online Retail II) |
| `created_at` | timestamp | ➖ | yes | — | Registration/creation date if available |
| `status` | enum(`active`,`inactive`,`anonymous`,`unknown`) | ➖ | yes | — | Source-reported status; `anonymous` for unidentified buyers |
| `attributes` | json | ➖ | yes | — | Industry-specific attributes kept for future features |
| `import_id` | string | ✅ | no | — | Provenance |

Industry applicability: universal (the foundation). Validation: `customer_id` non-null and
unique within its import; `external_customer_id` unique within a source; `created_at` ≤ first
transaction/event if both present.

### 3.2 Identity-resolution boundary (foundation concept)

Canonical customer identity is the boundary between "the source's notion of a customer" and
"CustomerLens's unit of analysis". The rule:

- If the source provides a stable customer identifier, use it as `external_customer_id`.
- If a row has **no** customer identifier, it is *not* silently attached to a fabricated customer;
  it remains anonymous and is handled per the profile (for retail, such rows are excluded from
  customer-level features and counted — matching the current `missing_customer_rows`).
- Cross-source identity merging (email→account→device) is **not** implemented; the canonical
  model records the source identity and leaves resolution to a future capability. No merge is
  guessed.

## 4. Commerce module (optional) — Transaction, TransactionLine, Product

> The commerce module is **optional** for a business in general but is the module the **current
> implemented engine** consumes. It is *Designed* as canonical entities; the *flat projection* of
> these entities (one row per line) is what the engine is Implemented to consume today.

### 4.1 Transaction

Purpose: the grouping unit whose **count** drives frequency-style features and whose **date**
drives recency, tenure, active-days and the churn window (for commerce-based analytics).

| Field | Type | Req. | Null | Notes |
|---|---|---|---|---|
| `transaction_id` | id | ✅ | no | PK |
| `external_transaction_id` | string | ✅ | no | `Invoice` for Online Retail II; unique per source |
| `customer_id` | id | ✅* | yes | FK Customer; `*required` unless the source flags an anonymous transaction |
| `transaction_timestamp` | timestamp | ✅ | no | `InvoiceDate`; the canonical analysis clock |
| `transaction_type` | enum(`purchase`,`return`,`refund`,`cancellation`,`adjustment`,`unknown`) | ✅ | no | Default `purchase`; drives monetary direction (§4.4) |
| `currency` | string (ISO-4217, `unspecified`, or `unknown`) | ✅ if amounts | yes | Online Retail II → `unspecified` (§5) |
| `gross_amount` | decimal(18,4) | ➖ | yes | Σ line gross magnitudes; derived when absent (§4.4) |
| `discount_amount` | decimal(18,4) | ➖ | yes | Σ explicit line discounts |
| `tax_amount` | decimal(18,4) | ➖ | yes | If the source provides it; never inferred |
| `net_amount` | decimal(18,4) | ➖ | yes | Σ signed `line_revenue`; derived when absent |
| `status` | enum(`completed`,`cancelled`,`returned`,`pending`,`unknown`) | ➖ | yes | |
| `import_id` | string | ✅ | no | Provenance |

Industry applicability (commerce module): businesses with purchases/orders/invoices. An
event-only business uses the Behaviour module and does **not** synthesise transactions. Validation:
`transaction_timestamp` non-null; if `customer_id` null then `status`/`type` must justify it;
`(import scope, external_transaction_id)` unique.

### 4.2 TransactionLine — line identity

Purpose: durable line-level detail; source of monetary, quantity and product-breadth features
for commerce.

| Field | Type | Req. | Null | Notes |
|---|---|---|---|---|
| `line_id` | id | ✅ | no | **Canonical** global key, always deterministically constructed (§4.3); never the bare source value |
| `external_line_id` | string | ➖ | yes | **Source** identity: the genuine source-provided line id, retained verbatim when one exists |
| `line_id_source` | enum(`source_namespaced`,`generated_business_key`) | ✅ | no | How the canonical `line_id` was derived: a source id wrapped in a transaction namespace, or a generated surrogate (§4.3) |
| `transaction_id` | id | ✅ | no | FK Transaction |
| `product_id` | id | ➖ | yes | FK Product; null for un-itemised services |
| `quantity` | decimal(18,4) | ✅ | no | **Non-negative magnitude**; monetary direction comes from `transaction_type` (§4.4) |
| `unit_price` | decimal(18,4) | ✅ | no | `Price` |
| `discount_amount` | decimal(18,4) | ➖ | yes | Explicit discount magnitude on the line (0 if none) |
| `line_revenue` | decimal(18,4) | ✅ | no | **Signed** net; formula and direction in §4.4 |

#### 4.3 Transaction-line identity (defined)

`line_id` is the **canonical, globally unique** primary key and must be **deterministic and
documented**, not assumed. Two distinct notions are kept apart:

- **Source identity** — `external_line_id`: the genuine line id the source provides, retained
  verbatim. A source line id may be unique only *within its transaction*; it is **not** assumed to
  be globally unique, and it is **not** used as the canonical key on its own.
- **Canonical identity** — `line_id`: always a deterministic construct scoped by the **complete
  logical import identity** (`ImportManifest.identity_key`) **and** the transaction, so it is
  globally unique across every logical import *and* across transactions — even when the source id
  repeats.

The strategy, in priority order:

1. **Source line id, namespaced.** If the source provides a line identifier that is unique within
   its transaction (merely having *some* per-row value is not enough — it must be a line identity,
   not a product or invoice id), retain it in `external_line_id` and build the canonical key as
   `line_id = hash(import_scope + transaction_key + source_line_id)`, with
   `line_id_source = source_namespaced`. The `transaction_key` component is the transaction's
   canonical/external id, so the same source line id reused in a different transaction yields a
   **different** canonical `line_id`.
2. **Deterministic, import-identity-scoped generated surrogate** when no reliable source line id
   exists.
   Build a **business key** from stable line attributes — the transaction's external id, the
   product's external id (or null), the exact decimal `unit_price`, the `quantity` magnitude, the
   `discount_amount`, and an optional normalised description hash — then add an **occurrence
   index** (the 0-based rank among source rows sharing an identical business key *within the same
   transaction*), and hash:
   `line_id = hash(import_scope + business_key + occurrence_index)`, with
   `line_id_source = generated_business_key`.
   - **Occurrence index handles repeats.** Repeated products, split lines, identical line values,
     and duplicate-looking rows are disambiguated by their occurrence rank, so two identical lines
     in one invoice receive distinct, deterministic ids.
   - **`import_scope` = `ImportManifest.identity_key`** — the **complete logical import identity**,
     *not* the bare source content hash. `identity_key` is itself a deterministic digest over the
     content hash **plus** the adapter/kind, the selected `dataset_selection` (worksheet/table),
     the canonical schema version, the industry profile version used for normalization, the
     mapping digest, and the parsing digest (`ingestion_architecture.md` §7.3). The identity is
     therefore scoped to the exact *logical import*: two imports of the same bytes are still
     distinct scopes if any of those inputs differ (e.g. **two different worksheets** of one
     workbook, or two different mappings), so their canonical `line_id`s cannot collide.

**Duplicates — within vs across transactions:**
- *Within one transaction:* a duplicate **source** line id (the same `source_line_id` appearing
  twice in the same transaction) is a **blocking** validation error — it is a genuine identity
  collision with no silent overwrite. The occurrence index already separates identical
  *business-key* rows that are legitimately distinct source records.
- *Across transactions:* the same source line id may legitimately recur (e.g. per-invoice sequence
  numbers). The transaction namespace makes each occurrence a distinct canonical `line_id`; this is
  **not** an error.

**Exact-equality is not proof of duplication.** Two rows with identical values are not thereby
known to be accidental duplicates — they may be legitimate separate source records (repeated
products, split lines). Collapsing them requires an **explicit, versioned duplicate policy**
(§4.3.1), not the mere fact that the values match. This is the canonical-model counterpart of the
ingestion severity rule for duplicates (`ingestion_architecture.md` §6.2).

**Stability guarantees (defined in terms of `ImportManifest.identity_key`):**
- *Identical logical import identity → stable ids.* Two imports with the **same `identity_key`**
  (same bytes, adapter, selected dataset, schema/profile version, mapping, parsing) produce the
  **same** canonical `line_id`s. Because ids derive from the business key + occurrence rank (not raw
  row position), reordering source rows does **not** change the multiset of generated ids.
- *Different selected worksheet → different ids.* Importing a different worksheet/table of the same
  workbook changes `dataset_selection`, hence `identity_key`, hence every canonical `line_id` —
  even when transaction/source-line values overlap. Distinct logical imports cannot collide.
- *Different mapping, parsing, schema or relevant profile version → different ids.* Any change to
  the mapping digest, parsing digest, canonical schema version, or the industry profile version
  used for normalization changes `identity_key`, hence the canonical ids.
- *Changed source content → different ids.* A different `content_hash` changes `identity_key`, so a
  changed file is a distinct logical import with different canonical ids.
- *Cross-import continuity is by source keys, not canonical ids.* Canonical `line_id`s are **not**
  promised to be equal across different logical imports. Continuity of the same real-world line
  across imports is represented through the **source identifiers** (`external_line_id` /
  `external_transaction_id`) and **business relationships** (the transaction/product keys), never by
  assuming the canonical `line_id` remains equal.
- *Collision handling:* SHA-256 collisions are treated as negligible; the occurrence index and the
  transaction namespace already separate identical keys. If a genuine (source) duplicate line id is
  detected **within a transaction**, it is a **blocking** error rather than a silent overwrite.

#### 4.3.1 Duplicate-row policy (explicit, versioned)

Whether repeated rows are collapsed is **never inferred from value equality alone**. It is an
explicit, versioned policy carried by the industry profile / source adapter:

- **Default for a new source: preserve rows.** Unless a reliable duplicate identity or an explicit
  policy establishes that rows are accidental duplicates, identical transaction lines are kept as
  separate, distinguishable records (they may be genuine repeats).
- **Deduplication must be visible, deterministic, counted and recorded** — never silent. When a
  policy does collapse rows, the rule (which equality/identity it keys on), the number of rows
  removed, and the resulting row accounting are recorded in the import manifest
  (`ingestion_architecture.md` §6.3, §7.1).
- **Online Retail II compatibility:** the retail path preserves the **existing pipeline's
  exact-duplicate collapse (`drop_duplicates`) behaviour** exactly — it is neither moved, added,
  nor altered — as a dataset-specific compatibility rule, to keep current outputs (and the
  engine's `duplicate_rows` count) byte-identical (ADR-008). This is a compatibility statement
  about the existing pipeline, not a general default.

**Retail impact:** none. The current engine does not consume `line_id`; it receives the flat
`TRANSACTION_COLUMNS` frame and groups by invoice. Line identity and the duplicate policy are
additive and internal to the canonical layer, which is why the retail adapter can pin the legacy
duplicate behaviour without changing the engine.

### 4.4 Return, refund, cancellation, adjustment and monetary semantics (defined)

Distinct transaction types are **not** conflated, but a source that cannot distinguish them must
not be given an invented distinction (§4.5 covers the Online Retail II limitation).

**Quantity representation.** `quantity` is stored as a **non-negative magnitude** for all types.
Direction is carried by `transaction_type`, not by the sign of `quantity`. This deliberately
matches the current engine, which stores return quantities as absolute units.

**Direction** `δ(transaction_type)`:

| `transaction_type` | Direction | Meaning |
|---|---|---|
| `purchase` | `+1` | Customer pays for goods/services (inflow) |
| `return` | `−1` | Goods returned; the corresponding charge is reversed |
| `refund` | `−1` | Money returned (may or may not involve goods); a monetary reversal |
| `cancellation` | reversal | A prior sale is voided; represented as its own reversing record |
| `adjustment` | signed, explicit | A declared price/quantity correction; never inferred |
| `unknown` | — | Direction unresolved; must not be netted into monetary aggregates |

**Line revenue formula.**

- When the line is itemised:
  `line_revenue = δ × (quantity × unit_price − discount_amount)`.
  So a purchase contributes `+(q·p − d)` and a return/refund/cancellation contributes
  `−(q·p − d)` (the discount is reversed with the same sign).
- When a refund or adjustment is **not itemised** (a monetary amount only), the source supplies
  an explicit signed `line_revenue` (with `quantity` possibly 0); if an itemised derivation is
  also present, the two must reconcile (§7). The record states which derivation applied
  (`line_revenue_mode ∈ {derived, provided}`).
- `adjustment` amounts are always explicit and signed; they are never inferred from other lines.

**Transaction totals.**
- `gross_amount` = Σ |quantity × unit_price| over lines (magnitudes).
- `discount_amount` = Σ `discount_amount` over lines.
- `net_amount` = Σ signed `line_revenue` over lines.
- When the source provides totals, they are reconciled against the line sums; a mismatch is a
  validation finding (Warning by default; Blocking if the profile declares exact reconciliation).

**Discount treatment.** A discount is a non-negative magnitude attached to a line; it reduces a
purchase's contribution and is reversed on a return. The current Online Retail II data has **no
separate discount column** — any discount is already embedded in `Price` — so the retail adapter
sets `discount_amount = 0` and does **not** invent one.

**Customer monetary aggregates** are **profile-defined**, not universal:
- Retail (current behaviour): `monetary` = Σ `line_revenue` over **eligible purchase** lines only;
  returns/cancellations are excluded from `monetary` and instead tracked by `return_rate`
  (returned units ÷ purchased units, capped at 1.0). This reproduces today's
  `Σ quantity × unit_price` over eligible purchases exactly.
- Other profiles define their own aggregation (e.g. net-of-refunds revenue) and must say so in
  their KPI metadata. A profile may not reuse the retail `monetary` name for a differently
  computed figure without a distinct definition.

**Do not conflate.** A `return` (goods returned), a `refund` (monetary reversal, possibly without
goods), a `cancellation` (a voided order) and an `adjustment` (a declared correction) are distinct
types. A source that only exposes one of these signals must map to that one type and must not
have the others invented.

### 4.5 Online Retail II return/refund/cancellation limitation

Online Retail II provides only two signals: an invoice id beginning with `"C"` (the dataset's
cancellation convention) and negative quantities. It does **not** reliably distinguish a goods
return from a monetary refund from an order cancellation, nor does it match return rows to their
original purchase. Therefore:

- The retail adapter maps `"C"`-prefixed invoices to `cancellation` and negative-quantity rows
  (without `C`) to `return`, storing quantities as magnitudes — this reproduces the current
  `invoice.startswith("C") | quantity < 0` detection exactly.
- It does **not** assign `refund` (the source cannot identify one), and it does **not** infer
  adjustments or discounts the source does not provide.
- The concrete row-classification precedence (duplicate → missing customer → return → invalid
  date → invalid quantity → invalid price → eligible) is preserved unchanged (§8).

This is a documented limitation, not an invented classification.

### 4.6 Product

Purpose: the item/service/plan identity behind commerce lines and subscription plans.

| Field | Type | Req. | Null | Notes |
|---|---|---|---|---|
| `product_id` | id | ✅ | no | PK |
| `external_product_id` | string | ✅ | no | `StockCode`; string-typed even if numeric in source |
| `name` | string | ➖ | yes | `Description` |
| `category` | string | ➖ | yes | |
| `type` | enum(`physical_goods`,`service`,`plan`,`unknown`) | ➖ | yes | |
| `attributes` | json | ➖ | yes | |
| `import_id` | string | ✅ | no | Provenance |

Validation: `(import scope, external_product_id)` unique. Industry: commerce products/subscription
plans; telecom/financial products are reserved (not claimed).

## 5. Money and currency (recommended decision)

This records the recommended owner decision (see `architecture_decision_records.md`): **decimal-safe
canonical money with an explicit retail compatibility conversion.**

- **Representation.** Canonical monetary fields are decimal-safe: `decimal(18,4)` — precision 18
  **includes** the four fractional digits, leaving **fourteen integer digits**. The maximum
  representable positive value is therefore `99,999,999,999,999.9999` (fourteen `9`s before the
  point, four after), and the minimum is its negation. Floating point is never the canonical store
  of money.
- **Currency.** Currency is explicit when known (ISO-4217). When the source does not state a
  currency, it is recorded as `unspecified` (amounts exist but currency unknown) or `unknown`
  (no amounts) — **never an invented ISO code.** Online Retail II price units are `unspecified`.
- **Conversion.** No currency conversion is performed without a declared **exchange-rate source,
  timestamp and conversion policy**. Mixing currencies in one aggregate without such a declaration
  is a **blocking** error. No rate is guessed.
- **Rounding / precision.** Canonical money is stored at 4 dp. Computations are carried out at
  higher precision and rounded to 4 dp (round-half-to-even) at storage boundaries; the rounding
  mode is recorded in the manifest. Overflow beyond `decimal(18,4)` range is a blocking error.
- **The float-based engine boundary.** The current analytics engine is float-based. Canonical
  decimal money is converted to float for the engine by a **documented adapter**. For Online
  Retail II, that adapter passes the numeric `quantity` and `unit_price` so the **engine performs
  its own float arithmetic exactly as today**; the canonical `line_revenue` decimal is a derived,
  stored representation, not the engine's monetary source for retail. This preserves the
  byte-identical retail contract (ADR-008). The engine is **not** converted wholesale to Decimal.
- **Why not convert the engine to Decimal.** It would perturb byte-identical retail results and is
  a large change; decimal safety is achieved at the canonical boundary instead.

## 6. Timestamp and timezone semantics (defined)

This defines how source timestamps become canonical timestamps and how cutoffs are evaluated.

- **Two naive modes, explicitly distinguished.** Canonical timestamps are always stored **without a
  tzinfo** (a naive value), but *what that naive value means* depends on the mode:

  | Mode | Stored naive value represents | When used |
  |---|---|---|
  | **Default — source-local wall-clock** | The local wall-clock time the source recorded, in the source's own (declared or unknown) zone; **no offset applied** | Always, unless a profile opts in |
  | **Opt-in — UTC-normalized** | **UTC wall-clock time** — the source-local instant converted to UTC and then stored naive | Only when the profile explicitly opts in |

  The default preserves the current engine's naive-date behaviour and never reconstructs an offset
  the source did not provide. A UTC-normalized value is *also* naive, but it is a **declared**
  UTC representation, not source-local time — readers must not confuse the two, which is why the
  mode is recorded in provenance (§ below).
- **Source timezone is declared or explicitly unknown.** The manifest records
  `source_timezone = declared(<IANA zone or fixed offset>)` when the source states it, else
  `unknown`. For Online Retail II the timezone is **unknown** (the workbook's timestamps are naive
  with no stated zone) and is **not** assumed to be any particular zone.
- **Default policy: retain source-local wall-clock, do not normalise to UTC.** UTC normalisation is
  *not* performed by default because it would change date/day-boundary features and could change
  results. The mode is recorded in the manifest as `timestamp_mode = source_local` (default) or
  `utc_normalized` (opt-in). A profile may opt into UTC normalisation (`timestamp_mode =
  utc_normalized`), but then:
  - the source timezone **must be declared** (a known zone/offset); normalisation of an *unknown*
    source timezone is not permitted — a timezone is never invented to make it possible;
  - the source-local instant is converted to UTC and **stored as a naive UTC wall-clock value**
    (the stored value now represents UTC time, not local time); the declared source timezone and
    the conversion policy are recorded in the manifest;
  - **ambiguous local times** (the repeated hour at a daylight-saving fall-back) must be resolved
    by an explicit policy (e.g. require an offset or choose one and record it) — never silently;
  - **nonexistent local times** (the skipped hour at a spring-forward) must be flagged, not
    shifted silently.
  Under the default retain-local policy these DST hazards do not arise because no conversion is
  performed.
- **Unknown timezone.** When the source timezone is unknown and no conversion is performed, any
  date/day-boundary-derived feature (recency, active days, lifecycle, day-granularity cutoffs) is
  computed on **wall-clock dates** and the manifest carries a Warning that day boundaries are
  source-local and unverified. No timezone is guessed to remove the warning.
- **Date-only vs timestamp.** A date-only source value promoted to a `timestamp` field is
  interpreted at `00:00:00` wall-clock of that date. Fields declared as `date` (e.g. subscription
  dates) carry no time component.
- **Exclusive observation cutoffs.** A cutoff is evaluated as a strict comparison on the canonical
  (naive) timestamp (`t < cutoff`). Day-granularity features normalise timestamps to calendar
  dates and compare dates, exactly as the current engine does (`build_customer_features` uses an
  exclusive `as_of` and normalised dates). Reproducing this behaviour is required for retail.

## 7. Cross-cutting validation rules

- **Structural/required-field absence** (a required column unmapped or wholly null) is
  **blocking**. **Per-row invalid values** (e.g. an unparseable date in some rows) are **counted,
  disclosed warnings** that cause row exclusion — matching the current engine, which reports
  `invalid_date_rows` etc. rather than aborting. The single, authoritative severity matrix is in
  `ingestion_architecture.md` §6; this document defers to it.
- **Referential integrity:** every `Transaction.customer_id` → Customer (or explicit anonymous),
  every `TransactionLine.transaction_id` → Transaction, every `product_id` → Product. Broken
  references are **blocking**.
- **Recomputation invariants:** `line_revenue` reconciles with its derivation under §4.4;
  `Transaction.net_amount == Σ line_revenue` when both present; `gross_amount == Σ |quantity ×
  unit_price|` when both present.
- **Temporal invariants:** `created_at ≤ first transaction/event`; `start_date ≤ renewal_date`;
  `cancellation_date ⇒ status=cancelled`.
- **Identifier hygiene:** all external ids typed as strings; a duplicate genuine source line id is
  blocking (§4.3).
- **Currency:** a single canonical currency per import unless a multi-currency source declares
  per-row currency and a conversion policy; otherwise mixing is blocking (§5).

## 8. Mapping today's Online Retail II into the canonical model (compatibility)

This mapping is the contract that lets the current single-source pipeline adopt the canonical
model **without changing any analytical result** (ADR-008). It is *designed* here; the adapter is
built later.

| Canonical entity/field | Derived from Online Retail II | Notes |
|---|---|---|
| Customer.`external_customer_id` | `Customer ID` (string) | anonymous rows → no Customer row, `Transaction.customer_id` null |
| Customer.`created_at` | — | unknown; null |
| Transaction.`external_transaction_id` | `Invoice` (string) | |
| Transaction.`transaction_timestamp` | `InvoiceDate` | naive; source timezone unknown (§6) |
| Transaction.`transaction_type` | `"C"`-prefix → `cancellation`; negative qty (no `C`) → `return`; else `purchase` | reproduces current detection; `refund` not assigned (§4.5) |
| Transaction.`currency` | `unspecified` | price units (§5) |
| Transaction.`net_amount` | Σ signed `line_revenue` | derived |
| TransactionLine.`quantity` | `abs(Quantity)`; magnitude | matches current abs-return storage |
| TransactionLine.`unit_price` | `Price` | |
| TransactionLine.`discount_amount` | `0` | no discount column; not invented |
| TransactionLine.`line_revenue` | `δ × Quantity × Price` | signed; purchase `+`, return/cancellation `−` |
| TransactionLine.`line_id` | generated (business key + occurrence) | engine does not consume it (§4.3) |
| Product.`external_product_id` | `StockCode` (string) | mixed int/str → string |
| Product.`name` | `Description` | |
| Subscription / Event | not populated | retail has commerce only |

The current cleaning precedence (duplicate → missing customer → return → invalid date → invalid
quantity → invalid price → eligible) becomes canonical validation plus a documented default
cleaning profile for the retail adapter. **Crucially, the adapter reproduces today's exact
numbers** (raw 1,067,371 → eligible 779,425 → 5,878 customers; see the assessment), gated by the
real-workbook regression test's hashes.

## 9. Schema versioning

- `cbsi-canonical/1.0.0` is the initial version. **Additive** changes (new optional fields/modules)
  bump the minor version; **breaking** changes (field rename/removal, type change) bump the major
  and require a migration + regression re-baseline against the gold fingerprints.
- Every persisted canonical table records `canonical_schema_version`; every analysis run records
  the schema and industry-configuration versions it used (`ingestion_architecture.md` §7), so a
  result is always interpretable against the schema that produced it.
