# Subscription domain model and ingestion

## Domain

`cbsi.subscription.domain` defines immutable `Customer`, `SubscriptionPlan`, `Subscription`, `BillingEvent`, and `SubscriptionEvent` records. IDs are strings, amounts use `Decimal`, currency is an explicit uppercase three-letter code or unknown, and billing frequency/status/event values are validated. A customer may hold multiple subscriptions. Relationships use identifiers and `validate_relationships` returns dangling customer/plan/event references and declared subscription/billing currency mismatches. `BillingEvent.invoice_id` groups attempts for the same invoice; `Subscription.termination_invoice_id` identifies the invoice explicitly associated with payment-related termination when the source provides that relationship.

These records are independent from `Transaction`, `TransactionLine`, and `Product`. Subscription plans are not commerce products and renewals are not invented invoice transactions.

`Subscription.termination_invoice_id` is appended after the original positional fields to preserve existing positional constructor behavior for `source_id` and `import_id`.

## Multi-table import

`import_subscription_file` reads CSV and XLSX through pandas/openpyxl with an explicit source-column-to-canonical-field mapping. `import_subscription_tables` associates entity files for customers, plans, subscriptions, billing events, lifecycle events and customer revenue snapshots. Each entity has its own required fields and primary key. Duplicate keys are rejected after the first occurrence. It validates identifiers, dates, finite/nonnegative amounts, currency, statuses, frequencies and event/payment values. Cross-table validation reports orphan customers, plans, subscriptions, billing/lifecycle events and currency mismatches. Each finding identifies the entity and source row where applicable. Rejected source rows and findings remain available in import results; they are not silently discarded. `invoice_id` and `termination_invoice_id` are optional explicit linkage fields for attempt-level payment recovery and churn-label recovery. Without these links, recovery is unavailable rather than inferred from a later same-subscription success. No currency conversion occurs.

The Streamlit workspace supports individual entity uploads with CSV/XLSX selection, worksheet choice, explicit mapping and a validation/association action. It records source SHA-256, confirmed mapping, schema/profile version, source columns, findings, and source/accepted/rejected row accounting in `ImportManifest` forms. It stamps imported subscription status with its observation date so a later cutoff cannot treat that state as historical. Provenance and uploaded data live in session state; they are not durable. Billing-attempt recovery uses the latest reliably ordered attempt linked to the same subscription and invoice; missing linkage or ambiguous same-day date-only ordering remains unknown.

## Current import limits

The related uploads are selected and mapped as separate files; there is no durable import registry or resumable multi-session job. Some temporal transition anomalies are warnings and do not reconstruct state when source event history is incomplete. Missing plan references remain allowed where no plan identifier is supplied; supplied references are checked against imported plans.
