from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pandas as pd
import pytest

from cbsi.config import DEFAULT_INDUSTRY_PROFILE
from cbsi.data.canonical_commerce import (
    CUSTOMER_COLUMNS,
    DUPLICATE_DISPOSITION_COLUMNS,
    EXCLUDED_LINE_COLUMNS,
    LINE_DISPOSITION_COLUMNS,
    PRODUCT_COLUMNS,
    TRANSACTION_ENTITY_COLUMNS,
    TRANSACTION_LINE_COLUMNS,
    CanonicalValidationError,
    normalize_commerce,
    validate_canonical_commerce,
)
from cbsi.data.line_identity import build_canonical_line_identity_sidecar
from cbsi.data.schema import TRANSACTION_COLUMNS


def _preserve_all_profile():
    return replace(
        DEFAULT_INDUSTRY_PROFILE,
        duplicate_policy=replace(
            DEFAULT_INDUSTRY_PROFILE.duplicate_policy,
            policy="preserve_all",
            applied_at="canonical_commerce",
        ),
    )


def _commerce_rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "invoice_no": "I-1",
                "stock_code": "SKU-01",
                "description": "First product name",
                "quantity": 2,
                "invoice_date": pd.Timestamp("2022-01-01 10:00"),
                "unit_price": "1.23456",
                "customer_id": "0007",
                "country": "UK",
            },
            {
                "invoice_no": "I-1",
                "stock_code": "SKU-01",
                "description": "Alternative product name",
                "quantity": 1,
                "invoice_date": pd.Timestamp("2022-01-01 09:00"),
                "unit_price": "0.25",
                "customer_id": "0007",
                "country": "UK",
            },
            {
                "invoice_no": "I-2",
                "stock_code": "SKU-01",
                "description": "First product name",
                "quantity": -2,
                "invoice_date": pd.Timestamp("2022-01-02"),
                "unit_price": "1.25",
                "customer_id": "0007",
                "country": "UK",
            },
            {
                "invoice_no": "C-3",
                "stock_code": "SKU-02",
                "description": "Cancelled product",
                "quantity": 1,
                "invoice_date": pd.Timestamp("2022-01-03"),
                "unit_price": "3",
                "customer_id": "0007",
                "country": "UK",
            },
            {
                "invoice_no": "I-4",
                "stock_code": None,
                "description": "Anonymous service line",
                "quantity": 1,
                "invoice_date": pd.Timestamp("2022-01-04"),
                "unit_price": "5",
                "customer_id": None,
                "country": "UK",
            },
        ],
        columns=TRANSACTION_COLUMNS,
    )


