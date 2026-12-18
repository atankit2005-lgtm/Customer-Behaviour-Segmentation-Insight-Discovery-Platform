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
    """Return UTC calendar dates for date-grain features; event order uses _event_series."""
    return pd.to_datetime(values, errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()


def _event_series(values: pd.Series) -> pd.Series:
    """Parse event instants as UTC-naive timestamps without dropping time precision."""
    return pd.to_datetime(values, errors="coerce", utc=True).dt.tz_convert(None)


def _event_cutoff(value: date | str) -> pd.Timestamp:
    """Use end-of-day for date-only cutoffs and preserve explicit cutoff times."""
    parsed = _event_series(pd.Series([value])).iloc[0]
    if isinstance(value, date) and not hasattr(value, "hour"):
        return parsed + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    if isinstance(value, str) and len(value.strip()) <= 10:
        return parsed + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    return parsed


def _events_observed_by(
    values: pd.Series,
    cutoff: pd.Timestamp,
    *,
    explicit_time_cutoff: bool,
) -> pd.Series:
    """Filter events without assigning an order to same-day date-only values."""
    parsed = _event_series(values)
    observed = parsed.le(cutoff).fillna(False)
    if explicit_time_cutoff:
        has_precision = values.map(_has_time_precision).astype(bool)
        ambiguous_same_day = parsed.dt.normalize().eq(cutoff.normalize()) & ~has_precision
        observed &= ~ambiguous_same_day
    return observed


def _has_time_precision(value: object) -> bool:
    """Whether source value establishes a time of day (date-only strings do not)."""
    if pd.isna(value):
        return False
    if isinstance(value, (pd.Timestamp,)) or hasattr(value, "hour"):
        return True
    text = str(value).strip()
    return bool("T" in text or " " in text or ":" in text or text.endswith("Z"))


def _ordered_before(
    left: object, right: object, left_raw: object, right_raw: object
) -> bool | None:
    """Return order, or None when the source precision cannot establish event order."""
    if pd.isna(left) or pd.isna(right):
        return None
    left_time = pd.Timestamp(left)
    right_time = pd.Timestamp(right)
    if left_time == right_time:
        return None
    if left_time.normalize() == right_time.normalize() and not (
        _has_time_precision(left_raw) and _has_time_precision(right_raw)
    ):
        return None
    return bool(left_time < right_time)


_PAID_RISK_STATUSES = {"active", "pending_cancellation", "reactivated"}


def _paid_risk_at_cutoff(data: pd.DataFrame, cutoff: pd.Timestamp) -> pd.Series:
    """Known paid relationships eligible for paid-subscription churn at the cutoff.

    Trials and paused subscriptions are excluded. A missing or future-observed state is
    unknown and cannot be treated as active.
    """
    observed = _event_series(
        data.get("status_observed_at", pd.Series(pd.NaT, index=data.index))
    )
    status = data.get("current_status", pd.Series("", index=data.index)).astype("string")
    status = status.str.strip().str.casefold()
    return observed.le(cutoff).fillna(False) & status.isin(_PAID_RISK_STATUSES)


def _effective_termination(
    data: pd.DataFrame, lifecycle_events: pd.DataFrame | None
) -> tuple[pd.Series, pd.Series]:
    """Resolve the earliest effective terminal evidence; requests are not terminations."""
    cancellation = _event_series(
        data.get("cancellation_date", pd.Series(pd.NaT, index=data.index))
    )
    end = _event_series(data.get("subscription_end_date", pd.Series(pd.NaT, index=data.index)))
    event_candidates: dict[str, list[tuple[pd.Timestamp, str, object]]] = {}
    if lifecycle_events is not None and not lifecycle_events.empty:
        events = lifecycle_events.copy()
        events["_raw_event_date"] = events["event_date"]
        events["event_date"] = _event_series(events["event_date"])
        events = events.loc[
            events["event_date"].notna()
            & events["event_type"].isin(["cancelled", "expired"])
        ]
        for _, row in events.iterrows():
            kind = "voluntary" if row["event_type"] == "cancelled" else "unknown"
            event_candidates.setdefault(str(row["subscription_id"]), []).append(
                (row["event_date"], kind, row["_raw_event_date"])
            )
    terminal_dates: list[pd.Timestamp | pd.NaT] = []
    terminal_kinds: list[str] = []
    for idx, row in data.iterrows():
        candidates: list[tuple[pd.Timestamp, str, object]] = []
        if pd.notna(cancellation.loc[idx]):
            candidates.append((cancellation.loc[idx], "voluntary", row.get("cancellation_date")))
        if pd.notna(end.loc[idx]):
            candidates.append((end.loc[idx], "unknown", row.get("subscription_end_date")))
        candidates.extend(event_candidates.get(str(row.get("subscription_id", "")), []))
        if not candidates:
            terminal_dates.append(pd.NaT)
            terminal_kinds.append("unknown")
            continue
        earliest = min(item[0] for item in candidates)
        earliest_candidates = [item for item in candidates if item[0] == earliest]
        kinds = {kind for _, kind, _ in earliest_candidates}
        same_day_candidates = [
            item for item in candidates if item[0].normalize() == earliest.normalize()
        ]
        date_precision_conflict = (
            len(same_day_candidates) > 1
            and len({item[0] for item in same_day_candidates}) > 1
            and any(
            not _has_time_precision(raw_value) for _, _, raw_value in same_day_candidates
            )
        )
        terminal_dates.append(earliest)
        terminal_kinds.append(
            "unknown"
            if date_precision_conflict
            else "voluntary"
            if "voluntary" in kinds
            else "unknown"
        )
    return (
        pd.Series(terminal_dates, index=data.index, dtype="datetime64[ns]"),
        pd.Series(terminal_kinds, index=data.index, dtype="string"),
    )


def _raw_terminal_value(
    row: pd.Series,
    terminal: pd.Timestamp,
    lifecycle_events: pd.DataFrame | None,
) -> object:
    """Recover the source value establishing a terminal timestamp, including its precision."""
    for column in ("cancellation_date", "subscription_end_date"):
        raw_value = row.get(column)
        if pd.notna(raw_value) and _event_series(pd.Series([raw_value])).iloc[0] == terminal:
            return raw_value
    if lifecycle_events is not None and not lifecycle_events.empty:
        linked = lifecycle_events.loc[
            lifecycle_events["subscription_id"].astype(str).eq(str(row.get("subscription_id")))
            & lifecycle_events["event_type"].isin(["cancelled", "expired"])
        ]
        for raw_value in linked["event_date"]:
            if _event_series(pd.Series([raw_value])).iloc[0] == terminal:
                return raw_value
    return pd.NaT


def _has_ambiguous_terminal_at_cutoff(
    rows: pd.DataFrame,
    cutoff: pd.Timestamp,
    lifecycle_events: pd.DataFrame | None,
) -> bool:
    """Whether date-only terminal evidence falls on an explicit timestamp cutoff day."""
    for _, row in rows.iterrows():
        for column in ("cancellation_date", "subscription_end_date"):
            raw_value = row.get(column)
            if (
                pd.notna(raw_value)
                and not _has_time_precision(raw_value)
                and _event_series(pd.Series([raw_value])).iloc[0].normalize()
                == cutoff.normalize()
            ):
                return True
        if lifecycle_events is not None and not lifecycle_events.empty:
            linked = lifecycle_events.loc[
                lifecycle_events["subscription_id"].astype(str).eq(
                    str(row.get("subscription_id"))
                )
                & lifecycle_events["event_type"].isin(["cancelled", "expired"])
            ]
            if any(
                not _has_time_precision(value)
                and _event_series(pd.Series([value])).iloc[0].normalize()
                == cutoff.normalize()
                for value in linked["event_date"]
            ):
                return True
    return False


def _invoice_recovery_ids(
    subscriptions: pd.DataFrame,
    terminal_dates: pd.Series,
    billing_events: pd.DataFrame | None,
    *,
    grace_days: int,
    recovery_window_days: int,
    lifecycle_events: pd.DataFrame | None = None,
) -> set[str]:
    """Return subscriptions whose linked termination invoice ends grace in paid state.

    Attempts are grouped by subscription and invoice. The latest reliably ordered attempt
    within grace determines invoice state: later failures revoke an earlier success, and a
    later in-window success can resolve that failure. Same-day date-only ordering is unknown.
    """
    if (
        billing_events is None
        or billing_events.empty
        or "invoice_id" not in billing_events
        or "termination_invoice_id" not in subscriptions
    ):
        return set()
    required = {"subscription_id", "invoice_id", "event_date", "payment_status"}
    if not required.issubset(billing_events):
        return set()
    bills = billing_events.copy()
    bills["_raw_event_date"] = bills["event_date"]
    bills["event_date"] = _event_series(bills["event_date"])
    recovered: set[str] = set()
    for idx, row in subscriptions.iterrows():
        terminal = terminal_dates.loc[idx]
        invoice_id = row.get("termination_invoice_id")
        if pd.isna(terminal) or pd.isna(invoice_id) or not str(invoice_id).strip():
            continue
        invoice = bills.loc[
            bills["subscription_id"].astype(str).eq(str(row["subscription_id"]))
            & bills["invoice_id"].astype(str).eq(str(invoice_id))
        ]
        invoice = invoice.loc[
            invoice["event_date"].le(terminal + pd.Timedelta(days=grace_days))
        ].sort_values("event_date", kind="stable")
        prior = invoice.loc[invoice["event_date"].le(terminal)]
        failures = prior.loc[prior["payment_status"].eq("failed")]
        if failures.empty:
            continue
        raw_terminal = _raw_terminal_value(row, terminal, lifecycle_events)
        same_day_attempts = invoice.loc[
            invoice["event_date"].dt.normalize().eq(terminal.normalize())
        ]
        if (
            not _has_time_precision(raw_terminal)
            and not same_day_attempts.empty
        ):
            continue
        # An invoice association is evidence only if at least one failed attempt exists
        # by effective termination. Evaluate its subsequent status as one ordered stream.
        final_status: str | None = "failed"
        latest_failure = failures["event_date"].max()
        previous_time: pd.Timestamp | None = None
        previous_raw: object = None
        ambiguous = False
        for _, attempt in invoice.iterrows():
            if previous_time is not None:
                order = _ordered_before(
                    previous_time, attempt["event_date"], previous_raw, attempt["_raw_event_date"]
                )
                if order is not True:
                    ambiguous = True
                    break
            if attempt["event_date"] >= terminal:
                if attempt["payment_status"] == "failed":
                    if attempt["event_date"] <= latest_failure + pd.Timedelta(
                        days=recovery_window_days
                    ):
                        latest_failure = attempt["event_date"]
                        final_status = "failed"
                elif attempt["payment_status"] == "succeeded":
                    if (
                        attempt["event_date"] > latest_failure
                        and attempt["event_date"]
                        <= latest_failure + pd.Timedelta(days=recovery_window_days)
                    ):
                        final_status = "succeeded"
            previous_time = attempt["event_date"]
            previous_raw = attempt["_raw_event_date"]
        if final_status == "succeeded" and not ambiguous:
            recovered.add(str(row["subscription_id"]))
    return recovered


def _termination_attribution(
    data: pd.DataFrame,
    terminal_dates: pd.Series,
    terminal_kinds: pd.Series,
    billing_events: pd.DataFrame | None,
    *,
    recovery_window_days: int,
    lifecycle_events: pd.DataFrame | None = None,
) -> pd.Series:
    """Attribute only explicit cancellations or explicit/linked payment failures."""
    result = terminal_kinds.copy().astype("string")
    reasons = data.get("termination_reason", pd.Series("", index=data.index))
    explicit_failure = reasons.astype("string").str.strip().str.casefold().eq("payment_failure")
    result.loc[explicit_failure & terminal_dates.notna() & result.ne("voluntary")] = "involuntary"
    if (
        billing_events is None
        or billing_events.empty
        or "termination_invoice_id" not in data
        or not {"subscription_id", "invoice_id", "event_date", "payment_status"}.issubset(
            billing_events
        )
    ):
        return result
    bills = billing_events.copy()
    bills["_raw_event_date"] = bills["event_date"]
    bills["event_date"] = _event_series(bills["event_date"])
    for idx, row in data.iterrows():
        if result.loc[idx] == "voluntary" or pd.isna(terminal_dates.loc[idx]):
            continue
        invoice_id = row.get("termination_invoice_id")
        if pd.isna(invoice_id):
            continue
        matched = bills.loc[
            bills["subscription_id"].astype(str).eq(str(row["subscription_id"]))
            & bills["invoice_id"].astype(str).eq(str(invoice_id))
        ]
        term_time = terminal_dates.loc[idx]
        # A date-only terminal event does not establish whether a same-day payment
        # preceded it. Such rows cannot support billing-based attribution.
        raw_terminal = _raw_terminal_value(row, term_time, lifecycle_events)
        if pd.isna(raw_terminal):
            continue
        attempts = matched.loc[matched["event_date"].le(term_time)].sort_values(
            "event_date", kind="stable"
        )
        attempts = attempts.loc[
            attempts["event_date"].ge(term_time - pd.Timedelta(days=recovery_window_days))
        ]
        same_day = attempts.loc[attempts["event_date"].dt.normalize().eq(term_time.normalize())]
        if not _has_time_precision(raw_terminal) and not same_day.empty:
            continue
        terminal_order_ambiguous = any(
            _ordered_before(
                attempt["event_date"], term_time,
                attempt["_raw_event_date"], raw_terminal,
            ) is not True
            for _, attempt in same_day.iterrows()
        )
        pairs = list(attempts.iterrows())
        ambiguous = any(
            _ordered_before(
                left[1]["event_date"], right[1]["event_date"],
                left[1]["_raw_event_date"], right[1]["_raw_event_date"]
            ) is not True
            for left, right in zip(pairs, pairs[1:], strict=False)
        )
        if (
            not ambiguous
            and not terminal_order_ambiguous
            and not attempts.empty
            and attempts.iloc[-1]["payment_status"] == "failed"
        ):
            result.loc[idx] = "involuntary"
    return result


def _linked_recovery_by_subscription(
    billing_events: pd.DataFrame,
    *,
    as_of: date | str,
    recovery_window_days: int,
) -> tuple[dict[str, float], int, int, dict[str, int]]:
    """Latest linked invoice-attempt outcomes, with missing/ambiguous attempts unknown.

    Each matured failure is evaluated against the latest reliably ordered attempt for its
    invoice within the recovery window. Thus a later failure revokes an earlier success;
    a subsequent in-window success resolves the invoice again.
    """
    core = {"subscription_id", "event_date", "payment_status"}
    if not core.issubset(billing_events):
        return {}, 0, int(
            billing_events.get("payment_status", pd.Series(dtype="string")).eq("failed").sum()
        ), {}
    cutoff = _event_cutoff(as_of)
    bills = billing_events.copy()
    bills["_raw_event_date"] = bills["event_date"]
    bills["event_date"] = _event_series(bills["event_date"])
    bills = bills.loc[bills["event_date"].le(cutoff)]
    failures = bills.loc[bills["payment_status"].eq("failed")].copy()
    matured = failures.loc[
        failures["event_date"] + pd.Timedelta(days=recovery_window_days) <= cutoff
    ]
    if "invoice_id" not in bills:
        return {}, 0, len(matured), matured.groupby("subscription_id").size().astype(int).to_dict()
    linked = matured.loc[
        matured["invoice_id"].notna()
        & matured["invoice_id"].astype("string").str.strip().ne("")
    ]
    unknown = matured.loc[~matured.index.isin(linked.index)]
    unknown_by_sub = unknown.groupby("subscription_id").size().astype(int).to_dict()
    counts: dict[str, list[int]] = {}
    for _, failure in linked.iterrows():
        key = str(failure["subscription_id"])
        counts.setdefault(key, [0, 0])
        counts[key][1] += 1
        attempts = bills.loc[
            bills["subscription_id"].astype(str).eq(key)
            & bills["invoice_id"].astype("string").eq(str(failure["invoice_id"]))
            & bills["event_date"].ge(failure["event_date"])
            & bills["event_date"].le(
                failure["event_date"] + pd.Timedelta(days=recovery_window_days)
            )
        ].sort_values("event_date", kind="stable")
        attempt_rows = list(attempts.iterrows())
        is_ambiguous = any(
            _ordered_before(
                left[1]["event_date"], right[1]["event_date"],
                left[1]["_raw_event_date"], right[1]["_raw_event_date"]
            ) is not True
            for left, right in zip(attempt_rows, attempt_rows[1:], strict=False)
        )
        if is_ambiguous:
            unknown_by_sub[key] = unknown_by_sub.get(key, 0) + 1
            counts[key][1] -= 1
            continue
        latest_status = attempts.iloc[-1]["payment_status"] if not attempts.empty else None
        counts[key][0] += int(latest_status == "succeeded")
    rates = {
        key: recovered / attempts
        for key, (recovered, attempts) in counts.items()
        if attempts and not unknown_by_sub.get(key)
    }
    return rates, len(linked), len(unknown), unknown_by_sub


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
    cutoff = _event_cutoff(as_of)
    frame = subscriptions.copy()
    frame["subscription_start_date"] = _date_series(frame["subscription_start_date"])
    frame = frame.loc[
        frame["subscription_start_date"].notna() & frame["subscription_start_date"].le(cutoff)
    ].copy()
    frame["tenure_days"] = (cutoff - frame["subscription_start_date"]).dt.days
    frame["cancellation_date"] = _event_series(
        frame.get("cancellation_date", pd.Series(pd.NaT, index=frame.index))
    )
    frame["subscription_end_date"] = _event_series(
        frame.get("subscription_end_date", pd.Series(pd.NaT, index=frame.index))
    )
    status_observed = _event_series(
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
        bill["event_date"] = _event_series(bill["event_date"])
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
        event_mask = _events_observed_by(
            ev["event_date"],
            cutoff,
            explicit_time_cutoff=_has_time_precision(as_of),
        )
        ev["event_date"] = _event_series(ev["event_date"])
        ev = ev.loc[event_mask].merge(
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
    lifecycle_events: pd.DataFrame | None = None,
    recovery_window_days: int = 30,
) -> pd.DataFrame:
    """Label known paid subscriptions against effective terminal evidence.

    Only active, pending-cancellation or reactivated states observed by cutoff are at risk.
    Trials, paused, cancelled, expired and unknown/future-observed states are not in this paid
    churn cohort. Cancellation requests are not effective termination evidence.
    """
    if prediction_days <= 0 or grace_days < 0 or recovery_window_days < 0:
        raise ValueError(
            "prediction_days must be positive; grace and recovery windows non-negative"
        )
    cutoff = _event_cutoff(observation_cutoff)
    end = cutoff + pd.Timedelta(days=prediction_days)
    data = subscriptions.copy()
    start = _date_series(data["subscription_start_date"])
    terminal, terminal_kind = _effective_termination(data, lifecycle_events)
    eligible = (
        start.le(cutoff)
        & _paid_risk_at_cutoff(data, cutoff)
        & (terminal.isna() | terminal.gt(cutoff))
    )
    # The input needs source coverage through the end; caller asserts this by passing
    # observation_end. Without it, outcome absence cannot be distinguished from censoring.
    observed_until = pd.to_datetime(
        data.get("observation_end", pd.Series(pd.NaT, index=data.index)), errors="coerce"
    ).dt.normalize()
    eligible &= observed_until.ge(end.normalize() + pd.Timedelta(days=grace_days))
    ended_in_window = terminal.gt(cutoff) & terminal.le(end) & terminal.notna()
    data["label"] = ended_in_window.astype("int8")
    data["churn_type"] = "none"
    data["effective_termination_date"] = terminal
    attribution = _termination_attribution(
        data,
        terminal,
        terminal_kind,
        billing_events,
        recovery_window_days=recovery_window_days,
        lifecycle_events=lifecycle_events,
    )
    data.loc[ended_in_window, "churn_type"] = attribution.loc[ended_in_window]
    if "recovered_date" in data:
        recovered = _date_series(data["recovered_date"])
        recovered_label = (
            ended_in_window
            & recovered.notna()
            & recovered.ge(terminal)
            & recovered.le(terminal + pd.Timedelta(days=grace_days))
        )
        data.loc[recovered_label, "label"] = 0
        data.loc[recovered_label, "churn_type"] = "recovered"
    billing_recovered = _invoice_recovery_ids(
        data,
        terminal,
        billing_events,
        grace_days=grace_days,
        recovery_window_days=recovery_window_days,
        lifecycle_events=lifecycle_events,
    )
    recovered_label = ended_in_window & data["subscription_id"].astype(str).isin(billing_recovered)
    data.loc[recovered_label, "label"] = 0
    data.loc[recovered_label, "churn_type"] = "recovered"
    if lifecycle_events is not None and not lifecycle_events.empty:
        reactivated = lifecycle_events.copy()
        reactivated["event_date"] = _event_series(reactivated["event_date"])
        reactivated = reactivated.loc[
            reactivated["event_type"].eq("reactivated")
            & reactivated["event_date"].gt(cutoff)
            & reactivated["event_date"].le(end)
        ]
        reactivated_ids = set(reactivated["subscription_id"].astype(str))
        reactivated_label = ended_in_window & data["subscription_id"].astype(str).isin(
            reactivated_ids
        )
        data.loc[reactivated_label, "label"] = 0
        data.loc[reactivated_label, "churn_type"] = "reactivated"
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
    recovery_window_days: int = 30,
) -> pd.DataFrame:
    """Label paid-customer churn across known eligible subscriptions.

    Only paid-risk statuses observed by cutoff are in the denominator. Trial/paused states are
    excluded; an unresolved state for an existing, non-terminated subscription censors the
    customer's label rather than assuming active or inactive.
    """
    if prediction_days <= 0 or grace_days < 0 or recovery_window_days < 0:
        raise ValueError(
            "prediction_days must be positive; grace and recovery windows non-negative"
        )
    required = {"customer_id", "subscription_id", "subscription_start_date"}
    if not required.issubset(subscriptions):
        raise ValueError(
            f"Missing churn fields: {', '.join(sorted(required - set(subscriptions)))}"
        )
    cutoff = _event_cutoff(observation_cutoff)
    explicit_time_cutoff = _has_time_precision(observation_cutoff)
    horizon_end = cutoff + pd.Timedelta(days=prediction_days)
    data = subscriptions.copy()
    data["subscription_start_date"] = _date_series(data["subscription_start_date"])
    terminal, terminal_kind = _effective_termination(data, lifecycle_events)
    data["effective_end"] = terminal
    data["observation_end"] = _date_series(
        data.get("observation_end", pd.Series(pd.NaT, index=data.index))
    )
    data["status_observed_at"] = _event_series(
        data.get("status_observed_at", pd.Series(pd.NaT, index=data.index))
    )
    if lifecycle_events is None:
        reactivated_customers: set[str] = set()
    else:
        ev = lifecycle_events.copy()
        ev["event_date"] = _event_series(ev["event_date"])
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
        if explicit_time_cutoff and _has_ambiguous_terminal_at_cutoff(
            relevant, cutoff, lifecycle_events
        ):
            continue
        existed_at_cutoff = relevant["subscription_start_date"].le(cutoff)
        status_known = relevant["status_observed_at"].le(cutoff).fillna(False)
        already_ended = relevant["effective_end"].le(cutoff).fillna(False)
        unresolved = existed_at_cutoff & ~status_known & ~already_ended
        if unresolved.any():
            continue
        paid_risk = _paid_risk_at_cutoff(relevant, cutoff)
        at_risk = relevant.loc[
            existed_at_cutoff
            & paid_risk
            & (relevant["effective_end"].isna() | relevant["effective_end"].gt(cutoff))
        ]
        if at_risk.empty:
            continue
        coverage_rows = relevant.loc[
            relevant["subscription_start_date"].gt(cutoff)
            | relevant["subscription_id"].isin(at_risk["subscription_id"])
        ]
        coverage = coverage_rows["observation_end"]
        if coverage.isna().any() or coverage.min() < (
            horizon_end.normalize() + pd.Timedelta(days=grace_days)
        ):
            continue
        end_dates = at_risk["effective_end"]
        all_ended = end_dates.notna().all() & end_dates.le(horizon_end).all()
        new_subscriptions = relevant.loc[relevant["subscription_start_date"].gt(cutoff)]
        endpoint_status = new_subscriptions.get(
            "current_status", pd.Series("", index=new_subscriptions.index)
        ).astype("string").str.strip().str.casefold()
        endpoint_observed = new_subscriptions["status_observed_at"].le(horizon_end).fillna(False)
        new_terminal = new_subscriptions["effective_end"].le(horizon_end).fillna(False)
        new_retained_paid = bool(
            (endpoint_observed & ~new_terminal & endpoint_status.isin(_PAID_RISK_STATUSES)).any()
        )
        # A new relationship whose status is not observed by the endpoint and has no
        # terminal evidence could be paid; censor instead of treating it as retention.
        unresolved_new = bool(
            ((~endpoint_observed) & ~new_terminal).any()
        )
        endpoint_paid_existing = bool(
            (
                (relevant["effective_end"].isna() | relevant["effective_end"].gt(horizon_end))
                & relevant["status_observed_at"].le(horizon_end).fillna(False)
                & relevant.get("current_status", pd.Series("", index=relevant.index))
                .astype("string").str.strip().str.casefold().isin(_PAID_RISK_STATUSES)
            ).any()
        )
        if unresolved_new:
            continue
        retained_paid_at_endpoint = new_retained_paid or endpoint_paid_existing
        recovered = False
        if "recovered_date" in at_risk:
            recovered_dates = _date_series(at_risk["recovered_date"])
            recovered = bool(
                (
                    recovered_dates.notna()
                    & recovered_dates.ge(end_dates)
                    & recovered_dates.le(end_dates + pd.Timedelta(days=grace_days))
                ).any()
            )
        recovered_ids = _invoice_recovery_ids(
            at_risk,
            end_dates,
            billing_events,
            grace_days=grace_days,
            recovery_window_days=recovery_window_days,
            lifecycle_events=lifecycle_events,
        )
        recovered = recovered or bool(
            at_risk["subscription_id"].astype(str).isin(recovered_ids).any()
        )
        churned = bool(
            all_ended
            and not retained_paid_at_endpoint
            and not recovered
            and str(customer_id) not in reactivated_customers
        )
        if churned:
            attribution = _termination_attribution(
                at_risk,
                end_dates,
                terminal_kind.loc[at_risk.index],
                billing_events,
                recovery_window_days=recovery_window_days,
                lifecycle_events=lifecycle_events,
            )
            kinds = set(attribution)
            if kinds == {"voluntary"}:
                churn_type = "voluntary"
            elif kinds == {"involuntary"}:
                churn_type = "involuntary"
            elif kinds == {"voluntary", "involuntary"}:
                churn_type = "mixed_termination"
            else:
                churn_type = "unknown_termination"
        elif recovered:
            churn_type = "recovered"
        elif str(customer_id) in reactivated_customers:
            churn_type = "reactivated"
        elif new_retained_paid:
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
    cutoff = _event_cutoff(as_of)
    data = subscriptions.copy()
    data["subscription_start_date"] = _date_series(data["subscription_start_date"])
    data = data.loc[data["subscription_start_date"].le(cutoff)].copy()
    data["tenure_days"] = (cutoff - data["subscription_start_date"]).dt.days
    data["cancellation_date"] = _event_series(
        data.get("cancellation_date", pd.Series(pd.NaT, index=data.index))
    )
    data["subscription_end_date"] = _event_series(
        data.get("subscription_end_date", pd.Series(pd.NaT, index=data.index))
    )
    data["cancellation_requested_date"] = _date_series(
        data.get("cancellation_requested_date", pd.Series(pd.NaT, index=data.index))
    )
    status_at = _event_series(data.get("status_observed_at", pd.Series(pd.NaT, index=data.index)))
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
        ev["event_date"] = _event_series(ev["event_date"])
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
        raw_next_date = data["next_renewal_date"]
        next_day = _date_series(raw_next_date)
        if not _has_time_precision(as_of):
            cutoff_day = _date_series(pd.Series([as_of])).iloc[0]
            days_until = (next_day - cutoff_day).dt.days
            upcoming = next_day.ge(cutoff_day)
        else:
            next_instant = _event_series(raw_next_date)
            next_has_time = raw_next_date.map(_has_time_precision).astype(bool)
            calendar_days = (next_day - cutoff.normalize()).dt.days
            instant_days = (next_instant - cutoff).dt.days
            days_until = instant_days.where(next_has_time, calendar_days)
            upcoming = (next_instant.ge(cutoff) & next_has_time) | (
                next_day.gt(cutoff.normalize()) & ~next_has_time
            )
        data["days_until_next_renewal"] = days_until.where(upcoming & state_known)
    else:
        data["days_until_next_renewal"] = pd.NA
    for status in ("succeeded", "failed"):
        data[f"{status}_payment_count"] = 0
    data["payment_failure_rate"] = pd.NA
    data["payment_recovery_rate"] = pd.NA
    data["unknown_matured_failed_attempt_count"] = 0
    data["payment_recovery_partial_coverage"] = False
    if billing_events is not None and not billing_events.empty:
        bill = billing_events.copy()
        bill["event_date"] = _event_series(bill["event_date"])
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
        recovery, _, _, unknown_by_sub = _linked_recovery_by_subscription(
            billing_events, as_of=cutoff, recovery_window_days=recovery_window_days
        )
        data["payment_recovery_rate"] = data["subscription_id"].astype(str).map(recovery)
        data["unknown_matured_failed_attempt_count"] = (
            data["subscription_id"].astype(str).map(unknown_by_sub).fillna(0).astype(int)
        )
        data["payment_recovery_partial_coverage"] = data[
            "unknown_matured_failed_attempt_count"
        ].gt(0)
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
    """Share of matured failed invoice attempts followed by a linked successful payment.

    Invoice linkage is required. Subscription-level temporal proximity alone cannot distinguish
    recovery from an unrelated later renewal, so unlinked failures are reported as unknown.
    """
    if recovery_window_days < 0:
        raise ValueError("recovery_window_days must be non-negative")
    core = {"subscription_id", "event_date", "payment_status"}
    if not core.issubset(billing_events):
        return {
            "rate": None,
            "failed_events": 0,
            "recovered_events": 0,
            "unknown_failed_events": 0,
            "status": "unavailable: incomplete billing event fields",
        }
    _, _, unknown_count, _ = _linked_recovery_by_subscription(
        billing_events, as_of=as_of, recovery_window_days=recovery_window_days
    )
    if "invoice_id" not in billing_events:
        return {
            "rate": None,
            "failed_events": 0,
            "recovered_events": 0,
            "unknown_failed_events": unknown_count,
            "status": "unavailable: invoice linkage is required to establish recovery",
        }
    # Rates are per subscription; recoveries and denominators are recomputed from known invoice
    # pairs here so the returned event counts remain exact integers.
    cutoff = _event_cutoff(as_of)
    bills = billing_events.copy()
    bills["_raw_event_date"] = bills["event_date"]
    bills["event_date"] = _event_series(bills["event_date"])
    bills = bills.loc[bills["event_date"].le(cutoff)]
    failures = bills.loc[
        bills["payment_status"].eq("failed")
        & bills["invoice_id"].notna()
        & bills["invoice_id"].astype("string").str.strip().ne("")
        & (bills["event_date"] + pd.Timedelta(days=recovery_window_days) <= cutoff)
    ]
    recovered = 0
    ambiguous_count = 0
    known_failure_count = 0
    for failure in failures.itertuples(index=False):
        attempts = bills.loc[
            bills["subscription_id"].astype(str).eq(str(failure.subscription_id))
            & bills["invoice_id"].astype("string").eq(str(failure.invoice_id))
            & bills["event_date"].ge(failure.event_date)
            & bills["event_date"].le(
                failure.event_date + pd.Timedelta(days=recovery_window_days)
            )
        ].sort_values("event_date", kind="stable")
        rows = list(attempts.iterrows())
        ambiguous = any(
            _ordered_before(
                left[1]["event_date"], right[1]["event_date"],
                left[1]["_raw_event_date"], right[1]["_raw_event_date"]
            ) is not True
            for left, right in zip(rows, rows[1:], strict=False)
        )
        same_day_rows = attempts.loc[
            attempts["event_date"].dt.normalize().eq(failure.event_date.normalize())
        ]
        if len(same_day_rows) > 1 and not all(
            _has_time_precision(value) for value in same_day_rows["_raw_event_date"]
        ):
            ambiguous = True
        if ambiguous:
            ambiguous_count += 1
        else:
            known_failure_count += 1
        if not ambiguous and not attempts.empty:
            recovered += int(attempts.iloc[-1]["payment_status"] == "succeeded")
    denominator = known_failure_count
    return {
        "rate": recovered / denominator if denominator else None,
        "failed_events": denominator,
        "recovered_events": recovered,
        "unknown_failed_events": unknown_count + ambiguous_count,
        "status": (
            "computed with unlinked failures unavailable"
            if denominator and (unknown_count or ambiguous_count)
            else "computed"
            if denominator
            else "unavailable: no matured invoice-linked failed payment cohort"
            if not (unknown_count or ambiguous_count)
            else "unavailable: matured attempts have unknown ordering or invoice linkage"
        ),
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
