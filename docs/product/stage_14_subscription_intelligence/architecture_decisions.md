# Stage 14 architecture decisions

## ADR-14-001 — Separate subscription domain

**Accepted.** Subscription has a domain-specific canonical schema and profile. It is not projected into commerce transactions or products. The commerce engine and its required profile fields remain unchanged.

## ADR-14-002 — Independent subscription profile contract

**Accepted.** `SubscriptionProfile` carries profile identity, schema version, active modules, churn horizon and grace period. It does not satisfy the commerce `IndustryProfile` protocol because it does not define transaction rules, RFM, returns, or commerce inactivity targets.

## ADR-14-003 — Currency is a partition key

**Accepted.** Decimal values are retained in canonical billing records; analytical amounts are normalized to numeric values at the pandas boundary and always grouped by currency. No FX conversion or mixed-currency total is produced.

## ADR-14-004 — Censor incomplete churn follow-up

**Accepted.** A sample needs explicit `observation_end` coverage through the full prediction window. Cancellation requests and failed payments do not constitute an effective end. Grace-period recovery can clear an otherwise positive label when a recovery date is supplied.

## ADR-14-005 — No performance claim without a temporal training dataset

**Accepted.** The available one-table import does not establish repeated historical snapshots or complete feature-at-cutoff histories. This release provides an auditable label builder and operational rule segments, not a trained churn model or claimed predictive performance. A temporal dataset builder and model evaluation are deferred until dated multi-table data is supported.
