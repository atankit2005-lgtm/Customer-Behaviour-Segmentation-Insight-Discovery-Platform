from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING, Final

import numpy as np
import pandas as pd

from cbsi.data.line_identity import (
    CanonicalLineIdentitySidecar,
    CanonicalLineIdentitySplit,
    sidecar_for_identities,
)
from cbsi.data.schema import TRANSACTION_COLUMNS

if TYPE_CHECKING:
    from cbsi.config import IndustryProfile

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
    line_identity: CanonicalLineIdentitySplit | None = None


def split_transactions(
    transactions: pd.DataFrame,
    *,
    profile: IndustryProfile | None = None,
    duplicate_source: pd.DataFrame | None = None,
    line_identity: CanonicalLineIdentitySidecar | None = None,
    external_line_ids: Sequence[str | None] | None = None,
    identity_source: pd.DataFrame | None = None,
) -> TransactionSplit:
    """Separate eligible purchases from return/cancellation records.

    Every input row is counted exactly once in the report. Precedence is: exact duplicate,
    missing customer identifier, return/cancellation, invalid date, invalid quantity,
    invalid price, then eligible purchase. Return records keep their canonical columns with
    the quantity converted to absolute units when the profile requests it. With no profile,
    the default Online Retail II profile is used.

    ``return_rows`` counts every row classified as a return under that precedence, while
    ``unusable_return_rows`` counts the subset that cannot contribute to customer-level
    return rates because its invoice date is invalid or its quantity is not finite. Returns
    with a missing customer identifier are counted under ``missing_customer_rows`` and are
    part of neither return count, so the six top-level categories still sum to the input.
    ``duplicate_source`` may provide the unconverted row values used for exact duplicate
    identity when ingestion has already normalized the engine input. The input is not mutated.
    """
    _validate_columns(transactions)
    if profile is None:
        from cbsi.config import DEFAULT_INDUSTRY_PROFILE

        profile = DEFAULT_INDUSTRY_PROFILE

    duplicate_policy = profile.duplicate_policy.policy
    return_rules = profile.return_rules
    raw = transactions.loc[:, list(REQUIRED_COLUMNS)].copy(deep=True)
    input_rows = len(raw)
    if identity_source is not None:
        _validate_columns(identity_source)
        if len(identity_source) != input_rows:
            raise ValueError(
                "Identity-source data must have the same number of rows as transactions"
            )
    identities = (
        line_identity.identities_for(
            identity_source if identity_source is not None else transactions,
            external_line_ids=external_line_ids,
        )
        if line_identity is not None
        else None
    )
    if duplicate_policy == "collapse_exact":
        if duplicate_source is None:
            duplicate_mask = raw.duplicated()
        else:
            missing = [
                column for column in REQUIRED_COLUMNS if column not in duplicate_source.columns
            ]
            if missing:
                raise ValueError(
                    "Duplicate-source data is missing required column(s): "
                    f"{missing}"
                )
            if len(duplicate_source) != input_rows:
                raise ValueError(
                    "Duplicate-source data must have the same number of rows as transactions"
                )
            duplicate_mask = duplicate_source.loc[:, list(REQUIRED_COLUMNS)].reset_index(
                drop=True
            ).duplicated()
        unique = raw.loc[~duplicate_mask]
        unique_identities = (
            tuple(
                identity
                for identity, duplicate in zip(identities, duplicate_mask, strict=True)
                if not duplicate
            )
            if identities is not None
            else None
        )
        duplicate_rows = int(duplicate_mask.sum())
    else:
        unique = raw
        unique_identities = identities
        duplicate_rows = 0

    cleaned = unique.reset_index(drop=True)
    cleaned["invoice_date"] = pd.to_datetime(cleaned["invoice_date"], errors="coerce")
    cleaned["quantity"] = pd.to_numeric(cleaned["quantity"], errors="coerce")
    cleaned["unit_price"] = pd.to_numeric(cleaned["unit_price"], errors="coerce")
    require_timezone_naive_dates(cleaned["invoice_date"], "Invoice dates")

    missing_customer = cleaned["customer_id"].isna()
    cancellation_or_return = _cancellation_or_return_mask(
        cleaned,
        cancellation_invoice_prefix=return_rules.cancellation_invoice_prefix,
        negative_quantity_is_return=return_rules.negative_quantity_is_return,
    )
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
    purchase_identities = (
        tuple(
            identity
            for identity, selected in zip(unique_identities, eligible, strict=True)
            if selected
        )
        if unique_identities is not None
        else None
    )

    usable_return = return_rows & valid_date & np.isfinite(cleaned["quantity"])
    unusable_return = return_rows & ~usable_return
    returns = cleaned.loc[usable_return, list(TRANSACTION_COLUMNS)].copy(deep=True)
    return_identities = (
        tuple(
            identity
            for identity, selected in zip(unique_identities, usable_return, strict=True)
            if selected
        )
        if unique_identities is not None
        else None
    )
    if return_rules.stores_return_magnitude:
        returns["quantity"] = returns["quantity"].abs()
    returns = returns.reset_index(drop=True)
    line_identity_split = (
        CanonicalLineIdentitySplit(
            imported=line_identity,
            purchases=sidecar_for_identities(
                line_identity.import_id,
                purchases,
                purchase_identities,
            ),
            returns=sidecar_for_identities(
                line_identity.import_id,
                returns,
                return_identities,
            ),
        )
        if (
            line_identity is not None
            and purchase_identities is not None
            and return_identities is not None
        )
        else None
    )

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
    _validate_report_taxonomy(report, profile)
    return TransactionSplit(
        purchases=purchases,
        returns=returns,
        report=report,
        line_identity=line_identity_split,
    )


