from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

from cbsi.eda.statistics import descriptive_table
from cbsi.features.customer import (
    CUSTOMER_FEATURE_COLUMNS,
    LIFECYCLE_STAGES,
    NUMERIC_FEATURE_COLUMNS,
)

EDA_CUSTOMER_STAT_COLUMNS: Final[tuple[str, ...]] = (
    *NUMERIC_FEATURE_COLUMNS,
    "tenure_days",
    "return_rate",
)
REPEAT_COLUMNS: Final[tuple[str, ...]] = (
    "customer_type",
    "customer_count",
    "share",
    "average_orders",
    "monetary_mean",
)
LIFECYCLE_COLUMNS: Final[tuple[str, ...]] = (
    "lifecycle_stage",
    "customer_count",
    "share",
    "monetary_mean",
    "return_rate_mean",
)
RETURN_STATUS_COLUMNS: Final[tuple[str, ...]] = (
    "return_status",
    "customer_count",
    "share",
    "return_rate_mean",
    "monetary_mean",
)


def descriptive_features(features: pd.DataFrame) -> pd.DataFrame:
    """Summarize customer-level behavior, including IQR outlier counts, without filtering."""
    _require_customer_columns(features)
    return descriptive_table(features, EDA_CUSTOMER_STAT_COLUMNS)


def repeat_breakdown(features: pd.DataFrame) -> pd.DataFrame:
    """Split customers by distinct eligible invoice count (1 = one-time, >1 = repeat)."""
    _require_customer_columns(features)
    customer_type = np.where(
        features["frequency"].le(1), "One-time customers", "Repeat customers"
    )
    summary = (
        features.assign(customer_type=customer_type)
        .groupby("customer_type", sort=True)
        .agg(
            customer_count=("customer_id", "size"),
            average_orders=("frequency", "mean"),
            monetary_mean=("monetary", "mean"),
        )
        .reindex(["One-time customers", "Repeat customers"])
        .reset_index()
    )
    summary["customer_count"] = summary["customer_count"].fillna(0).astype(int)
    summary["share"] = _share(summary["customer_count"], len(features))
    return summary.loc[:, list(REPEAT_COLUMNS)]


def lifecycle_breakdown(features: pd.DataFrame) -> pd.DataFrame:
    """Count customers in each documented lifecycle stage, including empty stages."""
    _require_customer_columns(features)
    summary = (
        features.groupby("lifecycle_stage", sort=True)
        .agg(
            customer_count=("customer_id", "size"),
            monetary_mean=("monetary", "mean"),
            return_rate_mean=("return_rate", "mean"),
        )
        .reindex(list(LIFECYCLE_STAGES))
        .reset_index()
    )
    summary["customer_count"] = summary["customer_count"].fillna(0).astype(int)
    summary["share"] = _share(summary["customer_count"], len(features))
    return summary.loc[:, list(LIFECYCLE_COLUMNS)]


def return_status_breakdown(features: pd.DataFrame) -> pd.DataFrame:
    """Compare customers with and without returned units using the approved return rate."""
    _require_customer_columns(features)
    status = np.where(features["return_rate"].gt(0), "Returned units > 0", "No returned units")
    summary = (
        features.assign(return_status=status)
        .groupby("return_status", sort=True)
        .agg(
            customer_count=("customer_id", "size"),
            return_rate_mean=("return_rate", "mean"),
            monetary_mean=("monetary", "mean"),
        )
        .reindex(["No returned units", "Returned units > 0"])
        .reset_index()
    )
    summary["customer_count"] = summary["customer_count"].fillna(0).astype(int)
    summary["share"] = _share(summary["customer_count"], len(features))
    return summary.loc[:, list(RETURN_STATUS_COLUMNS)]


def _share(counts: pd.Series, total: int) -> pd.Series:
    if total == 0:
        return pd.Series(0.0, index=counts.index, dtype=float)
    return counts / total


def _require_customer_columns(features: pd.DataFrame) -> None:
    missing = [column for column in CUSTOMER_FEATURE_COLUMNS if column not in features.columns]
    if missing:
        raise ValueError(f"EDA customer analysis is missing required column(s): {missing}")
