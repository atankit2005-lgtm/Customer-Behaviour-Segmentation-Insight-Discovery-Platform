# Stage 14.0 — Architecture assessment

> This is the original 14.0 assessment snapshot. Its statements that subscription ingestion is
> single-table and model evaluation is absent were superseded by the Stage 14 continuation. See
> `stage_14_completion_report.md` and ADR-14-006 for current implementation status and churn rules.
> The Stage 14.12 correction cycle preserves event precision, uses linked latest-attempt recovery,
> and treats active status as a paid-risk proxy rather than proof of billability.

## Verified current architecture

- `cbsi.config.profile.IndustryProfile` is the commerce profile contract. It requires commerce return policy, duplicate policy, transaction row accounting, transaction feature fields, commerce clustering, an inactivity `TargetDefinition`, and KPI/insight references.
- `cbsi.data.import_workflow` canonicalizes the fixed eight-column `TRANSACTION_COLUMNS` frame. The import UI sends a confirmed import to `cbsi.app.pipeline.analyze_transactions`.
- `CanonicalCommerceData` and `CanonicalLineIdentitySidecar` represent commerce transactions and lines; they are intentionally not subscription entities.
- The shared app pipeline builds purchase-based RFM features and an inactivity target from transactions. Its current churn labels do not represent subscription cancellation.
- Stage 12 canonical architecture §2.1 explicitly describes subscription as a separate optional domain; its current-status section states subscription analytics was not implemented.
- Stage 13 completion report lists subscription analytics as deferred. Existing Retail and Generic E-commerce pages share the commerce engine.

## Reuse and boundaries

Reuse: CSV/XLSX parsing dependencies (pandas/openpyxl), immutable dataclasses, typed profile metadata, import manifest/provenance records, Streamlit page conventions, and customer-level presentation patterns.

Remain commerce-specific: eight-column transaction schema, transaction line identity, returns, RFM, transaction inactivity churn, commerce KPIs and the existing analysis pipeline.

Missing before Stage 14: subscription records and relationships, subscription file mapping/validation, lifecycle/billing feature logic, subscription churn target/censoring, subscription revenue KPIs, segmentation, dedicated profile, workspace, tests and methodology docs.

## Extension decision

The new `SubscriptionProfile` is a domain-specific profile with its own canonical schema id. It does not subclass or weaken commerce `IndustryProfile`. Subscription ingestion and analysis have a separate package and Streamlit workspace. The shared `ImportManifest` shape records subscription source hash, selected mapping, schema/profile versions, row accounting and validation findings. Only subscription analysis views are activated for this profile.

This keeps the eight-column analytical transaction contract and the Retail/E-commerce profile defaults intact. It also means the current shared predictive model and `AnalysisBundle` are not reused: their labels and features are commerce-specific.

## Compatibility risks

The principal risk is accidental cross-routing into the commerce pipeline. The application dispatches the subscription page independently and does not instantiate `AnalysisConfig` for subscription inputs. The regression suite must verify this, along with unchanged default navigation. Subscription data remains in Streamlit session state; there is no durable store or multi-tenant boundary.

## Open limitations

This first increment accepts one subscription table at a time. The record model names Customer, Plan, BillingEvent and SubscriptionEvent, but the UI does not yet orchestrate multi-table imports into one validated aggregate. Historical reconstruction, reliable involuntary-churn attribution, cohort retention and model training require richer dated event and observation-coverage data. These are disclosed in the data model and completion report.
