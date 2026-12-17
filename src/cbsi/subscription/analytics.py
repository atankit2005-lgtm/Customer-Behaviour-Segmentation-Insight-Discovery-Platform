"""Subscription lifecycle features, cutoff-safe labels, currency-aware KPIs and segments."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd

_MONTHS = {
    "weekly": Decimal("52") / 12,
    "monthly": Decimal("1"),
    "quarterly": Decimal("1") / 3,
    "annual": Decimal("1") / 12,
}


def _date_series(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, errors="coerce").dt.normalize()


def build_customer_features(
    subscriptions: pd.DataFrame,
    *,
    as_of: date | str,
    billing_events: pd.DataFrame | None = None,
    events: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Aggregate observed subscription data by customer at an explicit date cutoff.

    Future-dated subscriptions, billing events and lifecycle events are excluded. Current
    status is deliberately not used to reconstruct historical state; dates/events are required.
    MRR is returned per customer and currency, never summed across currencies.
    """
    required = {
        "customer_id",
        "subscription_id",
        "subscription_start_date",
        "current_status",
        "billing_frequency",
    }
    missing = required - set(subscriptions.columns)
    if missing:
        raise ValueError(f"Missing subscription columns: {', '.join(sorted(missing))}")
    cutoff = pd.Timestamp(as_of).normalize()
    frame = subscriptions.copy()
    frame["subscription_start_date"] = _date_series(frame["subscription_start_date"])
    frame = frame.loc[
        frame["subscription_start_date"].notna() & frame["subscription_start_date"].le(cutoff)
    ].copy()
    frame["tenure_days"] = (cutoff - frame["subscription_start_date"]).dt.days
    frame["cancellation_date"] = _date_series(
        frame.get("cancellation_date", pd.Series(pd.NaT, index=frame.index))
    )
    frame["subscription_end_date"] = _date_series(
        frame.get("subscription_end_date", pd.Series(pd.NaT, index=frame.index))
    )
    status_observed = _date_series(
        frame.get("status_observed_at", pd.Series(pd.NaT, index=frame.index))
    )
    frame["status_known_at_cutoff"] = status_observed.le(cutoff).fillna(False)
    ended = frame["cancellation_date"].le(cutoff) | frame["subscription_end_date"].le(cutoff)
    frame["observed_ended"] = ended.fillna(False)
    frame["active_at_cutoff"] = (
        ~frame["observed_ended"]
        & frame["status_known_at_cutoff"]
        & frame["current_status"].isin(["active", "pending_cancellation", "reactivated"])
    )
    frame["paused_at_cutoff"] = (
        ~frame["observed_ended"]
        & frame["status_known_at_cutoff"]
        & frame["current_status"].eq("paused")
    )
    if "trial_start_date" in frame:
        trial_start = _date_series(frame["trial_start_date"])
        frame["is_trial"] = (
            trial_start.le(cutoff)
            & frame["status_known_at_cutoff"]
            & frame["current_status"].eq("trial")
        )
    else:
        frame["is_trial"] = False
    frame["is_cancelled"] = frame["cancellation_date"].le(cutoff).fillna(False)
    frame["is_expired"] = (
        frame["subscription_end_date"].le(cutoff).fillna(False) & ~frame["is_cancelled"]
    )
    frame["mrr"] = pd.NA
    if "amount" in frame and "currency" in frame:
        frame["mrr"] = [
            float(Decimal(str(amount)) * _MONTHS[str(freq)])
            if pd.notna(amount) and pd.notna(currency) and str(freq) in _MONTHS
            else pd.NA
            for amount, freq, currency in zip(
                frame["amount"], frame["billing_frequency"], frame["currency"], strict=True
            )
        ]
    grouped = frame.groupby("customer_id", dropna=True)
    result = grouped.agg(
        subscription_count=("subscription_id", "nunique"),
        active_subscriptions=("active_at_cutoff", "sum"),
        paused_subscriptions=("paused_at_cutoff", "sum"),
        cancelled_subscriptions=("is_cancelled", "sum"),
        expired_subscriptions=("is_expired", "sum"),
        trial_subscriptions=("is_trial", "sum"),
        status_unknown_subscriptions=(
            "status_known_at_cutoff",
            lambda values: int((~values).sum()),
        ),
        tenure_days=("tenure_days", "max"),
        first_subscription_date=("subscription_start_date", "min"),
    ).reset_index()
    if billing_events is not None and not billing_events.empty:
        if not {"subscription_id", "event_date", "payment_status"}.issubset(billing_events):
            raise ValueError(
                "Billing events require subscription_id, event_date, and payment_status"
            )
        bill = billing_events.copy()
        bill["event_date"] = pd.to_datetime(bill["event_date"], errors="coerce").dt.normalize()
        bill = bill.loc[bill["event_date"].le(cutoff)]
        owners = frame[["subscription_id", "customer_id"]].drop_duplicates()
        bill = bill.merge(owners, on="subscription_id", how="inner")
        counts = bill.pivot_table(
            index="customer_id",
            columns="payment_status",
            values="subscription_id",
            aggfunc="count",
            fill_value=0,
        )
        counts.columns = [f"{col}_payment_count" for col in counts.columns]
        result = result.merge(counts.reset_index(), on="customer_id", how="left")
        success = result.get("succeeded_payment_count", pd.Series(0, index=result.index)).fillna(0)
        failed = result.get("failed_payment_count", pd.Series(0, index=result.index)).fillna(0)
        result["payment_failure_rate"] = failed.div(success + failed).where(success + failed > 0)
        successful = bill.loc[bill["payment_status"].eq("succeeded")]
        if "amount" in successful:
            sums = (
                successful.groupby(["customer_id", "currency"], dropna=False)["amount"]
                .sum()
                .rename("successful_billed_amount")
                .reset_index()
            )
            sums["feature"] = (
                sums["currency"]
                .fillna("unknown")
                .map(lambda currency: f"successful_billed_amount_{currency}")
            )
            wide = sums.pivot(
                index="customer_id", columns="feature", values="successful_billed_amount"
            ).reset_index()
            result = result.merge(wide, on="customer_id", how="left")
    if "mrr" in frame:
        mrr = frame.loc[frame["active_at_cutoff"] & frame["mrr"].notna()].copy()
        mrr["feature"] = mrr["currency"].fillna("unknown").map(lambda currency: f"mrr_{currency}")
        mrr = (
            mrr.groupby(["customer_id", "feature"], dropna=False)["mrr"]
            .sum()
            .unstack("feature")
            .reset_index()
        )
        result = result.merge(mrr, on="customer_id", how="left")
    if events is not None and not events.empty:
        ev = events.copy()
        ev["event_date"] = pd.to_datetime(ev["event_date"], errors="coerce").dt.normalize()
        ev = ev.loc[ev["event_date"].le(cutoff)].merge(
            frame[["subscription_id", "customer_id"]].drop_duplicates(),
            on="subscription_id",
            how="inner",
        )
        event_counts = ev.pivot_table(
            index="customer_id",
            columns="event_type",
            values="event_id" if "event_id" in ev else "subscription_id",
            aggfunc="count",
            fill_value=0,
        )
        event_counts.columns = [f"{name}_event_count" for name in event_counts.columns]
        event_counts = event_counts.groupby(level=0).sum().reset_index()
        result = result.merge(event_counts, on="customer_id", how="left")
    return result


