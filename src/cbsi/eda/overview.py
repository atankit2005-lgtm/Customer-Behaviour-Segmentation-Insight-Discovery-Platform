from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

import pandas as pd

from cbsi.data.schema import TRANSACTION_COLUMNS

SHEET_SUMMARY_COLUMNS: Final[tuple[str, ...]] = (
    "sheet",
    "rows",
    "first_invoice_date",
    "last_invoice_date",
)
COLUMN_SUMMARY_COLUMNS: Final[tuple[str, ...]] = (
    "column",
    "dtype",
    "missing_rows",
    "missing_share",
)


@dataclass(frozen=True)
class DatasetOverview:
    """Dataset-level counts and coverage measured on the unmodified input rows."""

    row_count: int
    column_count: int
    customer_count: int
    anonymous_row_count: int
    invoice_count: int
    stock_code_count: int
    country_count: int
    first_invoice_date: pd.Timestamp
    last_invoice_date: pd.Timestamp
    sheet_summary: pd.DataFrame = field(repr=False, compare=False)
    column_summary: pd.DataFrame = field(repr=False, compare=False)


def build_overview(
    transactions: pd.DataFrame,
    *,
    sheet_summary: pd.DataFrame | None = None,
) -> DatasetOverview:
    """Measure dataset structure from raw canonical transactions without mutating them."""
    _require_columns(transactions, TRANSACTION_COLUMNS, "Transaction data")
    dates = pd.to_datetime(transactions["invoice_date"], errors="coerce")
    return DatasetOverview(
        row_count=len(transactions),
        column_count=len(TRANSACTION_COLUMNS),
        customer_count=int(transactions["customer_id"].nunique(dropna=True)),
        anonymous_row_count=int(transactions["customer_id"].isna().sum()),
        invoice_count=int(transactions["invoice_no"].nunique(dropna=True)),
        stock_code_count=int(transactions["stock_code"].nunique(dropna=True)),
        country_count=int(transactions["country"].nunique(dropna=True)),
        first_invoice_date=dates.min(),
        last_invoice_date=dates.max(),
        sheet_summary=normalize_sheet_summary(transactions, sheet_summary),
        column_summary=build_column_summary(transactions),
    )


def build_column_summary(transactions: pd.DataFrame) -> pd.DataFrame:
    """Report missing counts and shares per canonical column without altering values."""
    _require_columns(transactions, TRANSACTION_COLUMNS, "Transaction data")
    rows = max(len(transactions), 1)
    records = []
    for column in TRANSACTION_COLUMNS:
        missing = int(transactions[column].isna().sum())
        records.append(
            {
                "column": column,
                "dtype": str(transactions[column].dtype),
                "missing_rows": missing,
                "missing_share": missing / rows,
            }
        )
    return pd.DataFrame(records, columns=list(COLUMN_SUMMARY_COLUMNS))


def normalize_sheet_summary(
    transactions: pd.DataFrame,
    sheet_summary: pd.DataFrame | None,
) -> pd.DataFrame:
    """Validate supplied per-sheet counts or fall back to one whole-input row."""
    if sheet_summary is None:
        dates = pd.to_datetime(transactions["invoice_date"], errors="coerce")
        return pd.DataFrame(
            [
                {
                    "sheet": "Input workbook",
                    "rows": len(transactions),
                    "first_invoice_date": dates.min(),
                    "last_invoice_date": dates.max(),
                }
            ],
            columns=list(SHEET_SUMMARY_COLUMNS),
        )

    _require_columns(sheet_summary, SHEET_SUMMARY_COLUMNS, "Sheet summary")
    result = sheet_summary.loc[:, list(SHEET_SUMMARY_COLUMNS)].copy(deep=True)
    if result.empty:
        raise ValueError("Sheet summary must contain at least one sheet")
    if int(result["rows"].sum()) != len(transactions):
        raise ValueError("Sheet row counts must sum to the transaction row count")
    return result.reset_index(drop=True)


def _require_columns(frame: pd.DataFrame, columns: tuple[str, ...], label: str) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"{label} is missing required column(s): {missing}")
