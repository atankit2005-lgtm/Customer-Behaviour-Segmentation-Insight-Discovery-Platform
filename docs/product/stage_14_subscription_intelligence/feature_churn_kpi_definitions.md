# Subscription feature, churn and KPI definitions

## Feature calculations

Features are aggregated by customer and accept an explicit `as_of` cutoff. Subscription starts, billing dates and lifecycle events after that cutoff are excluded.

The uploaded `current_status` value is stamped with `status_observed_at` equal to the import date. It is used only when that observation date is at or before the requested cutoff. Earlier snapshots count the status as unknown instead of backdating a current state.

| Feature | Calculation / availability |
|---|---|
| Subscription count | Distinct subscriptions started by cutoff |
| Active subscriptions | Count subscriptions with status observed on/before cutoff as active, pending-cancellation, or reactivated and no effective end on/before cutoff. Trial and paused subscriptions are counted separately. |
| Cancelled / expired / trial counts | Count by dated cancellation/end or recorded trial state at cutoff |
| Tenure | Cutoff date minus first subscription start per customer, in calendar days |
| MRR columns | Active recurring price normalized weekly × 52/12, monthly × 1, quarterly × 1/3, annual × 1/12; columns remain currency-specific |
| Payment counts | Observed succeeded/failed statuses through cutoff |
| Failure rate | Failed / (failed + succeeded); null when denominator is zero |
| Successful billed amount | Successful events only; separate currency-specific customer features |
| Lifecycle event counts | Renewal, upgrade, downgrade, pause, resume, cancellation request and reactivation counts through cutoff. Events after an explicit timestamp cutoff are excluded; a date-only event on that same day is treated as unordered and excluded. A date-only cutoff includes its full calendar day. |
| Trial conversion | Trial converts when a recorded conversion event occurs by cutoff; unavailable without event history |
| Recovery | Failed attempts are grouped by subscription and invoice. The latest reliably ordered linked attempt within the configured window determines recovery; a later failure revokes an earlier success, and a subsequent in-window success resolves it. Missing linkage or ambiguous ordering is unknown |
| Subscription-level features | Tenure, observed state, renewal recency, next renewal where status is known, lifecycle counts, payment counts/rates, recovery rate and recurring MRR. Recovery rate is unavailable when mature failed attempts have unknown linkage/order, with the unknown count exposed |

`days_until_next_renewal` uses calendar-day differences when `as_of` and renewal dates are date-only: same day is zero, the following day is one, and past dates are unavailable. When both values include times, it compares UTC instants and reports whole elapsed days. A date-only renewal on the same day as an explicit timestamp cutoff has unknown ordering and is unavailable.

Future-dated rows are excluded. Currency-specific recurring revenue columns are kept separate. CLV and revenue trend forecasts are not calculated. Current status alone cannot reconstruct historical state; dated events and observation timestamps are necessary. Incomplete histories produce unknown or unavailable values, not assumed zero history.

## Churn target

Both label builders use the earliest of the effective `cancellation_date`, `subscription_end_date`, and recorded lifecycle `cancelled`/`expired` event dates. `cancellation_requested_date` is intent only and never ends a subscription. If cancellation and end dates conflict, the earlier effective date controls; simultaneous dates retain voluntary attribution only when cancellation evidence exists.

Paid-churn eligibility at the observation cutoff is explicit. An observed `active`, `pending_cancellation` or `reactivated` status is currently a **paid-risk proxy**; the model does not independently verify that the relationship is billable or that payment is current.

- **Active, pending cancellation, reactivated:** eligible when `status_observed_at` is present and at/before cutoff, the start date is at/before cutoff, and no effective termination is at/before cutoff.
- **Trial or paused:** excluded from the paid-churn risk denominator. Trial conversion and pause/resume are separate lifecycle outcomes.
- **Cancelled or expired:** excluded when known by cutoff or when an effective termination date is at/before cutoff.
- **Unknown or future-observed status:** excluded from subscription labels. At customer level, an unresolved existing subscription censors the customer label because it could be an additional paid relationship.
- **Reactivated after cutoff:** a recorded reactivation within the horizon clears the subscription/customer churn positive.

`build_customer_churn_labels` aggregates concurrent paid-risk subscriptions. A customer is positive only when all eligible paid subscriptions terminate in the horizon, follow-up plus grace is complete, and no eligible paid relationship remains at the prediction endpoint. A new subscription prevents churn only when its paid-risk status is observed by the endpoint and no effective termination is on/before the endpoint. New trial or paused subscriptions do not count as paid retention; new cancelled/expired subscriptions do not prevent churn. A new relationship with unresolved status and no known termination censors the customer label. Customers with no eligible paid-risk subscriptions are omitted.

Attribution is conservative: a dated cancellation or lifecycle `cancelled` event is voluntary. Involuntary attribution may use explicit `termination_reason=payment_failure` or a failed attempt linked to the termination invoice where the billing evidence is reliably ordered; a non-cancellation end without sufficient evidence is `unknown`/`unknown_termination`. Mixed customer-level termination causes are reported as mixed. Cancellation requests and unlinked failed payments alone are insufficient.

Payment recovery requires the same `invoice_id` on attempts for the same subscription. For a failed attempt, later attempts on that invoice are evaluated in sequence: the latest relevant linked state controls, later failure revokes earlier success, and a subsequent success resolves that failure only within `recovery_window_days`. For churn-label recovery, the final reliably ordered state must be successful after terminal evidence and within grace, linked by `termination_invoice_id`. A success on another invoice never resolves the failure. Unlinked or ambiguous attempts remain unknown; a mixed cohort has an unavailable rate rather than a misleading full recovery rate. Explicit `recovered_date` is accepted only when it is on/after termination and within grace.

Event timestamps are compared as UTC instants without dropping time-of-day; timezone-naive timestamps are interpreted as UTC. Date-only source values have calendar-day precision only: when same-day ordering is needed, the order and any dependent recovery/attribution are unknown. A date-only cutoff includes its full calendar day; an explicit timestamp cutoff retains its instant precision.

The model preparation path accepts numeric features and uses a chronological cutoff holdout with class-weighted logistic regression and a prior-class baseline. It reports standard classification metrics when both classes permit. At least 30 train rows, 10 test rows, multiple cutoffs and both classes in each partition are required by default. The current dashboard builds training rows at one selected cutoff, so its model evaluation remains unavailable until a longitudinal snapshot dataset is supplied. No score or performance claim is made from synthetic fixtures.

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
