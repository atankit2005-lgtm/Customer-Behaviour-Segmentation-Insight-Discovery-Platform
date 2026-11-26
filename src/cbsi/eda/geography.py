from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

COUNTRY_COLUMNS: Final[tuple[str, ...]] = (
    "country",
    "customers",
    "orders",
    "purchase_rows",
    "units",
    "revenue",
    "revenue_share",
    "average_order_value",
    "revenue_rank",
)


def country_summary(purchases: pd.DataFrame) -> pd.DataFrame:
    """Rank countries by eligible purchase revenue using transaction-level country values.

    Rows without a country keep their revenue under an ``Unknown country`` label instead of
    being dropped, so country revenue always reconciles with eligible purchase revenue.
    """
    if purchases.empty:
        return pd.DataFrame(columns=list(COUNTRY_COLUMNS))

    working = purchases.loc[
        :, ["country", "invoice_no", "customer_id", "quantity", "unit_price"]
    ].assign(
        country=lambda frame: frame["country"].fillna("Unknown country"),
        line_value=lambda frame: frame["quantity"] * frame["unit_price"],
    )
    if working.empty:
        return pd.DataFrame(columns=list(COUNTRY_COLUMNS))

    summary = (
        working.groupby("country", sort=True)
        .agg(
            customers=("customer_id", "nunique"),
            orders=("invoice_no", "nunique"),
            purchase_rows=("invoice_no", "size"),
            units=("quantity", "sum"),
            revenue=("line_value", "sum"),
        )
        .reset_index()
    )
    total_revenue = float(summary["revenue"].sum())
    summary["revenue_share"] = (
        summary["revenue"] / total_revenue if total_revenue > 0 else np.nan
    )
    summary["average_order_value"] = summary["revenue"].div(
        summary["orders"].where(summary["orders"].gt(0))
    )
    summary = summary.sort_values(
        ["revenue", "country"], ascending=[False, True], kind="stable"
    ).reset_index(drop=True)
    summary["revenue_rank"] = np.arange(1, len(summary) + 1)
    return summary.loc[:, list(COUNTRY_COLUMNS)]


def top_countries(summary: pd.DataFrame, *, limit: int = 15) -> pd.DataFrame:
    """Return the highest-revenue countries in deterministic rank order."""
    if limit < 1:
        raise ValueError("Country limit must be positive")
    return summary.loc[summary["revenue_rank"].le(limit)].reset_index(drop=True)
