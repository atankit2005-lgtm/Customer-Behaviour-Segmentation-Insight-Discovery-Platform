from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.preprocessing.transactions import require_timezone_naive_dates

NUMERIC_FEATURE_COLUMNS: Final[tuple[str, ...]] = (
    "recency_days",
    "frequency",
    "monetary",
    "total_quantity",
    "active_days",
    "avg_order_value",
    "avg_items_per_invoice",
    "unique_products",
    "purchase_span_days",
)

STRICTLY_POSITIVE_FEATURE_COLUMNS: Final[tuple[str, ...]] = tuple(
    feature
    for feature in NUMERIC_FEATURE_COLUMNS
    if feature not in ("recency_days", "purchase_span_days")
)

CUSTOMER_FEATURE_COLUMNS: Final[tuple[str, ...]] = (
    "customer_id",
    *NUMERIC_FEATURE_COLUMNS,
    "tenure_days",
    "return_rate",
    "lifecycle_stage",
    "country",
)

LIFECYCLE_STAGES: Final[tuple[str, ...]] = ("New", "Active", "Lapsing", "Dormant")
NEW_CUSTOMER_MAX_TENURE_DAYS: Final[int] = 90
ACTIVE_MAX_RECENCY_DAYS: Final[int] = 90
LAPSING_MAX_RECENCY_DAYS: Final[int] = 180
RETURN_COLUMNS: Final[tuple[str, ...]] = ("customer_id", "invoice_date", "quantity")


