from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.config import DEFAULT_INDUSTRY_PROFILE, RETAIL_ROW_DISPOSITION
from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.preprocessing.transactions import preprocess_transactions, split_transactions


def _transaction(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "invoice_no": "536365",
        "stock_code": "85123A",
        "description": "WHITE HANGING HEART T-LIGHT HOLDER",
        "quantity": 6,
        "invoice_date": "2010-12-01 08:26:00",
        "unit_price": 2.55,
        "customer_id": 17850,
        "country": "United Kingdom",
    }
    row.update(overrides)
    return row


def _frame(*rows: dict[str, Any]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=TRANSACTION_COLUMNS)


def test_valid_transaction_survives() -> None:
    result = preprocess_transactions(_frame(_transaction()))

    assert len(result) == 1
    assert result.loc[0, "invoice_no"] == "536365"


def test_cancellation_prefix_with_positive_quantity_is_excluded() -> None:
    result = preprocess_transactions(_frame(_transaction(invoice_no="C536365", quantity=6)))

    assert result.empty


def test_negative_quantity_without_cancellation_prefix_is_excluded() -> None:
    result = preprocess_transactions(_frame(_transaction(invoice_no="536365", quantity=-6)))

    assert result.empty


@pytest.mark.parametrize("quantity", [0, "invalid", np.nan, np.inf, -np.inf])
def test_invalid_quantity_is_excluded(quantity: object) -> None:
    result = preprocess_transactions(_frame(_transaction(quantity=quantity)))

    assert result.empty


@pytest.mark.parametrize("unit_price", [0, -1.0, "invalid", np.nan, np.inf, -np.inf])
def test_invalid_price_is_excluded(unit_price: object) -> None:
    result = preprocess_transactions(_frame(_transaction(unit_price=unit_price)))

    assert result.empty


def test_missing_customer_id_is_excluded() -> None:
    result = preprocess_transactions(_frame(_transaction(customer_id=None)))

    assert result.empty


def test_missing_description_survives() -> None:
    result = preprocess_transactions(_frame(_transaction(description=None)))

    assert len(result) == 1
    assert pd.isna(result.loc[0, "description"])


@pytest.mark.parametrize("invoice_date", [None, "not-a-date"])
def test_invalid_invoice_date_is_excluded(invoice_date: object) -> None:
    result = preprocess_transactions(_frame(_transaction(invoice_date=invoice_date)))

    assert result.empty


def test_exact_duplicate_is_removed() -> None:
    row = _transaction()

    result = preprocess_transactions(_frame(row, row.copy()))

    assert len(result) == 1


def test_preserve_all_duplicate_policy_keeps_exact_rows() -> None:
    row = _transaction()
    duplicate_policy = replace(
        DEFAULT_INDUSTRY_PROFILE.duplicate_policy,
        policy="preserve_all",
        applied_at="preprocessing.split_transactions",
    )
    profile = replace(DEFAULT_INDUSTRY_PROFILE, duplicate_policy=duplicate_policy)

    result = split_transactions(_frame(row, row.copy()), profile=profile)

    assert len(result.purchases) == 2
    assert result.report.duplicate_rows == 0


def test_duplicate_policy_precedes_return_classification() -> None:
    returned = _transaction(invoice_no="C536365", quantity=-2)
    transactions = _frame(returned, returned.copy())
    preserve_profile = replace(
        DEFAULT_INDUSTRY_PROFILE,
        duplicate_policy=replace(
            DEFAULT_INDUSTRY_PROFILE.duplicate_policy,
            policy="preserve_all",
            applied_at="preprocessing.split_transactions",
        ),
    )

    default = split_transactions(transactions)
    preserved = split_transactions(transactions, profile=preserve_profile)

    assert default.report.duplicate_rows == 1
    assert default.report.return_rows == 1
    assert len(default.returns) == 1
    assert preserved.report.duplicate_rows == 0
    assert preserved.report.return_rows == 2
    assert len(preserved.returns) == 2


def test_default_return_rules_store_return_quantities_as_magnitudes() -> None:
    transactions = _frame(
        _transaction(invoice_no="C536365", quantity=5),
        _transaction(invoice_no="536366", quantity=-3),
    )

    result = split_transactions(transactions)

    assert result.report.return_rows == 2
    assert result.returns["quantity"].tolist() == [5, 3]
    assert result.returns["unit_price"].tolist() == [2.55, 2.55]