def preprocess_transactions(transactions: pd.DataFrame) -> pd.DataFrame:
    """Return only eligible purchases from canonical transactions.

    Exact duplicates, cancellations, returns, invalid dates, non-positive or non-finite
    quantities and prices, and unidentified customers are excluded. Use
    :func:`split_transactions` to obtain the return records and row-level quality report.
    """
    return split_transactions(transactions).purchases


def _cancellation_or_return_mask(
    transactions: pd.DataFrame,
    *,
    cancellation_invoice_prefix: str,
    negative_quantity_is_return: bool,
) -> pd.Series:
    cancelled_invoice = (
        transactions["invoice_no"]
        .astype("string")
        .str.startswith(cancellation_invoice_prefix, na=False)
    )
    returned_quantity = (
        transactions["quantity"].lt(0)
        if negative_quantity_is_return
        else pd.Series(False, index=transactions.index)
    )
    return cancelled_invoice | returned_quantity


def _validate_columns(transactions: pd.DataFrame) -> None:
    missing = [column for column in REQUIRED_COLUMNS if column not in transactions.columns]
    if missing:
        raise ValueError(f"Transaction data is missing required column(s): {missing}")


def _validate_report_taxonomy(report: DataQualityReport, profile: IndustryProfile) -> None:
    taxonomy = profile.row_disposition
    fields_by_name = {bucket.name: bucket.report_field for bucket in taxonomy.buckets}
    primary_fields = tuple(
        field.name
        for field in fields(DataQualityReport)
        if field.name not in {"input_rows", "unusable_return_rows"}
    )
    expected_fields = tuple(fields_by_name[name] for name in taxonomy.precedence)
    if set(expected_fields) != set(primary_fields) or expected_fields != primary_fields:
        raise ValueError(
            "The selected profile row-disposition taxonomy is incompatible with "
            f"DataQualityReport primary fields: expected {expected_fields}, "
            f"found {primary_fields}."
        )

    counts = tuple(getattr(report, name) for name in primary_fields)
    if any(type(count) is not int or count < 0 for count in (report.input_rows, *counts)):
        raise ValueError("Data-quality report counts must be non-negative integers")
    if sum(counts) != report.input_rows:
        raise ValueError(
            "Profile row-disposition counts must sum exactly to the input row count"
        )
    if not 0 <= report.unusable_return_rows <= report.return_rows:
        raise ValueError(
            "Unusable return rows must be a non-negative subset of classified return rows"
        )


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