def build_customer_features(
    transactions: pd.DataFrame,
    as_of: str | pd.Timestamp | None = None,
    *,
    returns: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Aggregate eligible purchases into one leakage-safe feature row per customer.

    ``as_of`` is an exclusive cutoff: only purchases and returns invoiced strictly before
    it contribute. When omitted, the cutoff is one day after the latest purchase or usable
    return record.

    Recency and tenure are whole calendar-day counts between the normalized cutoff date and
    the normalized first/last purchase date, not elapsed fractional timestamp days. A
    purchase made earlier on the cutoff's calendar day therefore has ``recency_days == 0``,
    while a purchase or return at or after the exact cutoff timestamp is excluded from every
    feature. ``return_rate`` is the returned unit share capped at 1.0 and is 0.0 when no
    return records are supplied or no units were returned. Customers without an eligible
    pre-cutoff purchase get no artificial row.

    Invoice timestamps must be timezone-naive on both sides of the cutoff; timezone-aware
    purchase or return dates are rejected instead of being silently stripped.
    """
    _validate_input(transactions)

    working = transactions.loc[:, list(TRANSACTION_COLUMNS)].copy(deep=True)
    working["invoice_date"] = pd.to_datetime(working["invoice_date"], errors="coerce")
    working["quantity"] = pd.to_numeric(working["quantity"], errors="coerce")
    working["unit_price"] = pd.to_numeric(working["unit_price"], errors="coerce")
    _validate_stage3_values(working)
    require_timezone_naive_dates(working["invoice_date"], "Purchase invoice dates")

    return_records = _validated_return_records(returns)
    cutoff = _resolve_cutoff(as_of, working, return_records)

    working = working.loc[working["invoice_date"].lt(cutoff)].copy(deep=True)
    if working.empty:
        raise ValueError("as_of must be later than at least one eligible purchase")

    working["line_value"] = working["quantity"] * working["unit_price"]
    working["purchase_date"] = working["invoice_date"].dt.normalize()

    grouped = working.groupby("customer_id", sort=True)
    features = grouped.agg(
        latest_invoice_date=("invoice_date", "max"),
        first_invoice_date=("invoice_date", "min"),
        frequency=("invoice_no", "nunique"),
        monetary=("line_value", "sum"),
        total_quantity=("quantity", "sum"),
        active_days=("purchase_date", "nunique"),
        unique_products=("stock_code", "nunique"),
    )

    cutoff_date = cutoff.normalize()
    features["recency_days"] = (
        cutoff_date - features["latest_invoice_date"].dt.normalize()
    ).dt.days
    features["tenure_days"] = (
        cutoff_date - features["first_invoice_date"].dt.normalize()
    ).dt.days
    features["avg_order_value"] = features["monetary"] / features["frequency"]
    features["avg_items_per_invoice"] = features["total_quantity"] / features["frequency"]
    features["purchase_span_days"] = (
        features["latest_invoice_date"] - features["first_invoice_date"]
    ).dt.days
    features["country"] = _primary_country(working)
    returned_units = _returned_units(return_records, cutoff, features.index)
    purchased_units = features["total_quantity"].to_numpy(dtype=float)
    rates = np.divide(
        returned_units.to_numpy(dtype=float),
        purchased_units,
        out=np.zeros_like(purchased_units),
        where=purchased_units > 0,
    )
    features["return_rate"] = np.minimum(rates, 1.0)
    features["lifecycle_stage"] = _lifecycle_stage(
        features["tenure_days"], features["recency_days"]
    )

    result = features.reset_index().loc[:, list(CUSTOMER_FEATURE_COLUMNS)]
    _validate_output(result)
    return result


def _resolve_cutoff(
    as_of: str | pd.Timestamp | None,
    purchases: pd.DataFrame,
    return_records: pd.DataFrame | None,
) -> pd.Timestamp:
    if as_of is None:
        latest = purchases["invoice_date"].max()
        if return_records is not None and not return_records.empty:
            latest = max(latest, return_records["invoice_date"].max())
        return latest + pd.Timedelta(days=1)

    try:
        cutoff = pd.Timestamp(as_of)
    except (TypeError, ValueError) as error:
        raise ValueError("as_of must be a valid timestamp") from error
    if pd.isna(cutoff):
        raise ValueError("as_of must be a valid timestamp")
    if cutoff.tz is not None:
        raise ValueError("as_of must be timezone-naive")
    return cutoff


def _validated_return_records(returns: pd.DataFrame | None) -> pd.DataFrame | None:
    if returns is None:
        return None
    missing = [column for column in RETURN_COLUMNS if column not in returns.columns]
    if missing:
        raise ValueError(f"Return data is missing required column(s): {missing}")

    records = returns.loc[:, list(RETURN_COLUMNS)].copy(deep=True)
    records["invoice_date"] = pd.to_datetime(records["invoice_date"], errors="coerce")
    records["quantity"] = pd.to_numeric(records["quantity"], errors="coerce")
    require_timezone_naive_dates(records["invoice_date"], "Return invoice dates")
    usable = (
        records["customer_id"].notna()
        & records["invoice_date"].notna()
        & records["quantity"].notna()
        & np.isfinite(records["quantity"])
    )
    return records.loc[usable].reset_index(drop=True)


def _returned_units(
    return_records: pd.DataFrame | None,
    cutoff: pd.Timestamp,
    customer_ids: pd.Index,
) -> pd.Series:
    empty = pd.Series(0.0, index=customer_ids, dtype=float)
    if return_records is None or return_records.empty:
        return empty
    within_cutoff = return_records.loc[return_records["invoice_date"].lt(cutoff)]
    if within_cutoff.empty:
        return empty
    returned_units = (
        within_cutoff.assign(units=within_cutoff["quantity"].abs())
        .groupby("customer_id", sort=False)["units"]
        .sum()
    )
    return returned_units.reindex(customer_ids).fillna(0.0).astype(float)


def _lifecycle_stage(tenure: pd.Series, recency: pd.Series) -> pd.Series:
    stages = np.select(
        [
            tenure.le(NEW_CUSTOMER_MAX_TENURE_DAYS),
            recency.le(ACTIVE_MAX_RECENCY_DAYS),
            recency.le(LAPSING_MAX_RECENCY_DAYS),
        ],
        ["New", "Active", "Lapsing"],
        default="Dormant",
    )
    return pd.Series(stages, index=tenure.index)


def _primary_country(transactions: pd.DataFrame) -> pd.Series:
    counts = (
        transactions.groupby(["customer_id", "country"], sort=False)
        .size()
        .rename("transaction_count")
        .reset_index()
    )
    ranked = counts.sort_values(
        ["transaction_count", "country"], ascending=[False, True], kind="stable"
    )
    return ranked.drop_duplicates("customer_id").set_index("customer_id")["country"]


def _validate_input(transactions: pd.DataFrame) -> None:
    missing = [column for column in TRANSACTION_COLUMNS if column not in transactions.columns]
    if missing:
        raise ValueError(f"Transaction data is missing required column(s): {missing}")
    if transactions.empty:
        raise ValueError("Transaction data must contain at least one eligible transaction")


def _validate_stage3_values(transactions: pd.DataFrame) -> None:
    if transactions["customer_id"].isna().any():
        raise ValueError("Stage 3 transactions must not contain missing customer IDs")
    if transactions["invoice_date"].isna().any():
        raise ValueError("Stage 3 transactions must contain valid invoice dates")

    for column in ("invoice_no", "stock_code", "country"):
        if transactions[column].isna().any():
            raise ValueError(f"Stage 3 transactions must not contain missing {column} values")

    for column in ("quantity", "unit_price"):
        values = transactions[column]
        if (~np.isfinite(values) | values.le(0)).any():
            raise ValueError(f"Stage 3 transactions must contain positive finite {column} values")


def _validate_output(features: pd.DataFrame) -> None:
    numeric = features.loc[:, list(NUMERIC_FEATURE_COLUMNS)].to_numpy(dtype=float)
    if not np.isfinite(numeric).all():
        raise ValueError("Calculated customer features contain non-finite values")

    if features["recency_days"].lt(0).any():
        raise ValueError("Calculated recency days must be non-negative")

    positive = features.loc[:, list(STRICTLY_POSITIVE_FEATURE_COLUMNS)]
    if positive.le(0).any().any() or features["purchase_span_days"].lt(0).any():
        raise ValueError("Calculated customer features violate their value constraints")

    tenure = features["tenure_days"].to_numpy(dtype=float)
    if not np.isfinite(tenure).all() or (tenure < 0).any():
        raise ValueError("Calculated tenure days must be finite and non-negative")
    return_rate = features["return_rate"].to_numpy(dtype=float)
    if not np.isfinite(return_rate).all() or not ((return_rate >= 0) & (return_rate <= 1)).all():
        raise ValueError("Calculated return rates must be finite and between 0 and 1")
    if not features["lifecycle_stage"].isin(LIFECYCLE_STAGES).all():
        raise ValueError("Calculated lifecycle stages must use the documented labels")

    if features["customer_id"].isna().any() or features["customer_id"].duplicated().any():
        raise ValueError("Calculated customer features require unique customer IDs")
    if features["country"].isna().any():
        raise ValueError("Calculated customer features require a country for every customer")
