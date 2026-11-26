from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

from cbsi.preprocessing.transactions import DataQualityReport

QUALITY_COLUMNS: Final[tuple[str, ...]] = (
    "category",
    "level",
    "parent",
    "rows",
    "share",
)
QUALITY_CHECK_COLUMNS: Final[tuple[str, ...]] = ("check", "scope", "rows")


def quality_breakdown(report: DataQualityReport) -> pd.DataFrame:
    """Publish the Stage 3 precedence counts with nested return sub-counts kept separate."""
    top_level = [
        ("Duplicate rows", report.duplicate_rows),
        ("Missing customer identifiers", report.missing_customer_rows),
        ("Return/cancellation rows", report.return_rows),
        ("Invalid invoice dates", report.invalid_date_rows),
        ("Invalid quantities", report.invalid_quantity_rows),
        ("Invalid prices", report.invalid_price_rows),
        ("Eligible purchase rows", report.eligible_purchase_rows),
    ]
    top_total = sum(rows for _, rows in top_level)
    if top_total != report.input_rows:
        raise ValueError("Top-level data-quality categories must sum to the input row count")
    if report.usable_return_rows + report.unusable_return_rows != report.return_rows:
        raise ValueError("Usable and unusable returns must sum to classified return rows")

    records = [
        {
            "category": category,
            "level": "Top-level",
            "parent": "Input rows",
            "rows": rows,
            "share": rows / report.input_rows if report.input_rows else 0.0,
        }
        for category, rows in top_level
    ]
    for category, rows in (
        ("Usable return records", report.usable_return_rows),
        ("Unusable return records", report.unusable_return_rows),
    ):
        records.append(
            {
                "category": category,
                "level": "Nested · returns",
                "parent": "Return/cancellation rows",
                "rows": rows,
                "share": rows / report.return_rows if report.return_rows else 0.0,
            }
        )
    return pd.DataFrame(records, columns=list(QUALITY_COLUMNS))


def quality_checks(
    transactions: pd.DataFrame,
    purchases: pd.DataFrame,
    returns: pd.DataFrame,
    report: DataQualityReport,
) -> pd.DataFrame:
    """Report supplementary integrity checks; none of them rewrites the source data."""
    if report.usable_return_rows != len(returns):
        raise ValueError("Usable return count must match the supplied return records")
    records = [
        {
            "check": "Input rows with a missing description",
            "scope": "Input rows",
            "rows": int(transactions["description"].isna().sum()),
        },
        {
            "check": "Eligible purchase rows with quantity ≤ 0",
            "scope": "Eligible purchases",
            "rows": int(purchases["quantity"].le(0).sum()),
        },
        {
            "check": "Eligible purchase rows with unit price ≤ 0",
            "scope": "Eligible purchases",
            "rows": int(purchases["unit_price"].le(0).sum()),
        },
        {
            "check": "Eligible purchase rows with a missing customer ID",
            "scope": "Eligible purchases",
            "rows": int(purchases["customer_id"].isna().sum()),
        },
        {
            "check": "Exact duplicate rows within eligible purchases",
            "scope": "Eligible purchases",
            "rows": int(purchases.duplicated().sum()),
        },
        {
            "check": "Usable return records with a non-finite quantity",
            "scope": "Usable returns",
            "rows": int((~np.isfinite(returns["quantity"].astype(float))).sum())
            if not returns.empty
            else 0,
        },
        {
            "check": "Usable return records with an invalid invoice date",
            "scope": "Usable returns",
            "rows": int(pd.to_datetime(returns["invoice_date"], errors="coerce").isna().sum())
            if not returns.empty
            else 0,
        },
    ]
    return pd.DataFrame(records, columns=list(QUALITY_CHECK_COLUMNS))
