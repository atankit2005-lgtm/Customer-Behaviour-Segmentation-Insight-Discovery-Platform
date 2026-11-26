from __future__ import annotations

import pandas as pd
import pytest

from cbsi.app.pipeline import AnalysisConfig, analyze_transactions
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