def test_normalization_builds_customer_transaction_line_and_product_relations() -> None:
    rows = pd.concat([_commerce_rows(), _commerce_rows().iloc[[0]]], ignore_index=True)
    import_id = "a" * 64
    identity = build_canonical_line_identity_sidecar(
        import_id,
        rows,
        external_line_ids=("1", "2", "1", "1", "1", "3"),
    )

    canonical = normalize_commerce(
        import_id,
        rows,
        identity,
        external_line_ids=("1", "2", "1", "1", "1", "3"),
        profile=_preserve_all_profile(),
    )

    assert tuple(canonical.customers.columns) == CUSTOMER_COLUMNS
    assert tuple(canonical.transactions.columns) == TRANSACTION_ENTITY_COLUMNS
    assert tuple(canonical.transaction_lines.columns) == TRANSACTION_LINE_COLUMNS
    assert tuple(canonical.products.columns) == PRODUCT_COLUMNS
    assert tuple(canonical.excluded_lines.columns) == EXCLUDED_LINE_COLUMNS
    assert tuple(canonical.duplicate_dispositions.columns) == DUPLICATE_DISPOSITION_COLUMNS
    assert tuple(canonical.line_dispositions.columns) == LINE_DISPOSITION_COLUMNS
    assert tuple(canonical.engine_projection.columns) == TRANSACTION_COLUMNS
    pd.testing.assert_frame_equal(canonical.engine_projection, rows)

    assert canonical.customers["external_customer_id"].tolist() == ["0007"]
    assert canonical.customers["status"].tolist() == ["unknown"]
    transactions = canonical.transactions.set_index("external_transaction_id")
    assert set(transactions.index) == {"I-1", "I-2", "C-3", "I-4"}
    assert transactions.loc["I-1", "transaction_timestamp"] == pd.Timestamp(
        "2022-01-01 09:00"
    )
    assert transactions.loc["I-1", "transaction_type"] == "purchase"
    assert transactions.loc["I-1", "status"] == "unknown"
    assert transactions.loc["I-1", "currency"] == "unspecified"
    assert transactions.loc["I-1", "gross_amount"] == Decimal("5.1884")
    assert transactions.loc["I-1", "net_amount"] == Decimal("5.1884")
    assert transactions.loc["I-2", "transaction_type"] == "return"
    assert transactions.loc["I-2", "status"] == "returned"
    assert transactions.loc["I-2", "net_amount"] == Decimal("-2.5000")
    assert transactions.loc["C-3", "transaction_type"] == "cancellation"
    assert transactions.loc["C-3", "status"] == "cancelled"
    assert transactions.loc["C-3", "net_amount"] == Decimal("-3.0000")
    assert pd.isna(transactions.loc["I-4", "customer_id"])
    assert transactions.loc["I-4", "status"] == "unknown"

    lines = canonical.transaction_lines
    assert len(lines) == len(rows)
    assert lines["line_id"].is_unique
    assert set(lines["line_revenue_mode"]) == {"derived"}
    assert canonical.engine_projection.duplicated().sum() == 1
    assert len(canonical.duplicate_dispositions) == 1
    assert canonical.duplicate_dispositions["disposition"].tolist() == ["preserved_identical"]
    assert canonical.duplicate_dispositions["reference_line_id"].tolist() == [
        identity.line_ids[0]
    ]
    assert len(canonical.line_dispositions) == len(rows)
    assert canonical.line_dispositions.loc[4, "canonical_disposition"] == "anonymous_retained"
    assert lines["quantity"].ge(Decimal("0.0000")).all()
    assert lines.loc[
        lines["transaction_id"].eq(transactions.loc["I-2", "transaction_id"]),
        "quantity",
    ].tolist() == [Decimal("2.0000")]
    assert lines["import_id"].eq(import_id).all()

    products = canonical.products.set_index("external_product_id")
    assert products.loc["SKU-01", "name"] is None
    assert products.loc["SKU-01", "category"] is None
    assert products.loc["SKU-01", "type"] == "unknown"
    assert products.loc["SKU-01", "attributes"]["source_description_variants"] == [
        "Alternative product name",
        "First product name",
    ]
    assert canonical.transaction_lines["product_id"].isna().sum() == 1
    assert {
        finding.rule_id for finding in canonical.findings
    } == {"transaction_timestamp_conflict", "product_description_conflict"}
    timestamp_finding = next(
        finding
        for finding in canonical.findings
        if finding.rule_id == "transaction_timestamp_conflict"
    )
    assert timestamp_finding.affected_rows == 3
    validate_canonical_commerce(canonical, expected_line_ids=identity.line_ids)


def test_collapse_exact_reconciles_duplicates_and_retains_reference_line_id() -> None:
    rows = pd.concat([_commerce_rows(), _commerce_rows().iloc[[0]]], ignore_index=True)
    import_id = "a" * 64
    identity = build_canonical_line_identity_sidecar(
        import_id,
        rows,
        external_line_ids=("1", "2", "1", "1", "1", "3"),
    )

    canonical = normalize_commerce(
        import_id,
        rows,
        identity,
        external_line_ids=("1", "2", "1", "1", "1", "3"),
        profile=DEFAULT_INDUSTRY_PROFILE,
    )

    assert len(canonical.transaction_lines) == 5
    assert len(canonical.excluded_lines) == 1
    assert canonical.excluded_lines["line_id"].tolist() == [identity.line_ids[5]]
    assert canonical.excluded_lines["disposition"].tolist() == ["duplicate"]
    assert canonical.excluded_lines["reasons"].tolist() == [("collapsed_duplicate",)]
    assert canonical.excluded_lines["reference_line_id"].tolist() == [identity.line_ids[0]]
    assert canonical.duplicate_dispositions["disposition"].tolist() == ["collapsed_duplicate"]
    assert canonical.duplicate_dispositions["reference_line_id"].tolist() == [
        identity.line_ids[0]
    ]
    assert len(canonical.line_dispositions) == 6
    assert canonical.line_dispositions.loc[5, "analytical_disposition"] == "duplicate"
    assert canonical.line_dispositions.loc[5, "canonical_disposition"] == "collapsed_duplicate"
    transactions = canonical.transactions.set_index("external_transaction_id")
    assert transactions.loc["I-1", "gross_amount"] == Decimal("2.7192")
    assert transactions.loc["I-1", "net_amount"] == Decimal("2.7192")
    validate_canonical_commerce(canonical, expected_line_ids=identity.line_ids)


