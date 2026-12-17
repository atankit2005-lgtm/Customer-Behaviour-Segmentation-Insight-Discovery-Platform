from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest

from cbsi.app.pipeline import AnalysisConfig, analyze_transactions
from cbsi.config import DEFAULT_INDUSTRY_PROFILE
from cbsi.data.schema import TRANSACTION_COLUMNS


def test_returns_reach_full_history_profiles_but_not_the_purchase_ledger(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig
) -> None:
    returned = pd.DataFrame(
        [
            {
                "invoice_no": "C-RET-1",
                "stock_code": "SKU-0-0",
                "description": "Returned product",
                "quantity": -5,
                "invoice_date": pd.Timestamp("2021-11-01"),
                "unit_price": 2.0,
                "customer_id": "U-000",
                "country": "United Kingdom",
            }
        ],
        columns=TRANSACTION_COLUMNS,
    )
    mixed = pd.concat([app_transactions, returned], ignore_index=True)

    bundle = analyze_transactions(mixed, config=app_config)

    assert bundle.metadata.quality.input_rows == len(mixed)
    assert bundle.metadata.quality.return_rows == 1
    assert bundle.metadata.quality.duplicate_rows == 0
    assert bundle.metadata.eligible_transaction_count == len(app_transactions)
    assert bundle.metadata.excluded_transaction_count == len(returned)

    current = bundle.current.profiles.customers.set_index("customer_id")
    assert current.loc["U-000", "return_rate"] == pytest.approx(0.5)
    assert {"tenure_days", "return_rate", "lifecycle_stage"}.issubset(current.columns)

    historical_cutoff = bundle.churn_split.test.observation_end
    assert pd.Timestamp("2021-11-01") > historical_cutoff
    historical = bundle.historical.profiles.customers.set_index("customer_id")
    assert historical.loc["U-000", "return_rate"] == pytest.approx(0.0)


def test_pipeline_uses_profile_duplicate_and_return_policies(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig
) -> None:
    duplicate = app_transactions.iloc[[0]].copy()
    custom_invoice = pd.DataFrame(
        [
            {
                "invoice_no": "C-PURCHASE-1",
                "stock_code": "SKU-1-CUSTOM",
                "description": "Custom-profile purchase",
                "quantity": 4,
                "invoice_date": pd.Timestamp("2021-06-30"),
                "unit_price": 1.5,
                "customer_id": "U-001",
                "country": "France",
            }
        ],
        columns=TRANSACTION_COLUMNS,
    )
    returned = pd.DataFrame(
        [
            {
                "invoice_no": "R-RET-1",
                "stock_code": "SKU-0-0",
                "description": "Returned product",
                "quantity": -5,
                "invoice_date": pd.Timestamp("2021-11-01"),
                "unit_price": 2.0,
                "customer_id": "U-000",
                "country": "United Kingdom",
            }
        ],
        columns=TRANSACTION_COLUMNS,
    )
    transactions = pd.concat(
        [app_transactions, duplicate, custom_invoice, returned],
        ignore_index=True,
    )
    profile = replace(
        DEFAULT_INDUSTRY_PROFILE,
        duplicate_policy=replace(
            DEFAULT_INDUSTRY_PROFILE.duplicate_policy,
            policy="preserve_all",
            applied_at="preprocessing.split_transactions",
        ),
        return_rules=replace(
            DEFAULT_INDUSTRY_PROFILE.return_rules,
            cancellation_invoice_prefix="R",
            stores_return_magnitude=False,
            description="R-prefixed invoices are returns stored with source quantity signs.",
        ),
    )

    duplicate_row = duplicate.iloc[0]
    bundle = analyze_transactions(
        transactions,
        config=replace(app_config, profile=profile),
    )

    assert bundle.metadata.quality.input_rows == len(transactions)
    assert bundle.metadata.quality.duplicate_rows == 0
    assert bundle.metadata.quality.return_rows == 1
    assert bundle.metadata.eligible_transaction_count == len(app_transactions) + 2
    assert bundle.metadata.customer_count == app_transactions["customer_id"].nunique()
    assert bundle.metadata.invoice_count == app_transactions["invoice_no"].nunique() + 1
    assert bundle.metadata.monetary_total == pytest.approx(
        (app_transactions["quantity"] * app_transactions["unit_price"]).sum()
        + duplicate_row["quantity"] * duplicate_row["unit_price"]
        + custom_invoice.loc[0, "quantity"] * custom_invoice.loc[0, "unit_price"]
    )
    assert bundle.metadata.total_quantity == pytest.approx(
        app_transactions["quantity"].sum()
        + duplicate_row["quantity"]
        + custom_invoice.loc[0, "quantity"]
    )
    u000_purchase_units = app_transactions.loc[
        app_transactions["customer_id"].eq("U-000"), "quantity"
    ].sum() + duplicate_row["quantity"]
    train_cutoff = bundle.churn_split.train.observation_end
    expected_train_observation_rows = int(
        app_transactions["invoice_date"].le(train_cutoff).sum()
    ) + int(duplicate_row["invoice_date"] <= train_cutoff)
    assert (
        bundle.churn_split.train.observation_transaction_count
        == expected_train_observation_rows
    )
    assert bundle.current.profiles.customers.set_index("customer_id").loc[
        "U-000", "return_rate"
    ] == pytest.approx(5 / u000_purchase_units)
    returns = bundle.eda.purchase_return.set_index("scope").loc["Usable returns"]
    assert returns["units"] == -5
    assert returns["value"] == -10
    monthly_returns = bundle.eda.monthly_activity
    assert monthly_returns.loc[monthly_returns["return_rows"].gt(0), "returned_units"].sum() == -5


def test_pipeline_uses_raw_duplicate_identity_after_ingestion_normalization(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig
) -> None:
    duplicate = app_transactions.iloc[[0]].copy()
    transactions = pd.concat([app_transactions, duplicate], ignore_index=True)
    duplicate_source = transactions.copy(deep=True)
    original_quantity = duplicate_source.loc[0, "quantity"]
    duplicate_source["quantity"] = duplicate_source["quantity"].astype(object)
    duplicate_source.loc[len(duplicate_source) - 1, "quantity"] = (
        f"{float(original_quantity):g}.0"
    )

    bundle = analyze_transactions(
        transactions,
        config=app_config,
        duplicate_source=duplicate_source,
    )

    assert bundle.metadata.quality.input_rows == len(transactions)
    assert bundle.metadata.quality.duplicate_rows == 0
    assert bundle.metadata.eligible_transaction_count == len(transactions)
