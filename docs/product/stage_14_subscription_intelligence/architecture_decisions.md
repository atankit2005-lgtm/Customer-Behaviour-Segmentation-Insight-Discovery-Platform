# Stage 14 architecture decisions

## ADR-14-001 — Separate subscription domain

**Accepted.** Subscription has a domain-specific canonical schema and profile. It is not projected into commerce transactions or products. The commerce engine and its required profile fields remain unchanged.

## ADR-14-002 — Independent subscription profile contract

**Accepted.** `SubscriptionProfile` carries profile identity, schema version, active modules, churn horizon and grace period. It does not satisfy the commerce `IndustryProfile` protocol because it does not define transaction rules, RFM, returns, or commerce inactivity targets.

## ADR-14-003 — Currency is a partition key

**Accepted.** Decimal values are retained in canonical billing records; analytical amounts are normalized to numeric values at the pandas boundary and always grouped by currency. No FX conversion or mixed-currency total is produced.

## ADR-14-004 — Censor incomplete churn follow-up

**Accepted and refined in Stage 14.12.** A sample needs explicit `observation_end` coverage through the full prediction window and grace period. Cancellation requests are not effective ends. Payment recovery requires a later successful attempt linked to the same invoice and within the configured attempt window; a source `recovered_date` is used only when it falls on/after the effective terminal date and within grace.

## ADR-14-005 — No performance claim without a temporal training dataset

**Accepted; original implementation status superseded.** Chronological model evaluation code now exists, but the current workspace builds labels/features at one selected cutoff and cannot supply the repeated historical snapshots needed for a valid evaluation. No predictive performance or usable churn score is claimed until a point-in-time dataset builder provides qualifying historical cutoffs.

## ADR-14-006 — Conservative paid-churn eligibility and termination evidence

**Accepted in Stage 14.12.** The paid-churn risk cohort includes only subscriptions observed by the cutoff as `active`, `pending_cancellation`, or `reactivated`, with start date on/before cutoff and no effective terminal date at/before cutoff. These statuses are paid-risk proxies; billability is not independently verified. Trial and paused subscriptions are excluded; cancelled/expired and unknown/future-observed states are not assumed to be active paid relationships. An unknown existing customer subscription censors that customer's label. At the target endpoint a new subscription prevents churn only when an eligible paid-risk status is observed by that endpoint and there is no effective termination on/before it; unresolved new relationships censor the label. Effective termination is the earliest cancellation date, subscription end date, or dated `cancelled`/`expired` lifecycle event; a cancellation request is not effective termination. Involuntary attribution may use an explicit payment-failure reason or reliably ordered linked billing evidence; otherwise attribution is unknown. Invoice recovery requires matching subscription and invoice identifiers; the latest relevant linked attempt state controls, so later failures revoke earlier success. Ambiguous date-only event order is unknown.