def test_invalid_required_values_are_excluded_but_remain_in_projection_and_identity() -> None:
    rows = pd.DataFrame(
        [
            {
                "invoice_no": "I-OK",
                "stock_code": "SKU",
                "description": "Valid",
                "quantity": 1,
                "invoice_date": pd.Timestamp("2022-01-01"),
                "unit_price": "2",
                "customer_id": "C-1",
                "country": "UK",
            },
            {
                "invoice_no": "I-BAD-DATE",
                "stock_code": "SKU",
                "description": "Bad date",
                "quantity": 1,
                "invoice_date": pd.NaT,
                "unit_price": "2",
                "customer_id": "C-1",
                "country": "UK",
            },
            {
                "invoice_no": "I-BAD-QTY",
                "stock_code": "SKU",
                "description": "Bad quantity",
                "quantity": "not numeric",
                "invoice_date": pd.Timestamp("2022-01-02"),
                "unit_price": "2",
                "customer_id": "C-1",
                "country": "UK",
            },
        ],
        columns=TRANSACTION_COLUMNS,
    )
    import_id = "b" * 64
    identity = build_canonical_line_identity_sidecar(import_id, rows)

    canonical = normalize_commerce(import_id, rows, identity)

    assert len(canonical.transaction_lines) == 1
    assert len(canonical.transactions) == 1
    assert len(canonical.excluded_lines) == 2
    assert set(canonical.excluded_lines["line_id"]) == set(identity.line_ids[1:])
    assert canonical.excluded_lines["reasons"].tolist() == [
        ("invalid_transaction_timestamp",),
        ("invalid_quantity",),
    ]
    assert len(canonical.engine_projection) == 3
    assert canonical.engine_projection.loc[1, "invoice_date"] is pd.NaT
    assert any(finding.rule_id == "canonical_line_excluded" for finding in canonical.findings)
    validate_canonical_commerce(canonical, expected_line_ids=identity.line_ids)


def test_zero_quantity_and_non_positive_price_rules_preserve_valid_returns() -> None:
    rows = pd.DataFrame(
        [
            {
                "invoice_no": "I-ZERO-QTY",
                "stock_code": "SKU",
                "description": "Zero qty",
                "quantity": 0,
                "invoice_date": pd.Timestamp("2022-01-01"),
                "unit_price": "2",
                "customer_id": "C-1",
                "country": "UK",
            },
            {
                "invoice_no": "I-ZERO-PRICE",
                "stock_code": "SKU",
                "description": "Zero price",
                "quantity": 2,
                "invoice_date": pd.Timestamp("2022-01-01"),
                "unit_price": "0",
                "customer_id": "C-1",
                "country": "UK",
            },
            {
                "invoice_no": "I-NEG-PRICE",
                "stock_code": "SKU",
                "description": "Negative price",
                "quantity": 1,
                "invoice_date": pd.Timestamp("2022-01-01"),
                "unit_price": "-5",
                "customer_id": "C-1",
                "country": "UK",
            },
            {
                "invoice_no": "I-RET-ZERO-PRICE",
                "stock_code": "SKU",
                "description": "Zero price return",
                "quantity": -2,
                "invoice_date": pd.Timestamp("2022-01-02"),
                "unit_price": "0",
                "customer_id": "C-1",
                "country": "UK",
            },
            {
                "invoice_no": "I-RET-NEG-PRICE",
                "stock_code": "SKU",
                "description": "Negative price return",
                "quantity": -2,
                "invoice_date": pd.Timestamp("2022-01-02"),
                "unit_price": "-1",
                "customer_id": "C-1",
                "country": "UK",
            },
            {
                "invoice_no": "I-RET-VALID",
                "stock_code": "SKU",
                "description": "Valid return",
                "quantity": -3,
                "invoice_date": pd.Timestamp("2022-01-03"),
                "unit_price": "2.50",
                "customer_id": "C-1",
                "country": "UK",
            },
        ],
        columns=TRANSACTION_COLUMNS,
    )
    import_id = "z" * 64
    identity = build_canonical_line_identity_sidecar(import_id, rows)

    canonical = normalize_commerce(import_id, rows, identity)

    assert set(canonical.transactions["external_transaction_id"]) == {
        "I-RET-ZERO-PRICE",
        "I-RET-VALID",
    }
    transactions = canonical.transactions.set_index("external_transaction_id")
    assert transactions.loc["I-RET-ZERO-PRICE", "currency"] == "unknown"
    assert transactions.loc["I-RET-ZERO-PRICE", "net_amount"] == Decimal("0.0000")
    assert transactions.loc["I-RET-VALID", "currency"] == "unspecified"
    assert transactions.loc["I-RET-VALID", "net_amount"] == Decimal("-7.5000")
    assert canonical.excluded_lines["reasons"].tolist() == [
        ("zero_quantity",),
        ("non_positive_unit_price",),
        ("non_positive_unit_price",),
        ("negative_unit_price",),
    ]

    no_neg_return = replace(
        DEFAULT_INDUSTRY_PROFILE,
        return_rules=replace(
            DEFAULT_INDUSTRY_PROFILE.return_rules,
            negative_quantity_is_return=False,
            description="Negative quantities are invalid rather than returns.",
        ),
    )
    strict = normalize_commerce(import_id, rows, identity, profile=no_neg_return)
    assert strict.transactions.empty
    assert strict.transaction_lines.empty
    assert len(strict.excluded_lines) == len(rows)
    assert ("non_positive_quantity", "non_positive_unit_price") in set(
        strict.excluded_lines["reasons"]
    )


