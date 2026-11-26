from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd

from cbsi.data.schema import TRANSACTION_COLUMNS

REQUIRED_COLUMNS: Final[tuple[str, ...]] = TRANSACTION_COLUMNS
CANCELLATION_PREFIX: Final[str] = "C"


@dataclass(frozen=True)
class DataQualityReport:
    """Mutually exclusive row counts describing one transaction input frame.

    ``unusable_return_rows`` is a nested sub-count of ``return_rows``, not an additional
    top-level category; ``usable_return_rows`` is its complement. Return records with a
    missing customer identifier are counted under ``missing_customer_rows`` instead.
    """

    input_rows: int
    duplicate_rows: int
    missing_customer_rows: int
    return_rows: int
    invalid_date_rows: int
    invalid_quantity_rows: int
    invalid_price_rows: int
    eligible_purchase_rows: int
    unusable_return_rows: int

    @property
    def excluded_rows(self) -> int:
        return self.input_rows - self.eligible_purchase_rows

    @property
    def usable_return_rows(self) -> int:
        return self.return_rows - self.unusable_return_rows


@dataclass(frozen=True)
class TransactionSplit:
    purchases: pd.DataFrame
    returns: pd.DataFrame
    report: DataQualityReport


def split_transactions(transactions: pd.DataFrame) -> TransactionSplit:
    """Separate eligible purchases from return/cancellation records.

    Every input row is counted exactly once in the report. Precedence is: exact duplicate,
    missing customer identifier, return/cancellation, invalid date, invalid quantity,
    invalid price, then eligible purchase. Return records keep their canonical columns with
    the quantity converted to absolute units.

    ``return_rows`` counts every row classified as a return under that precedence, while
    ``unusable_return_rows`` counts the subset that cannot contribute to customer-level
    return rates because its invoice date is invalid or its quantity is not finite. Returns
    with a missing customer identifier are counted under ``missing_customer_rows`` and are
    part of neither return count, so the six top-level categories still sum to the input.
    The input is not mutated.
    """
    _validate_columns(transactions)

    raw = transactions.loc[:, list(REQUIRED_COLUMNS)].copy(deep=True)
    input_rows = len(raw)
    unique = raw.drop_duplicates()
    duplicate_rows = input_rows - len(unique)

    cleaned = unique.reset_index(drop=True)
    cleaned["invoice_date"] = pd.to_datetime(cleaned["invoice_date"], errors="coerce")
    cleaned["quantity"] = pd.to_numeric(cleaned["quantity"], errors="coerce")
    cleaned["unit_price"] = pd.to_numeric(cleaned["unit_price"], errors="coerce")
    require_timezone_naive_dates(cleaned["invoice_date"], "Invoice dates")

    missing_customer = cleaned["customer_id"].isna()
    cancellation_or_return = _cancellation_or_return_mask(cleaned)
    valid_date = cleaned["invoice_date"].notna()
    valid_quantity = np.isfinite(cleaned["quantity"]) & cleaned["quantity"].gt(0)
    valid_price = np.isfinite(cleaned["unit_price"]) & cleaned["unit_price"].gt(0)

    return_rows = ~missing_customer & cancellation_or_return
    invalid_date = ~missing_customer & ~cancellation_or_return & ~valid_date
    invalid_quantity = ~missing_customer & ~cancellation_or_return & valid_date & ~valid_quantity
    invalid_price = (
        ~missing_customer
        & ~cancellation_or_return
        & valid_date
        & valid_quantity
        & ~valid_price
    )
    eligible = ~(
        missing_customer | cancellation_or_return | ~valid_date | ~valid_quantity | ~valid_price
    )

    purchases = cleaned.loc[eligible, list(TRANSACTION_COLUMNS)].reset_index(drop=True)

    usable_return = return_rows & valid_date & np.isfinite(cleaned["quantity"])
    unusable_return = return_rows & ~usable_return
    returns = cleaned.loc[usable_return, list(TRANSACTION_COLUMNS)].copy(deep=True)
    returns["quantity"] = returns["quantity"].abs()
    returns = returns.reset_index(drop=True)

    report = DataQualityReport(
        input_rows=input_rows,
        duplicate_rows=int(duplicate_rows),
        missing_customer_rows=int(missing_customer.sum()),
        return_rows=int(return_rows.sum()),
        invalid_date_rows=int(invalid_date.sum()),
        invalid_quantity_rows=int(invalid_quantity.sum()),
        invalid_price_rows=int(invalid_price.sum()),
        eligible_purchase_rows=int(eligible.sum()),
        unusable_return_rows=int(unusable_return.sum()),
    )
    return TransactionSplit(purchases=purchases, returns=returns, report=report)


def preprocess_transactions(transactions: pd.DataFrame) -> pd.DataFrame:
    """Return only eligible purchases from canonical transactions.

    Exact duplicates, cancellations, returns, invalid dates, non-positive or non-finite
    quantities and prices, and unidentified customers are excluded. Use
    :func:`split_transactions` to obtain the return records and row-level quality report.
    """
    return split_transactions(transactions).purchases


def _cancellation_or_return_mask(transactions: pd.DataFrame) -> pd.Series:
    cancelled_invoice = (
        transactions["invoice_no"].astype("string").str.startswith(CANCELLATION_PREFIX, na=False)
    )
    returned_quantity = transactions["quantity"].lt(0)
    return cancelled_invoice | returned_quantity


def _validate_columns(transactions: pd.DataFrame) -> None:
    missing = [column for column in REQUIRED_COLUMNS if column not in transactions.columns]
    if missing:
        raise ValueError(f"Transaction data is missing required column(s): {missing}")


_TIMEZONE_ERROR: Final[str] = (
    "{label} must be timezone-naive; localize the data consistently to one timezone and "
    "convert the timestamps to naive values before analysis"
)


def require_timezone_naive_dates(values: pd.Series, label: str) -> None:
    """Reject timezone-aware datetimes so naive cutoffs stay unambiguous."""
    if getattr(values.dtype, "tz", None) is not None:
        raise ValueError(_TIMEZONE_ERROR.format(label=label))
    if values.dtype == object:
        offsets = values.dropna().map(lambda value: getattr(value, "tzinfo", None))
        if offsets.notna().any():
            raise ValueError(_TIMEZONE_ERROR.format(label=label))
