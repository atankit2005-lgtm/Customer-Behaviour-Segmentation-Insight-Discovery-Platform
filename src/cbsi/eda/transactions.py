from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

from cbsi.eda.statistics import binned_distribution

MONTHLY_COLUMNS: Final[tuple[str, ...]] = (
    "month",
    "orders",
    "customers",
    "items",
    "revenue",
    "average_order_value",
    "return_rows",
    "returned_units",
)
PURCHASE_RETURN_COLUMNS: Final[tuple[str, ...]] = (
    "scope",
    "rows",
    "invoices",
    "customers",
    "units",
    "value",
)


def monthly_activity(purchases: pd.DataFrame, returns: pd.DataFrame) -> pd.DataFrame:
    """Aggregate eligible purchases and usable returns by calendar month in one pass each."""
    purchase_monthly = _monthly_purchases(purchases)
    return_monthly = _monthly_returns(returns)
    if purchase_monthly.empty and return_monthly.empty:
        return pd.DataFrame(columns=list(MONTHLY_COLUMNS))

    combined = purchase_monthly.merge(return_monthly, on="month", how="outer", sort=False)
    combined = combined.sort_values("month", kind="stable").reset_index(drop=True)
    for column in ("orders", "customers", "items", "revenue", "return_rows", "returned_units"):
        combined[column] = combined[column].fillna(0)
    for column in ("orders", "customers", "return_rows"):
        combined[column] = combined[column].astype(int)
    combined["average_order_value"] = combined["revenue"].div(
        combined["orders"].where(combined["orders"].gt(0))
    )
    return combined.loc[:, list(MONTHLY_COLUMNS)]


def purchase_return_summary(purchases: pd.DataFrame, returns: pd.DataFrame) -> pd.DataFrame:
    """Keep purchase and return flows in separate rows so no overlapping units are added."""
    records = []
    for scope, frame in (("Eligible purchases", purchases), ("Usable returns", returns)):
        if frame.empty:
            records.append(
                {
                    "scope": scope,
                    "rows": 0,
                    "invoices": 0,
                    "customers": 0,
                    "units": 0.0,
                    "value": 0.0,
                }
            )
            continue
        line_values = frame["quantity"].astype(float) * frame["unit_price"].astype(float)
        records.append(
            {
                "scope": scope,
                "rows": int(len(frame)),
                "invoices": int(frame["invoice_no"].nunique(dropna=True)),
                "customers": int(frame["customer_id"].nunique(dropna=True)),
                "units": float(frame["quantity"].astype(float).sum()),
                "value": float(line_values.sum()),
            }
        )
    return pd.DataFrame(records, columns=list(PURCHASE_RETURN_COLUMNS))


def purchase_value_bins(purchases: pd.DataFrame) -> pd.DataFrame:
    """Bin eligible purchase line values; negative correction rows are not included."""
    if purchases.empty:
        return binned_distribution(np.array([], dtype=float))
    line_values = purchases["quantity"].astype(float) * purchases["unit_price"].astype(float)
    return binned_distribution(line_values)


def _monthly_purchases(purchases: pd.DataFrame) -> pd.DataFrame:
    if purchases.empty:
        return pd.DataFrame(
            columns=["month", "orders", "customers", "items", "revenue", "average_order_value"]
        )
    working = purchases.assign(
        month=_month_labels(purchases),
        line_value=purchases["quantity"].astype(float) * purchases["unit_price"].astype(float),
    )
    result = (
        working.groupby("month", sort=True)
        .agg(
            orders=("invoice_no", "nunique"),
            customers=("customer_id", "nunique"),
            items=("quantity", "sum"),
            revenue=("line_value", "sum"),
        )
        .reset_index()
    )
    result["average_order_value"] = result["revenue"] / result["orders"]
    return result


def _monthly_returns(returns: pd.DataFrame) -> pd.DataFrame:
    if returns.empty:
        return pd.DataFrame(columns=["month", "return_rows", "returned_units"])
    working = returns.assign(month=_month_labels(returns))
    return (
        working.groupby("month", sort=True)
        .agg(
            return_rows=("invoice_no", "size"),
            returned_units=("quantity", "sum"),
        )
        .reset_index()
    )


def _month_labels(frame: pd.DataFrame) -> pd.Series:
    dates = pd.to_datetime(frame["invoice_date"], errors="coerce")
    return dates.dt.strftime("%Y-%m")