def test_transaction_customer_and_line_type_conflicts_fail_explicitly() -> None:
    rows = _commerce_rows().iloc[:2].copy()
    rows.loc[1, "customer_id"] = "different-customer"
    identity = build_canonical_line_identity_sidecar("c" * 64, rows)

    with pytest.raises(CanonicalValidationError, match="multiple customer identities") as exc:
        normalize_commerce("c" * 64, rows, identity)
    assert exc.value.findings[0].severity == "blocking"
    assert exc.value.findings[0].example_rows == (2,)

    rows = _commerce_rows().iloc[:2].copy()
    rows.loc[1, "quantity"] = -1
    identity = build_canonical_line_identity_sidecar("d" * 64, rows)
    with pytest.raises(CanonicalValidationError, match="conflicting transaction types") as exc:
        normalize_commerce("d" * 64, rows, identity)
    assert exc.value.findings[0].severity == "blocking"
    assert exc.value.findings[0].example_rows == (2,)


def test_decimal_overflow_and_timezone_aware_timestamps_are_rejected() -> None:
    rows = _commerce_rows().iloc[:1].copy()
    rows.loc[0, "unit_price"] = "100000000000000"
    identity = build_canonical_line_identity_sidecar("e" * 64, rows)
    with pytest.raises(CanonicalValidationError, match="decimal\\(18,4\\) range"):
        normalize_commerce("e" * 64, rows, identity)

    rows = _commerce_rows().iloc[:1].copy()
    rows["invoice_date"] = rows["invoice_date"].astype("object")
    rows.at[0, "invoice_date"] = pd.Timestamp("2022-01-01", tz="UTC")
    identity = build_canonical_line_identity_sidecar("f" * 64, rows)
    with pytest.raises(CanonicalValidationError, match="timezone-naive"):
        normalize_commerce("f" * 64, rows, identity)


def test_entity_ids_are_import_scoped_and_validator_catches_broken_references() -> None:
    rows = _commerce_rows()
    first_id = "1" * 64
    second_id = "2" * 64
    first_identity = build_canonical_line_identity_sidecar(first_id, rows)
    second_identity = build_canonical_line_identity_sidecar(second_id, rows)
    first = normalize_commerce(first_id, rows, first_identity)
    second = normalize_commerce(second_id, rows, second_identity)

    assert set(first.customers["customer_id"]).isdisjoint(second.customers["customer_id"])
    assert set(first.transactions["transaction_id"]).isdisjoint(
        second.transactions["transaction_id"]
    )
    assert set(first.products["product_id"]).isdisjoint(second.products["product_id"])

    broken_tx = first.transaction_lines.copy(deep=True)
    broken_tx.loc[0, "transaction_id"] = "missing-transaction"
    with pytest.raises(ValueError, match="missing transaction"):
        validate_canonical_commerce(replace(first, transaction_lines=broken_tx))

    broken_cust = first.transactions.copy(deep=True)
    broken_cust.loc[0, "customer_id"] = "missing-customer"
    with pytest.raises(ValueError, match="missing customer"):
        validate_canonical_commerce(replace(first, transactions=broken_cust))

    broken_prod = first.transaction_lines.copy(deep=True)
    broken_prod.loc[0, "product_id"] = "missing-product"
    with pytest.raises(ValueError, match="missing product"):
        validate_canonical_commerce(replace(first, transaction_lines=broken_prod))

    bad_status = first.transactions.copy(deep=True)
    bad_status.loc[0, "status"] = None
    with pytest.raises(ValueError, match="status"):
        validate_canonical_commerce(replace(first, transactions=bad_status))