def test_custom_return_rules_control_prefix_and_quantity_storage() -> None:
    return_rules = replace(
        DEFAULT_INDUSTRY_PROFILE.return_rules,
        cancellation_invoice_prefix="R",
        negative_quantity_is_return=True,
        stores_return_magnitude=False,
        description="R-prefixed invoices and negative quantities are returns stored as-is.",
    )
    profile = replace(DEFAULT_INDUSTRY_PROFILE, return_rules=return_rules)
    transactions = _frame(
        _transaction(invoice_no="R536365", quantity=5),
        _transaction(invoice_no="536366", quantity=-3),
        _transaction(invoice_no="C536367", quantity=4),
    )

    result = split_transactions(transactions, profile=profile)

    assert result.report.return_rows == 2
    assert result.report.eligible_purchase_rows == 1
    assert result.returns["invoice_no"].tolist() == ["R536365", "536366"]
    assert result.returns["quantity"].tolist() == [5, -3]
    assert result.purchases["invoice_no"].tolist() == ["C536367"]


def test_unrecognized_negative_quantity_is_reported_as_invalid_quantity() -> None:
    return_rules = replace(
        DEFAULT_INDUSTRY_PROFILE.return_rules,
        negative_quantity_is_return=False,
        description="Negative quantities are not returns.",
    )
    profile = replace(DEFAULT_INDUSTRY_PROFILE, return_rules=return_rules)

    result = split_transactions(
        _frame(_transaction(invoice_no="536365", quantity=-3)),
        profile=profile,
    )

    assert result.returns.empty
    assert result.report.return_rows == 0
    assert result.report.invalid_quantity_rows == 1
    assert result.report.eligible_purchase_rows == 0


def test_profile_taxonomy_must_match_report_fields_and_precedence() -> None:
    taxonomy = replace(
        RETAIL_ROW_DISPOSITION,
        precedence=(
            "missing_customer",
            "duplicate",
            *RETAIL_ROW_DISPOSITION.precedence[2:],
        ),
    )
    profile = replace(DEFAULT_INDUSTRY_PROFILE, row_disposition=taxonomy)

    with pytest.raises(ValueError, match="taxonomy is incompatible"):
        split_transactions(_frame(_transaction()), profile=profile)


def test_duplicate_source_must_align_with_analysis_rows() -> None:
    transactions = _frame(_transaction())

    with pytest.raises(ValueError, match="same number of rows"):
        split_transactions(
            transactions,
            duplicate_source=_frame(),
        )


def test_distinct_rows_sharing_invoice_number_survive() -> None:
    first = _transaction(stock_code="85123A")
    second = _transaction(stock_code="71053", description="WHITE METAL LANTERN")

    result = preprocess_transactions(_frame(first, second))

    assert len(result) == 2
    assert result["stock_code"].tolist() == ["85123A", "71053"]


def test_distinct_raw_values_are_not_deduplicated_after_numeric_coercion() -> None:
    first = _transaction(quantity="6")
    second = _transaction(quantity=6)

    result = preprocess_transactions(_frame(first, second))

    assert len(result) == 2


def test_input_dataframe_is_not_mutated() -> None:
    transactions = _frame(
        _transaction(quantity="6", invoice_date="2010-12-01 08:26:00"),
        _transaction(invoice_no="C536366", quantity=-1),
    )
    original = transactions.copy(deep=True)

    preprocess_transactions(transactions)

    assert_frame_equal(transactions, original)


def test_missing_required_columns_raise_value_error() -> None:
    transactions = _frame(_transaction()).drop(columns=["customer_id", "country"])

    with pytest.raises(ValueError, match=r"customer_id.*country"):
        preprocess_transactions(transactions)


def test_output_uses_canonical_schema_and_reset_index() -> None:
    transactions = _frame(
        _transaction(invoice_no="C536364"),
        _transaction(invoice_no="536365"),
    )
    transactions.index = [10, 20]
    transactions["unexpected"] = "ignored"

    result = preprocess_transactions(transactions)

    assert tuple(result.columns) == TRANSACTION_COLUMNS
    assert result.index.tolist() == [0]


def test_numeric_and_datetime_columns_are_normalized() -> None:
    transactions = _frame(
        _transaction(quantity="6", unit_price="2.55", invoice_date="2010-12-01 08:26:00")
    )

    result = preprocess_transactions(transactions)

    assert pd.api.types.is_numeric_dtype(result["quantity"])
    assert pd.api.types.is_numeric_dtype(result["unit_price"])
    assert pd.api.types.is_datetime64_any_dtype(result["invoice_date"])
