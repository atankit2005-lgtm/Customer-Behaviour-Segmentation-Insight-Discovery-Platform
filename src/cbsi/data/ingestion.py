from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pandas as pd

from cbsi.data.schema import TRANSACTION_COLUMNS

if TYPE_CHECKING:
    from cbsi.config.profile import IndustryProfile, SourceAdapterSpec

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

_SUPPORTED_ADAPTER_KIND: Final[str] = "excel"


@dataclass(frozen=True)
class WorkbookLoad:
    """Canonical transactions plus per-sheet row counts and date coverage."""

    transactions: pd.DataFrame
    sheet_summary: pd.DataFrame


def load_workbook(
    path: str | Path,
    *,
    profile: IndustryProfile | None = None,
) -> WorkbookLoad:
    """Load the profile's configured worksheets and retain per-sheet provenance.

    Sheet selection, source-to-canonical column mapping and the required canonical fields
    are taken from the selected :class:`~cbsi.config.profile.IndustryProfile` and its
    ``excel`` source adapter; when no profile is supplied the default Online Retail II
    profile is used. Rows are concatenated in the adapter's configured ``expected_sheets``
    order, which need not match the workbook's physical sheet order, with no filtering,
    deduplication, aggregation or return handling. The invoice date is parsed per sheet
    with malformed values coerced to ``NaT`` so those rows survive ingestion and are
    classified by the Stage 3 splitter; its observed coverage is reported alongside the
    canonical rows.
    """
    workbook_path = Path(path)
    if not workbook_path.is_file():
        raise FileNotFoundError(f"Transaction workbook not found: {workbook_path}")

    selected = _resolve_profile(profile)
    adapter = _resolve_excel_adapter(selected)
    _validate_profile_schema(selected)
    expected_sheets = adapter.expected_sheets
    column_mapping = {
        rename.source_name: rename.canonical_name for rename in adapter.column_mapping
    }

    frames: list[pd.DataFrame] = []
    summaries: list[dict[str, object]] = []
    with pd.ExcelFile(workbook_path) as workbook:
        _validate_sheets(workbook.sheet_names, workbook_path, expected_sheets)
        for sheet in expected_sheets:
            frame = _read_sheet(workbook, sheet, column_mapping, selected.required_fields)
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


def load_transactions(
    path: str | Path,
    *,
    profile: IndustryProfile | None = None,
) -> pd.DataFrame:
    """Load raw Online Retail II transactions into the canonical transaction schema.

    The adapter's configured worksheets are concatenated in configured order. Transaction
    semantics are preserved: no rows are filtered, deduplicated or aggregated, and
    returns/cancellations are retained.
    """
    return load_workbook(path, profile=profile).transactions


def _resolve_profile(profile: IndustryProfile | None) -> IndustryProfile:
    if profile is not None:
        return profile
    from cbsi.config import DEFAULT_INDUSTRY_PROFILE

    return DEFAULT_INDUSTRY_PROFILE


def _resolve_excel_adapter(profile: IndustryProfile) -> SourceAdapterSpec:
    adapters = tuple(
        adapter
        for adapter in profile.source_adapters
        if adapter.kind == _SUPPORTED_ADAPTER_KIND
    )
    if len(adapters) != 1:
        raise ValueError(
            "The selected industry profile must define exactly one "
            f"{_SUPPORTED_ADAPTER_KIND!r} source adapter for the workbook loader; "
            f"profile {profile.id!r} defines {len(adapters)}."
        )
    return adapters[0]


def _validate_profile_schema(profile: IndustryProfile) -> None:
    required = tuple(profile.required_fields)
    if required != TRANSACTION_COLUMNS:
        raise ValueError(
            "The selected industry profile is incompatible with the canonical transaction "
            f"schema: required_fields {required} must equal TRANSACTION_COLUMNS "
            f"{TRANSACTION_COLUMNS}."
        )


def _validate_sheets(
    available: list[str],
    workbook_path: Path,
    expected_sheets: tuple[str, ...],
) -> None:
    missing = [sheet for sheet in expected_sheets if sheet not in available]
    if missing:
        raise ValueError(
            f"{workbook_path} is missing expected sheet(s): {missing}. Found: {available}"
        )


def _read_sheet(
    workbook: pd.ExcelFile,
    sheet: str,
    column_mapping: dict[str, str],
    required_fields: tuple[str, ...],
) -> pd.DataFrame:
    frame = pd.read_excel(workbook, sheet_name=sheet)
    missing = [column for column in column_mapping if column not in frame.columns]
    if missing:
        raise ValueError(
            f"Sheet {sheet!r} is missing expected column(s): {missing}. "
            f"Found: {list(frame.columns)}"
        )
    if frame.empty:
        raise ValueError(f"Sheet {sheet!r} contains headers but no data rows")

    renamed = frame.rename(columns=column_mapping)
    missing_canonical = [column for column in required_fields if column not in renamed.columns]
    if missing_canonical:
        raise ValueError(
            f"Sheet {sheet!r} is missing canonical column(s) after applying the configured "
            f"source mapping: {missing_canonical}"
        )
    return renamed.loc[:, list(required_fields)]
