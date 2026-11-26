from __future__ import annotations

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.preprocessing.transactions import (
    DataQualityReport,
    preprocess_transactions,
    split_transactions,
)


def _transaction(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "invoice_no": "I-1",
        "stock_code": "S-1",
        "description": "Product",
        "quantity": 2,
        "invoice_date": pd.Timestamp("2021-01-01 10:00:00"),
        "unit_price": 5.0,
        "customer_id": "A",
        "country": "United Kingdom",
    }
    row.update(overrides)
    return row


def _mixed_transactions() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _transaction(),
            _transaction(),
            _transaction(stock_code="S-2"),
            _transaction(invoice_no="C-4", quantity=2),
            _transaction(invoice_no="I-5", quantity=-3),
            _transaction(invoice_no="I-6", customer_id=None),
            _transaction(invoice_no="I-7", invoice_date="not-a-date"),
            _transaction(invoice_no="I-8", quantity="abc"),
            _transaction(invoice_no="I-9", unit_price=0),
            _transaction(invoice_no="C-10", quantity=-1, customer_id=None),
            _transaction(invoice_no="C-11", quantity=-1, invoice_date=None),
            _transaction(invoice_no="C-12", quantity=None),
        ],
        columns=TRANSACTION_COLUMNS,
    )


def test_report_counts_every_input_row_exactly_once() -> None:
    report = split_transactions(_mixed_transactions()).report

    assert isinstance(report, DataQualityReport)
    assert report.input_rows == 12
    assert report.duplicate_rows == 1
    assert report.missing_customer_rows == 2
    assert report.return_rows == 4
    assert report.invalid_date_rows == 1
    assert report.invalid_quantity_rows == 1
    assert report.invalid_price_rows == 1
    assert report.eligible_purchase_rows == 2
    assert report.excluded_rows == 10
    assert report.unusable_return_rows == 2
    assert report.usable_return_rows == 2
    assert report.usable_return_rows + report.unusable_return_rows == report.return_rows
    assert (
        report.duplicate_rows
        + report.missing_customer_rows
        + report.return_rows
        + report.invalid_date_rows
        + report.invalid_quantity_rows
        + report.invalid_price_rows
        + report.eligible_purchase_rows
        == report.input_rows
    )


def test_purchases_match_the_established_preprocessing_contract() -> None:
    transactions = _mixed_transactions()
    split = split_transactions(transactions)

    assert_frame_equal(split.purchases, preprocess_transactions(transactions))
    assert tuple(split.purchases.columns) == TRANSACTION_COLUMNS
    assert split.purchases["stock_code"].tolist() == ["S-1", "S-2"]
    assert split.purchases["invoice_no"].tolist() == ["I-1", "I-1"]


def test_returns_are_retained_separately_in_absolute_units() -> None:
    split = split_transactions(_mixed_transactions())

    assert tuple(split.returns.columns) == TRANSACTION_COLUMNS
    assert split.returns["invoice_no"].tolist() == ["C-4", "I-5"]
    assert split.returns["quantity"].tolist() == [2, 3]


def test_unusable_return_records_are_counted_but_not_aggregated() -> None:
    split = split_transactions(_mixed_transactions())

    assert split.report.return_rows == 4
    assert split.report.unusable_return_rows == 2
    assert len(split.returns) == 2
    assert "C-11" not in set(split.returns["invoice_no"])
    assert "C-12" not in set(split.returns["invoice_no"])


def test_return_rows_do_not_enter_eligible_purchases() -> None:
    split = split_transactions(_mixed_transactions())

    assert not split.purchases["invoice_no"].astype(str).str.startswith("C").any()
    assert split.purchases["quantity"].gt(0).all()


def test_empty_input_produces_an_empty_but_consistent_split() -> None:
    split = split_transactions(pd.DataFrame(columns=TRANSACTION_COLUMNS))

    assert split.purchases.empty
    assert split.returns.empty
    assert split.report.input_rows == 0
    assert split.report.excluded_rows == 0


def test_split_does_not_mutate_the_input_frame() -> None:
    transactions = _mixed_transactions()
    original = transactions.copy(deep=True)

    split_transactions(transactions)

    assert_frame_equal(transactions, original)


def test_missing_columns_are_rejected_before_any_split() -> None:
    with pytest.raises(ValueError, match="missing required column.*country"):
        split_transactions(_mixed_transactions().drop(columns="country"))


def _report_for(*rows: dict[str, object]) -> DataQualityReport:
    return split_transactions(pd.DataFrame(rows, columns=TRANSACTION_COLUMNS)).report


def test_valid_return_record_is_classified_and_usable() -> None:
    report = _report_for(_transaction(invoice_no="C-1", quantity=-2))

    assert report.return_rows == 1
    assert report.usable_return_rows == 1
    assert report.unusable_return_rows == 0
    assert report.eligible_purchase_rows == 0
    assert report.excluded_rows == 1


def test_return_with_missing_customer_is_counted_as_missing_customer() -> None:
    report = _report_for(_transaction(invoice_no="C-1", quantity=-2, customer_id=None))

    assert report.missing_customer_rows == 1
    assert report.return_rows == 0
    assert report.usable_return_rows == 0
    assert report.unusable_return_rows == 0
    assert report.excluded_rows == 1


def test_return_with_invalid_date_is_unusable() -> None:
    report = _report_for(_transaction(invoice_no="C-1", quantity=-2, invoice_date="bad"))

    assert report.return_rows == 1
    assert report.usable_return_rows == 0
    assert report.unusable_return_rows == 1
    assert report.invalid_date_rows == 0
    assert report.excluded_rows == 1


def test_return_with_invalid_quantity_is_unusable() -> None:
    report = _report_for(_transaction(invoice_no="C-1", quantity="abc"))

    assert report.return_rows == 1
    assert report.usable_return_rows == 0
    assert report.unusable_return_rows == 1
    assert report.invalid_quantity_rows == 0
    assert report.excluded_rows == 1


def test_return_with_multiple_defects_counts_once_and_is_unusable() -> None:
    report = _report_for(_transaction(invoice_no="C-1", quantity=None, invoice_date=None))

    assert report.input_rows == 1
    assert report.return_rows == 1
    assert report.unusable_return_rows == 1
    assert report.missing_customer_rows == 0
    assert report.invalid_date_rows == 0
    assert report.invalid_quantity_rows == 0
    assert report.excluded_rows == 1


def test_unusable_return_metric_does_not_alter_top_level_additivity() -> None:
    report = split_transactions(_mixed_transactions()).report

    top_level = (
        report.duplicate_rows
        + report.missing_customer_rows
        + report.return_rows
        + report.invalid_date_rows
        + report.invalid_quantity_rows
        + report.invalid_price_rows
        + report.eligible_purchase_rows
    )
    assert top_level == report.input_rows
    assert report.excluded_rows == report.input_rows - report.eligible_purchase_rows
    assert report.unusable_return_rows <= report.return_rows


def test_timezone_aware_invoice_dates_are_rejected() -> None:
    transactions = pd.DataFrame(
        [_transaction(), _transaction(invoice_no="C-1", quantity=-1)],
        columns=TRANSACTION_COLUMNS,
    )
    transactions["invoice_date"] = transactions["invoice_date"].dt.tz_localize("UTC")

    with pytest.raises(ValueError, match="timezone-naive"):
        split_transactions(transactions)