def build_churn_labels(
    subscriptions: pd.DataFrame,
    *,
    observation_cutoff: date | str,
    prediction_days: int = 90,
    grace_days: int = 0,
    billing_events: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return eligible subscription-level labels; voluntary/involuntary attribution is separate.

    An end is positive only when effective cancellation/end is in the forward window. A
    cancellation request alone is not an end. Billing failure alone is never a churn label.
    Rows without complete follow-up through the prediction window are censored and omitted.
    """
    if prediction_days <= 0 or grace_days < 0:
        raise ValueError("prediction_days must be positive and grace_days non-negative")
    cutoff = pd.Timestamp(observation_cutoff).normalize()
    end = cutoff + pd.Timedelta(days=prediction_days)
    data = subscriptions.copy()
    start = _date_series(data["subscription_start_date"])
    cancellation = _date_series(data.get("cancellation_date", pd.Series(pd.NaT, index=data.index)))
    effective_end = _date_series(
        data.get("subscription_end_date", pd.Series(pd.NaT, index=data.index))
    )
    terminal = cancellation.fillna(effective_end)
    eligible = start.le(cutoff) & (terminal.isna() | terminal.gt(cutoff))
    # The input needs source coverage through the end; caller asserts this by passing
    # observation_end. Without it, outcome absence cannot be distinguished from censoring.
    observed_until = pd.to_datetime(
        data.get("observation_end", pd.Series(pd.NaT, index=data.index)), errors="coerce"
    ).dt.normalize()
    eligible &= observed_until.ge(end + pd.Timedelta(days=grace_days))
    ended_in_window = terminal.gt(cutoff) & terminal.le(end) & terminal.notna()
    data["label"] = ended_in_window.astype("int8")
    data["churn_type"] = "none"
    data.loc[ended_in_window & cancellation.notna(), "churn_type"] = "voluntary"
    data.loc[ended_in_window & cancellation.isna(), "churn_type"] = "involuntary_or_other"
    if "recovered_date" in data:
        recovered = _date_series(data["recovered_date"])
        recovered_label = (
            ended_in_window
            & recovered.notna()
            & recovered.le(terminal + pd.Timedelta(days=grace_days))
        )
        data.loc[recovered_label, "label"] = 0
        data.loc[recovered_label, "churn_type"] = "recovered"
    if billing_events is not None and not billing_events.empty:
        billing = billing_events.copy()
        billing["event_date"] = _date_series(billing["event_date"])
        successful = billing.loc[billing["payment_status"].eq("succeeded")]
        reasons = data.get("termination_reason", pd.Series("", index=data.index))
        payment_failure = reasons.eq("payment_failure")
        recovered_ids = set(
            data.loc[ended_in_window & payment_failure, "subscription_id"]
        )
        recovered_payments = successful.loc[
            successful["subscription_id"].isin(recovered_ids)
        ].merge(data[["subscription_id"]].assign(_terminal=terminal), on="subscription_id")
        payment_recovered = recovered_payments["event_date"].le(
            recovered_payments["_terminal"] + pd.Timedelta(days=grace_days)
        )
        recovered_payment_ids = set(recovered_payments.loc[payment_recovered, "subscription_id"])
        recovered_label = ended_in_window & data["subscription_id"].isin(recovered_payment_ids)
        data.loc[recovered_label, "label"] = 0
        data.loc[recovered_label, "churn_type"] = "recovered"
    data["observation_cutoff"] = cutoff
    data["prediction_end"] = end
    return data.loc[eligible].reset_index(drop=True)


def build_customer_churn_labels(
    subscriptions: pd.DataFrame,
    *,
    observation_cutoff: date | str,
    prediction_days: int = 90,
    grace_days: int = 0,
    lifecycle_events: pd.DataFrame | None = None,
    billing_events: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Create a censored customer target across all of that customer's subscriptions.

    A customer churns only if every subscription active at cutoff ends in the forward window,
    there is complete observation through the horizon, and no new subscription or reactivation
    occurs in that window. Cancellation request dates are never treated as effective ends.
    """
    if prediction_days <= 0 or grace_days < 0:
        raise ValueError("prediction_days must be positive and grace_days non-negative")
    required = {"customer_id", "subscription_id", "subscription_start_date"}
    if not required.issubset(subscriptions):
        raise ValueError(
            f"Missing churn fields: {', '.join(sorted(required - set(subscriptions)))}"
        )
    cutoff = pd.Timestamp(observation_cutoff).normalize()
    horizon_end = cutoff + pd.Timedelta(days=prediction_days)
    data = subscriptions.copy()
    data["subscription_start_date"] = _date_series(data["subscription_start_date"])
    data["cancellation_date"] = _date_series(
        data.get("cancellation_date", pd.Series(pd.NaT, index=data.index))
    )
    data["subscription_end_date"] = _date_series(
        data.get("subscription_end_date", pd.Series(pd.NaT, index=data.index))
    )
    data["effective_end"] = data["cancellation_date"].fillna(data["subscription_end_date"])
    data["observation_end"] = _date_series(
        data.get("observation_end", pd.Series(pd.NaT, index=data.index))
    )
    data["status_observed_at"] = _date_series(
        data.get("status_observed_at", pd.Series(pd.NaT, index=data.index))
    )
    if lifecycle_events is None:
        reactivated_customers: set[str] = set()
    else:
        ev = lifecycle_events.copy()
        ev["event_date"] = _date_series(ev["event_date"])
        ev = ev.loc[
            ev["event_type"].eq("reactivated")
            & ev["event_date"].gt(cutoff)
            & ev["event_date"].le(horizon_end)
        ]
        owners = data[["subscription_id", "customer_id"]].drop_duplicates()
        reactivated_customers = set(
            ev.merge(owners, on="subscription_id", how="inner")["customer_id"].astype(str)
        )
    rows: list[dict[str, object]] = []
    for customer_id, customer_rows in data.groupby("customer_id", dropna=True):
        relevant = customer_rows.loc[customer_rows["subscription_start_date"].le(horizon_end)]
        at_risk = relevant.loc[
            relevant["subscription_start_date"].le(cutoff)
            & (relevant["effective_end"].isna() | relevant["effective_end"].gt(cutoff))
        ]
        if at_risk.empty:
            continue
        terminal_status = at_risk.get("current_status", pd.Series("", index=at_risk.index)).isin(
            ["cancelled", "expired"]
        )
        if terminal_status.any():
            at_risk = at_risk.loc[~terminal_status]
        if at_risk.empty or at_risk["status_observed_at"].isna().any():
            continue
        if at_risk["status_observed_at"].gt(cutoff).any():
            continue
        coverage_rows = relevant.loc[
            relevant["subscription_start_date"].gt(cutoff)
            | relevant["subscription_id"].isin(at_risk["subscription_id"])
        ]
        coverage = coverage_rows["observation_end"]
        if coverage.isna().any() or coverage.min() < horizon_end + pd.Timedelta(days=grace_days):
            continue
        end_dates = at_risk["effective_end"]
        all_ended = end_dates.notna().all() & end_dates.le(horizon_end).all()
        new_subscriber = relevant["subscription_start_date"].gt(cutoff).any()
        recovered = False
        if "recovered_date" in at_risk:
            recovered_dates = _date_series(at_risk["recovered_date"])
            recovered = bool(
                (
                    recovered_dates.notna()
                    & recovered_dates.le(end_dates + pd.Timedelta(days=grace_days))
                ).any()
            )
        if billing_events is not None and not billing_events.empty:
            payment_failure_ids = set(
                at_risk.loc[
                    at_risk.get("termination_reason", pd.Series("", index=at_risk.index)).eq(
                        "payment_failure"
                    ),
                    "subscription_id",
                ]
            )
            if payment_failure_ids:
                successful = billing_events.loc[
                    billing_events["subscription_id"].isin(payment_failure_ids)
                    & billing_events["payment_status"].eq("succeeded")
                ].copy()
                successful["event_date"] = _date_series(successful["event_date"])
                successful = successful.merge(
                    at_risk[["subscription_id", "effective_end"]], on="subscription_id"
                )
                recovered = recovered or bool(
                    successful["event_date"].le(
                        successful["effective_end"] + pd.Timedelta(days=grace_days)
                    ).any()
                )
        churned = bool(
            all_ended
            and not new_subscriber
            and not recovered
            and str(customer_id) not in reactivated_customers
        )
        if churned:
            voluntary = at_risk["cancellation_date"].notna().all()
            reasons = (
                at_risk["termination_reason"].astype("string").str.casefold()
                if "termination_reason" in at_risk
                else pd.Series("", index=at_risk.index, dtype="string")
            )
            if voluntary:
                churn_type = "voluntary"
            elif reasons.eq("payment_failure").all():
                churn_type = "involuntary"
            else:
                churn_type = "other_termination"
        elif recovered:
            churn_type = "recovered"
        elif str(customer_id) in reactivated_customers:
            churn_type = "reactivated"
        elif new_subscriber:
            churn_type = "retained_new_subscription"
        else:
            churn_type = "retained_subscription"
        rows.append(
            {
                "customer_id": customer_id,
                "label": int(churned),
                "churn_type": churn_type,
                "at_risk_subscriptions": int(len(at_risk)),
                "observation_cutoff": cutoff,
                "prediction_end": horizon_end,
                "observation_end": coverage.min(),
            }
        )
    return pd.DataFrame(
        rows,
        columns=(
            "customer_id",
            "label",
            "churn_type",
            "at_risk_subscriptions",
            "observation_cutoff",
            "prediction_end",
            "observation_end",
        ),
    )


def build_subscription_features(
    subscriptions: pd.DataFrame,
    *,
    as_of: date | str,
    billing_events: pd.DataFrame | None = None,
    lifecycle_events: pd.DataFrame | None = None,
    recovery_window_days: int = 30,
) -> pd.DataFrame:
    """Produce one cutoff-aware record per subscription, including lifecycle/payment history."""
    if recovery_window_days < 0:
        raise ValueError("recovery_window_days must be non-negative")
    cutoff = pd.Timestamp(as_of).normalize()
    data = subscriptions.copy()
    data["subscription_start_date"] = _date_series(data["subscription_start_date"])
    data = data.loc[data["subscription_start_date"].le(cutoff)].copy()
    data["tenure_days"] = (cutoff - data["subscription_start_date"]).dt.days
    data["cancellation_date"] = _date_series(
        data.get("cancellation_date", pd.Series(pd.NaT, index=data.index))
    )
    data["subscription_end_date"] = _date_series(
        data.get("subscription_end_date", pd.Series(pd.NaT, index=data.index))
    )
    data["cancellation_requested_date"] = _date_series(
        data.get("cancellation_requested_date", pd.Series(pd.NaT, index=data.index))
    )
    status_at = _date_series(data.get("status_observed_at", pd.Series(pd.NaT, index=data.index)))
    state_known = status_at.le(cutoff).fillna(False)
    ended = data["cancellation_date"].le(cutoff).fillna(False) | data["subscription_end_date"].le(
        cutoff
    ).fillna(False)
    data["state_known"] = state_known
    data["active_at_cutoff"] = (
        state_known
        & ~ended
        & data["current_status"].isin(["active", "pending_cancellation", "reactivated"])
    )
    data["paused_at_cutoff"] = state_known & ~ended & data["current_status"].eq("paused")
    data["cancelled_at_cutoff"] = data["cancellation_date"].le(cutoff).fillna(False)
    data["expired_at_cutoff"] = (
        data["subscription_end_date"].le(cutoff).fillna(False) & ~data["cancelled_at_cutoff"]
    )
    data["trial_at_cutoff"] = False
    if "trial_start_date" in data:
        data["trial_at_cutoff"] = (
            state_known
            & _date_series(data["trial_start_date"]).le(cutoff)
            & data["current_status"].eq("trial")
        )
    data["trial_converted"] = False
    if lifecycle_events is not None and not lifecycle_events.empty:
        ev = lifecycle_events.copy()
        ev["event_date"] = _date_series(ev["event_date"])
        ev = ev.loc[ev["event_date"].le(cutoff)]
        convert = ev.loc[ev["event_type"].eq("trial_converted")].groupby("subscription_id").size()
        data["trial_converted"] = data["subscription_id"].map(convert).fillna(0).gt(0)
        for event_name, feature_name in (
            ("renewed", "renewal_count"),
            ("upgraded", "upgrade_count"),
            ("downgraded", "downgrade_count"),
            ("paused", "pause_count"),
            ("resumed", "resume_count"),
            ("cancellation_requested", "cancellation_request_count"),
            ("reactivated", "reactivation_count"),
        ):
            count = ev.loc[ev["event_type"].eq(event_name)].groupby("subscription_id").size()
            data[feature_name] = data["subscription_id"].map(count).fillna(0).astype(int)
        renewals = (
            ev.loc[ev["event_type"].eq("renewed")].groupby("subscription_id")["event_date"].max()
        )
        data["days_since_last_renewal"] = (cutoff - data["subscription_id"].map(renewals)).dt.days
    else:
        for feature_name in (
            "renewal_count",
            "upgrade_count",
            "downgrade_count",
            "pause_count",
            "resume_count",
            "cancellation_request_count",
            "reactivation_count",
        ):
            data[feature_name] = pd.NA
        data["days_since_last_renewal"] = pd.NA
    if "next_renewal_date" in data:
        next_date = _date_series(data["next_renewal_date"])
        data["days_until_next_renewal"] = (next_date - cutoff).dt.days.where(
            next_date.ge(cutoff) & state_known
        )
    else:
        data["days_until_next_renewal"] = pd.NA
    for status in ("succeeded", "failed"):
        data[f"{status}_payment_count"] = 0
    data["payment_failure_rate"] = pd.NA
    data["payment_recovery_rate"] = pd.NA
    if billing_events is not None and not billing_events.empty:
        bill = billing_events.copy()
        bill["event_date"] = _date_series(bill["event_date"])
        bill = bill.loc[bill["event_date"].le(cutoff)]
        grouped = bill.pivot_table(
            index="subscription_id",
            columns="payment_status",
            values="billing_event_id",
            aggfunc="count",
            fill_value=0,
        )
        for status in ("succeeded", "failed"):
            if status in grouped:
                data[f"{status}_payment_count"] = (
                    data["subscription_id"].map(grouped[status]).fillna(0).astype(int)
                )
        denominator = data["failed_payment_count"] + data["succeeded_payment_count"]
        data["payment_failure_rate"] = (
            data["failed_payment_count"].div(denominator).where(denominator.gt(0))
        )
        recovery: dict[str, float] = {}
        for sub_id, payments in bill.sort_values("event_date").groupby("subscription_id"):
            failures = payments.loc[payments["payment_status"].eq("failed"), "event_date"]
            successes = payments.loc[payments["payment_status"].eq("succeeded"), "event_date"]
            if len(failures):
                recovered_count = sum(
                    bool(
                        (
                            successes.gt(failure)
                            & successes.le(failure + pd.Timedelta(days=recovery_window_days))
                        ).any()
                    )
                    for failure in failures
                )
                recovery[str(sub_id)] = recovered_count / len(failures)
        data["payment_recovery_rate"] = data["subscription_id"].map(recovery)
    data["mrr"] = pd.NA
    if {"amount", "currency", "billing_frequency"}.issubset(data):
        data["mrr"] = [
            float(Decimal(str(amount)) * _MONTHS[str(freq)])
            if pd.notna(amount) and pd.notna(currency) and str(freq) in _MONTHS
            else pd.NA
            for amount, currency, freq in zip(
                data["amount"], data["currency"], data["billing_frequency"], strict=True
            )
        ]
        data.loc[~data["active_at_cutoff"], "mrr"] = pd.NA
    return data.reset_index(drop=True)


def calculate_trial_conversion(
    subscriptions: pd.DataFrame,
    lifecycle_events: pd.DataFrame,
    *,
    as_of: date | str,
    conversion_window_days: int = 30,
) -> dict[str, object]:
    """Trial conversion rate over trials whose full conversion window has elapsed."""
    if conversion_window_days <= 0:
        raise ValueError("conversion_window_days must be positive")
    cutoff = pd.Timestamp(as_of).normalize()
    if not {"subscription_id", "trial_start_date"}.issubset(subscriptions):
        return {
            "rate": None,
            "eligible_trials": 0,
            "converted_trials": 0,
            "status": "unavailable: trial start dates missing",
        }
    trials = subscriptions[["subscription_id", "trial_start_date"]].copy()
    trials["trial_start_date"] = _date_series(trials["trial_start_date"])
    trials = trials.loc[
        trials["trial_start_date"].notna()
        & (trials["trial_start_date"] + pd.Timedelta(days=conversion_window_days)).le(cutoff)
    ]
    if trials.empty:
        return {
            "rate": None,
            "eligible_trials": 0,
            "converted_trials": 0,
            "status": "unavailable: no fully observed trial cohort",
        }
    events = lifecycle_events.copy()
    events["event_date"] = _date_series(events["event_date"])
    events = events.loc[
        events["event_type"].eq("trial_converted") & events["event_date"].le(cutoff)
    ]
    merged = trials.merge(events, on="subscription_id", how="left", suffixes=("", "_event"))
    timely = merged["event_date"].ge(merged["trial_start_date"]) & merged["event_date"].le(
        merged["trial_start_date"] + pd.Timedelta(days=conversion_window_days)
    )
    converted_ids = set(merged.loc[timely, "subscription_id"].astype(str))
    converted = int(trials["subscription_id"].astype(str).isin(converted_ids).sum())
    return {
        "rate": converted / len(trials),
        "eligible_trials": len(trials),
        "converted_trials": converted,
        "status": "computed",
    }


def calculate_payment_recovery(
    billing_events: pd.DataFrame,
    *,
    as_of: date | str,
    recovery_window_days: int = 30,
) -> dict[str, object]:
    """Share of failed billing events followed by a successful payment within a fixed window."""
    if recovery_window_days < 0:
        raise ValueError("recovery_window_days must be non-negative")
    required = {"subscription_id", "event_date", "payment_status"}
    if not required.issubset(billing_events):
        return {
            "rate": None,
            "failed_events": 0,
            "recovered_events": 0,
            "status": "unavailable: incomplete billing event fields",
        }
    cutoff = pd.Timestamp(as_of).normalize()
    data = billing_events.copy()
    data["event_date"] = _date_series(data["event_date"])
    data = data.loc[data["event_date"].le(cutoff)].sort_values("event_date")
    failures = data.loc[data["payment_status"].eq("failed")]
    eligible = failures.loc[
        failures["event_date"] + pd.Timedelta(days=recovery_window_days) <= cutoff
    ]
    successes = data.loc[data["payment_status"].eq("succeeded")]
    recovered = 0
    for failure in eligible.itertuples(index=False):
        subsequent = successes.loc[
            successes["subscription_id"].eq(failure.subscription_id)
            & successes["event_date"].gt(failure.event_date)
            & successes["event_date"].le(
                failure.event_date + pd.Timedelta(days=recovery_window_days)
            )
        ]
        recovered += int(not subsequent.empty)
    denominator = len(eligible)
    return {
        "rate": recovered / denominator if denominator else None,
        "failed_events": denominator,
        "recovered_events": recovered,
        "status": "computed"
        if denominator
        else "unavailable: no fully observed failed payment cohort",
    }


def calculate_renewal_rate(
    lifecycle_events: pd.DataFrame,
    billing_events: pd.DataFrame,
    *,
    as_of: date | str,
    recovery_window_days: int = 30,
) -> dict[str, object]:
    """Rate of observed renewal-due events followed by a successful renewal payment."""
    cutoff = pd.Timestamp(as_of).normalize()
    due = lifecycle_events.loc[lifecycle_events["event_type"].eq("renewal_due")].copy()
    due["event_date"] = _date_series(due["event_date"])
    due = due.loc[due["event_date"] + pd.Timedelta(days=recovery_window_days) <= cutoff]
    if due.empty:
        return {
            "rate": None,
            "due_events": 0,
            "renewed_events": 0,
            "status": "unavailable: no fully observed renewal-due cohort",
        }
    bills = billing_events.copy()
    bills["event_date"] = _date_series(bills["event_date"])
    renewed = 0
    for due_event in due.itertuples(index=False):
        matched = bills.loc[
            bills["subscription_id"].eq(due_event.subscription_id)
            & bills["event_type"].eq("renewal")
            & bills["payment_status"].eq("succeeded")
            & bills["event_date"].gt(due_event.event_date)
            & bills["event_date"].le(due_event.event_date + pd.Timedelta(days=recovery_window_days))
        ]
        renewed += int(not matched.empty)
    return {
        "rate": renewed / len(due),
        "due_events": len(due),
        "renewed_events": renewed,
        "status": "computed",
    }


def build_retention_cohorts(
    subscriptions: pd.DataFrame,
    *,
    as_of: date | str,
    periods_months: tuple[int, ...] = (1, 3, 6, 12),
) -> pd.DataFrame:
    """Customer cohort retention at fixed month ages; incomplete follow-up cells are omitted."""
    if any(month <= 0 for month in periods_months):
        raise ValueError("retention periods must be positive month counts")
    cutoff = pd.Timestamp(as_of).normalize()
    data = subscriptions.copy()
    data["subscription_start_date"] = _date_series(data["subscription_start_date"])
    data["subscription_end_date"] = _date_series(
        data.get("subscription_end_date", pd.Series(pd.NaT, index=data.index))
    )
    data["cancellation_date"] = _date_series(
        data.get("cancellation_date", pd.Series(pd.NaT, index=data.index))
    )
    data["observation_end"] = _date_series(
        data.get("observation_end", pd.Series(pd.NaT, index=data.index))
    )
    first = data.groupby("customer_id")["subscription_start_date"].min().rename("cohort_date")
    rows: list[dict[str, object]] = []
    for customer_id, cohort_date in first.items():
        customer_rows = data.loc[data["customer_id"].eq(customer_id)]
        cohort_month = cohort_date.to_period("M").to_timestamp()
        for months in periods_months:
            milestone = cohort_date + pd.DateOffset(months=months)
            if milestone > cutoff:
                continue
            coverage = customer_rows["observation_end"]
            if coverage.isna().any() or coverage.min() < milestone:
                continue
            active = customer_rows.loc[
                customer_rows["subscription_start_date"].le(milestone)
                & (
                    customer_rows["subscription_end_date"].isna()
                    | customer_rows["subscription_end_date"].ge(milestone)
                )
                & (
                    customer_rows["cancellation_date"].isna()
                    | customer_rows["cancellation_date"].ge(milestone)
                )
            ]
            rows.append(
                {
                    "customer_id": customer_id,
                    "cohort_month": cohort_month,
                    "months_since_cohort": months,
                    "retained": int(not active.empty),
                }
            )
    detail = pd.DataFrame(rows)
    if detail.empty:
        return pd.DataFrame(
            columns=(
                "cohort_month",
                "months_since_cohort",
                "cohort_customers",
                "retained_customers",
                "retention_rate",
            )
        )
    return (
        detail.groupby(["cohort_month", "months_since_cohort"])["retained"]
        .agg(cohort_customers="size", retained_customers="sum")
        .assign(
            retention_rate=lambda frame: frame["retained_customers"] / frame["cohort_customers"]
        )
        .reset_index()
    )


def calculate_net_revenue_retention(
    revenue_snapshots: pd.DataFrame,
    *,
    cohort_start: date | str,
    cohort_end: date | str,
) -> pd.DataFrame:
    """Compute NRR and expansion/contraction per currency from complete explicit snapshots.

    Every starting customer/currency pair must have a matching end snapshot. Missing end rows
    produce unavailable currency output rather than being assumed to mean zero revenue.
    """
    required = {"customer_id", "snapshot_date", "currency", "mrr"}
    if not required.issubset(revenue_snapshots):
        raise ValueError(f"Revenue snapshots require: {', '.join(sorted(required))}")
    data = revenue_snapshots.copy()
    data["snapshot_date"] = _date_series(data["snapshot_date"])
    start = pd.Timestamp(cohort_start).normalize()
    end = pd.Timestamp(cohort_end).normalize()
    start_data = data.loc[data["snapshot_date"].eq(start)]
    end_data = data.loc[data["snapshot_date"].eq(end)]
    rows: list[dict[str, object]] = []
    for currency, cohort in start_data.groupby("currency", dropna=False):
        end_currency = end_data.loc[end_data["currency"].eq(currency)]
        cohort_ids = set(cohort["customer_id"])
        end_cohort = end_currency.loc[end_currency["customer_id"].isin(cohort_ids)]
        if (
            end_cohort["customer_id"].duplicated().any()
            or set(end_cohort["customer_id"]) != cohort_ids
        ):
            rows.append({"currency": currency, "status": "unavailable: incomplete end snapshot"})
            continue
        start_by_customer = cohort.set_index("customer_id")["mrr"].astype(float)
        end_by_customer = end_cohort.set_index("customer_id")["mrr"].astype(float)
        delta = end_by_customer - start_by_customer
        start_mrr = float(start_by_customer.sum())
        end_mrr = float(end_by_customer.sum())
        rows.append(
            {
                "currency": currency,
                "starting_mrr": start_mrr,
                "ending_mrr": end_mrr,
                "expansion_mrr": float(delta.clip(lower=0).sum()),
                "contraction_and_churn_mrr": float((-delta.clip(upper=0)).sum()),
                "nrr": end_mrr / start_mrr if start_mrr > 0 else None,
                "starting_customers": len(cohort_ids),
                "status": "computed" if start_mrr > 0 else "unavailable: zero starting MRR",
            }
        )
    return pd.DataFrame(rows)


def build_subscription_kpis(
    subscriptions: pd.DataFrame,
    *,
    as_of: date | str,
    plans: pd.DataFrame | None = None,
    billing_events: pd.DataFrame | None = None,
    lifecycle_events: pd.DataFrame | None = None,
    customer_labels: pd.DataFrame | None = None,
    subscription_labels: pd.DataFrame | None = None,
) -> dict[str, object]:
    """Calculate observed KPIs; revenue values are grouped by currency."""
    cutoff = pd.Timestamp(as_of).normalize()
    frame = subscriptions.copy()
    frame["subscription_start_date"] = _date_series(frame["subscription_start_date"])
    known = frame.loc[frame["subscription_start_date"].le(cutoff)].copy()
    status_observed = _date_series(
        known.get("status_observed_at", pd.Series(pd.NaT, index=known.index))
    )
    known["status_known_at_cutoff"] = status_observed.le(cutoff).fillna(False)
    end_dates = _date_series(
        known.get("subscription_end_date", pd.Series(pd.NaT, index=known.index))
    )
    cancels = _date_series(known.get("cancellation_date", pd.Series(pd.NaT, index=known.index)))
    active = (
        ~(end_dates.le(cutoff).fillna(False) | cancels.le(cutoff).fillna(False))
        & known["status_known_at_cutoff"]
        & known["current_status"].isin(["active", "pending_cancellation", "reactivated"])
    )
    paused = (
        ~(end_dates.le(cutoff).fillna(False) | cancels.le(cutoff).fillna(False))
        & known["status_known_at_cutoff"]
        & known["current_status"].eq("paused")
    )
    trials = (
        ~(end_dates.le(cutoff).fillna(False) | cancels.le(cutoff).fillna(False))
        & known["status_known_at_cutoff"]
        & known["current_status"].eq("trial")
    )
    out: dict[str, Any] = {
        "active_subscriptions": int(active.sum()),
        "paused_subscriptions": int(paused.sum()),
        "trial_subscriptions": int(trials.sum()),
        "expired_subscriptions": int(end_dates.le(cutoff).fillna(False).sum()),
        "new_subscriptions": int(known["subscription_start_date"].eq(cutoff).sum()),
        "cancelled_subscriptions": int(cancels.le(cutoff).fillna(False).sum()),
        "voluntary_churn_rate": None,
        "involuntary_churn_rate": None,
        "customer_churn_rate": None,
        "subscription_churn_rate": None,
        "trial_conversion_rate": None,
        "failed_payment_rate": None,
        "payment_recovery_rate": None,
        "renewal_rate": None,
        "mrr_by_currency": {},
        "arr_by_currency": {},
        "availability": {},
    }
    out["availability"]["voluntary_churn_rate"] = (
        "Unavailable without eligible cohort denominator and cancellation event history"
    )
    out["availability"]["involuntary_churn_rate"] = (
        "Unavailable without classified billing-related termination events"
    )
    out["availability"]["trial_conversion_rate"] = (
        "Unavailable unless trial outcomes and conversion events are recorded"
    )
    revenue_rows = known.copy()
    if plans is not None and "plan_id" in revenue_rows and "plan_id" in plans:
        plan_cols = [c for c in ("plan_id", "price", "currency", "billing_frequency") if c in plans]
        plan_data = (
            plans[plan_cols]
            .drop_duplicates("plan_id")
            .rename(
                columns={
                    "price": "plan_price",
                    "currency": "plan_currency",
                    "billing_frequency": "plan_billing_frequency",
                }
            )
        )
        revenue_rows = revenue_rows.merge(plan_data, on="plan_id", how="left")
        plan_price = revenue_rows.get("plan_price", pd.Series(pd.NA, index=revenue_rows.index))
        plan_currency = revenue_rows.get(
            "plan_currency", pd.Series(pd.NA, index=revenue_rows.index)
        )
        plan_frequency = revenue_rows.get(
            "plan_billing_frequency", pd.Series(pd.NA, index=revenue_rows.index)
        )
        if "amount" in revenue_rows:
            revenue_rows["amount"] = revenue_rows["amount"].fillna(plan_price)
        else:
            revenue_rows["amount"] = plan_price
        if "currency" in revenue_rows:
            revenue_rows["currency"] = revenue_rows["currency"].fillna(plan_currency)
        else:
            revenue_rows["currency"] = plan_currency
        if "billing_frequency" in revenue_rows:
            revenue_rows["billing_frequency"] = revenue_rows[
                "billing_frequency"
            ].fillna(plan_frequency)
        else:
            revenue_rows["billing_frequency"] = plan_frequency
    active_revenue = (
        ~(end_dates.le(cutoff).fillna(False) | cancels.le(cutoff).fillna(False))
        & revenue_rows["status_known_at_cutoff"]
        & revenue_rows["current_status"].isin(["active", "pending_cancellation", "reactivated"])
    )
    if {"amount", "currency", "billing_frequency"}.issubset(revenue_rows):
        recurring = revenue_rows.loc[
            active_revenue
            & revenue_rows["billing_frequency"].isin(_MONTHS)
            & revenue_rows["currency"].notna()
            & revenue_rows["amount"].notna()
        ].copy()
        recurring["mrr_value"] = [
            float(Decimal(str(amount)) * _MONTHS[str(freq)])
            for amount, freq in zip(
                recurring["amount"], recurring["billing_frequency"], strict=True
            )
        ]
        out["mrr_by_currency"] = recurring.groupby("currency")["mrr_value"].sum().to_dict()
        out["arr_by_currency"] = {
            currency: value * 12 for currency, value in out["mrr_by_currency"].items()
        }
        out["availability"]["mrr"] = (
            "Reported by currency; missing currency/frequency excluded and counted unavailable"
        )
    else:
        out["availability"]["mrr"] = "Unavailable without amount, currency, and billing_frequency"
    payment_rows = billing_events.copy() if billing_events is not None else known.copy()
    if "event_date" in payment_rows:
        payment_rows["event_date"] = _date_series(payment_rows["event_date"])
        payment_rows = payment_rows.loc[payment_rows["event_date"].le(cutoff)]
    if "payment_status" in payment_rows:
        statuses = payment_rows["payment_status"]
        denom = int(statuses.isin(["succeeded", "failed"]).sum())
        out["failed_payment_rate"] = float(statuses.eq("failed").sum() / denom) if denom else None
    else:
        out["availability"]["failed_payment_rate"] = (
            "Unavailable without billing event payment_status"
        )
    if billing_events is not None:
        recovery = calculate_payment_recovery(billing_events, as_of=cutoff)
        out["payment_recovery_rate"] = recovery["rate"]
        out["availability"]["payment_recovery_rate"] = str(recovery["status"])
    if lifecycle_events is not None and billing_events is not None:
        renewal = calculate_renewal_rate(lifecycle_events, billing_events, as_of=cutoff)
        out["renewal_rate"] = renewal["rate"]
        out["availability"]["renewal_rate"] = str(renewal["status"])
    if lifecycle_events is not None:
        conversion = calculate_trial_conversion(known, lifecycle_events, as_of=cutoff)
        out["trial_conversion_rate"] = conversion["rate"]
        out["availability"]["trial_conversion_rate"] = str(conversion["status"])
    if customer_labels is not None and not customer_labels.empty:
        out["customer_churn_rate"] = float(customer_labels["label"].mean())
        out["voluntary_churn_rate"] = float(
            customer_labels["churn_type"].eq("voluntary").sum() / len(customer_labels)
        )
        out["involuntary_churn_rate"] = float(
            customer_labels["churn_type"].eq("involuntary").sum() / len(customer_labels)
        )
        out["availability"]["customer_churn_rate"] = (
            "Computed from complete customer follow-up cohort"
        )
    if subscription_labels is not None and not subscription_labels.empty:
        out["subscription_churn_rate"] = float(subscription_labels["label"].mean())
        out["availability"]["subscription_churn_rate"] = (
            "Computed from eligible subscription-level follow-up cohort"
        )
    out["availability"]["net_revenue_retention"] = (
        "Unavailable: requires two complete customer revenue snapshots; see "
        "calculate_net_revenue_retention"
    )
    out["availability"]["cohort_retention"] = "Requires mature, complete observation_end coverage"
    return out


def assign_segments(features: pd.DataFrame) -> pd.DataFrame:
    """Stable, interpretable rule segments; thresholds are distribution-derived and exposed."""
    if "customer_id" not in features:
        raise ValueError("features must include customer_id")
    out = features.copy()
    active = out.get("active_subscriptions", pd.Series(0, index=out.index)).fillna(0)
    trials = out.get("trial_subscriptions", pd.Series(0, index=out.index)).fillna(0)
    failure = out.get("payment_failure_rate", pd.Series(pd.NA, index=out.index))
    labels = pd.Series("Inactive subscribers", index=out.index, dtype="string")
    labels.loc[active.gt(0)] = "Active subscribers"
    labels.loc[active.gt(0) & trials.gt(0)] = "Trial subscribers"
    labels.loc[active.gt(0) & pd.to_numeric(failure, errors="coerce").ge(0.2)] = "Payment attention"
    out["segment"] = labels
    out["segment_reason"] = labels.map(
        {
            "Inactive subscribers": "No subscription active at the observation cutoff",
            "Active subscribers": "At least one active subscription at the observation cutoff",
            "Trial subscribers": "At least one observed trial subscription",
            "Payment attention": "Observed payment failure share is at least 20%",
        }
    )
    return out


def validate_relationships(
    subscriptions: pd.DataFrame,
    *,
    customers: pd.DataFrame | None = None,
    plans: pd.DataFrame | None = None,
    billing_events: pd.DataFrame | None = None,
    events: pd.DataFrame | None = None,
) -> tuple[str, ...]:
    """Return referential-integrity and declared-currency findings without dropping rows."""
    findings: list[str] = []
    subscription_ids = set(
        subscriptions.get("subscription_id", pd.Series(dtype="string")).dropna().astype(str)
    )
    customer_ids = (
        set(customers.get("customer_id", pd.Series(dtype="string")).dropna().astype(str))
        if customers is not None
        else set()
    )
    plan_ids = (
        set(plans.get("plan_id", pd.Series(dtype="string")).dropna().astype(str))
        if plans is not None
        else set()
    )
    if customers is not None:
        missing = (
            set(subscriptions.get("customer_id", pd.Series(dtype="string")).dropna().astype(str))
            - customer_ids
        )
        if missing:
            findings.append(f"{len(missing)} subscription customer reference(s) do not resolve")
    if plans is not None and "plan_id" in subscriptions:
        used_plans = set(subscriptions["plan_id"].dropna().astype(str))
        missing = used_plans - plan_ids
        if missing:
            findings.append(f"{len(missing)} subscription plan reference(s) do not resolve")
    for label, frame in (("billing event", billing_events), ("subscription event", events)):
        if frame is not None:
            referenced = set(
                frame.get("subscription_id", pd.Series(dtype="string")).dropna().astype(str)
            )
            missing = referenced - subscription_ids
            if missing:
                findings.append(f"{len(missing)} {label} subscription reference(s) do not resolve")
    if billing_events is not None and "currency" in subscriptions and "currency" in billing_events:
        declared = (
            subscriptions.dropna(subset=["currency"])
            .drop_duplicates("subscription_id")
            .set_index("subscription_id")["currency"]
            .astype(str)
        )
        for row in billing_events.dropna(subset=["subscription_id", "currency"]).itertuples(
            index=False
        ):
            expected = declared.get(str(row.subscription_id))
            if expected is not None and expected != str(row.currency):
                findings.append(
                    f"Billing event currency {row.currency} differs from subscription "
                    f"{row.subscription_id} currency {expected}"
                )
                break
    return tuple(findings)
