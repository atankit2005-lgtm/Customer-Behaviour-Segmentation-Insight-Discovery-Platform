from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pandas as pd

from cbsi.data.schema import TRANSACTION_COLUMNS

EXPECTED_SHEETS: Final[tuple[str, ...]] = ("Year 2009-2010", "Year 2010-2011")
SHEET_SUMMARY_COLUMNS: Final[tuple[str, ...]] = (
    "sheet",
    "rows",
    "first_invoice_date",
    "last_invoice_date",
)

SOURCE_TO_CANONICAL: Final[dict[str, str]] = {
    "Invoice": "invoice_no",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "Price": "unit_price",
    "Customer ID": "customer_id",
    "Country": "country",
}


@dataclass(frozen=True)
class WorkbookLoad:
    """Canonical transactions plus per-sheet row counts and date coverage."""

    transactions: pd.DataFrame
    sheet_summary: pd.DataFrame


def load_workbook(path: str | Path) -> WorkbookLoad:
    """Load both workbook sheets and retain per-sheet provenance for exploration.

    Rows are concatenated in workbook sheet order with no filtering, deduplication,
    aggregation or return handling. The invoice date is parsed per sheet with malformed
    values coerced to ``NaT`` so those rows survive ingestion and are classified by the
    Stage 3 splitter; its observed coverage is reported alongside the canonical rows.
    """
    workbook_path = Path(path)
    if not workbook_path.is_file():
        raise FileNotFoundError(f"Transaction workbook not found: {workbook_path}")

    frames: list[pd.DataFrame] = []
    summaries: list[dict[str, object]] = []
    with pd.ExcelFile(workbook_path) as workbook:
        _validate_sheets(workbook.sheet_names, workbook_path)
        for sheet in EXPECTED_SHEETS:
            frame = _read_sheet(workbook, sheet)
            dates = pd.to_datetime(frame["invoice_date"], errors="coerce")
            frame["invoice_date"] = dates
            frames.append(frame)
            summaries.append(
                {
                    "sheet": sheet,
                    "rows": len(frame),
                    "first_invoice_date": dates.min(),
                    "last_invoice_date": dates.max(),
                }
            )

    transactions = pd.concat(frames, ignore_index=True)
    sheet_summary = pd.DataFrame(summaries, columns=list(SHEET_SUMMARY_COLUMNS))
    return WorkbookLoad(transactions=transactions, sheet_summary=sheet_summary)


def load_transactions(path: str | Path) -> pd.DataFrame:
    """Load raw Online Retail II transactions into the canonical transaction schema.

    Both workbook sheets are concatenated. Transaction semantics are preserved: no rows
    are filtered, deduplicated or aggregated, and returns/cancellations are retained.
    """
    return load_workbook(path).transactions



def _validate_sheets(available: list[str], workbook_path: Path) -> None:
    missing = [sheet for sheet in EXPECTED_SHEETS if sheet not in available]
    if missing:
        raise ValueError(
            f"{workbook_path} is missing expected sheet(s): {missing}. Found: {available}"
        )


def _read_sheet(workbook: pd.ExcelFile, sheet: str) -> pd.DataFrame:
    frame = pd.read_excel(workbook, sheet_name=sheet)
    missing = [column for column in SOURCE_TO_CANONICAL if column not in frame.columns]
    if missing:
        raise ValueError(
            f"Sheet {sheet!r} is missing expected column(s): {missing}. "
            f"Found: {list(frame.columns)}"
        )
    if frame.empty:
        raise ValueError(f"Sheet {sheet!r} contains headers but no data rows")

    renamed = frame.rename(columns=SOURCE_TO_CANONICAL)
    return renamed.loc[:, list(TRANSACTION_COLUMNS)]
