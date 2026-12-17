# Subscription feature, churn and KPI definitions

## Feature calculations

Features are aggregated by customer and accept an explicit `as_of` cutoff. Subscription starts, billing dates and lifecycle events after that cutoff are excluded.

The uploaded `current_status` value is stamped with `status_observed_at` equal to the import date. It is used only when that observation date is at or before the requested cutoff. Earlier snapshots count the status as unknown instead of backdating a current state.

| Feature | Calculation / availability |
|---|---|
| Subscription count | Distinct subscriptions started by cutoff |
| Active subscriptions | Status observed on/before cutoff is active/trial/paused/pending-cancellation/reactivated and no effective end on/before cutoff; otherwise status is unknown |
| Cancelled / expired / trial counts | Count by dated cancellation/end or recorded trial state at cutoff |
| Tenure | Cutoff date minus first subscription start per customer, in calendar days |
| MRR columns | Active recurring price normalized weekly × 52/12, monthly × 1, quarterly × 1/3, annual × 1/12; columns remain currency-specific |
| Payment counts | Observed succeeded/failed statuses through cutoff |
| Failure rate | Failed / (failed + succeeded); null when denominator is zero |
| Successful billed amount | Successful events only; separate currency-specific customer features |
| Lifecycle event counts | Renewal, upgrade, downgrade, pause, resume, cancellation request and reactivation counts, only through cutoff |
| Trial conversion | Trial converts when a recorded conversion event occurs by cutoff; unavailable without event history |
| Recovery | Failed payment followed by a successful payment is counted from billing event order; future events are excluded |
| Subscription-level features | Tenure, observed state, renewal recency, next renewal where status is known, lifecycle counts, payment counts/rates, recovery rate and recurring MRR |

Future-dated rows are excluded. Currency-specific recurring revenue columns are kept separate. CLV and revenue trend forecasts are not calculated. Current status alone cannot reconstruct historical state; dated events and observation timestamps are necessary. Incomplete histories produce unknown or unavailable values, not assumed zero history.

## Churn target

`build_churn_labels` creates subscription-level labels for a configurable forward window. The subscription must have started by the observation cutoff, must not already have ended, and must have `observation_end` coverage through horizon plus grace. A positive is an effective cancellation or subscription end in `(cutoff, cutoff + horizon]`. A cancellation request alone and a failed payment alone are not churn. A recovery date or successful billing event within grace clears the candidate involuntary churn. Incomplete follow-up is censored by exclusion.

`build_customer_churn_labels` aggregates concurrent subscriptions: a customer churns only when every at-risk subscription ends within the prediction window, no new subscription or reactivation occurs, no recovery occurs, and follow-up plus grace is complete. Effective cancellation is voluntary; a non-cancellation end is called involuntary only with explicit `payment_failure` termination reason; other ends remain `other_termination`. Request dates are not effective ends. The model preparation path accepts cutoff-safe numeric features and uses chronological cutoffs for holdout evaluation. It compares class-weighted logistic regression with a prior-class baseline and reports accuracy, balanced accuracy, precision, recall, ROC-AUC and average precision when both classes permit. At least 30 train rows, 10 test rows, multiple cutoffs and both classes in each partition are required by default. Otherwise it returns an unavailable reason. No scores or performance are claimed absent a qualifying imported dataset.

## KPI definitions and availability

- Active, new-at-cutoff, and cancelled counts are observed subscription counts at the supplied date.
- MRR normalizes recurring plan amount using the frequency factors above and is grouped by currency. Unknown frequency or currency is excluded rather than guessed.
- ARR is MRR × 12 by currency, only where recurring frequency and currency are known.
- Failed payment rate uses observed succeeded plus failed payment records; pending statuses are excluded.
- Subscription and customer churn rates are computed over eligible, fully observed label cohorts; otherwise unavailable.
- Trial conversion uses observed trial starts whose configured follow-up matured and recorded conversion outcomes.
- Renewal rate uses due renewal events and their recorded outcomes; missing outcomes are not assumed renewed.
- Payment recovery uses failed events with sufficient later observation and a subsequent successful payment; immature follow-up is excluded.
- Cohort retention uses subscription-start cohorts and complete observation at requested age; immature cohorts are omitted.
- NRR is `(opening recurring revenue + expansion - contraction - churn) / opening recurring revenue` within customer/currency cohorts. It requires two complete customer revenue snapshots. Expansion and contraction are reported separately by currency; currencies are never combined.
- Gross revenue churn and other metrics remain unavailable when required customer-level snapshots or complete histories are absent.
- Failed payments do not contribute to successful billed revenue. No taxes/refunds reconciliation or cross-currency aggregation is performed.
