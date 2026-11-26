from __future__ import annotations

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.churn import (
    CHURN_DATA_COLUMNS,
    CHURN_FEATURE_COLUMNS,
    build_churn_dataset,
    build_temporal_churn_split,
)
from cbsi.clustering.preprocessing import CLUSTERING_FEATURES
from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.features.customer import NUMERIC_FEATURE_COLUMNS, build_customer_features


def _transaction(invoice_no: str, customer_id: str, invoice_date: str) -> dict[str, object]:
    return {
        "invoice_no": invoice_no,
        "stock_code": f"SKU-{invoice_no}",
        "description": "Product",
        "quantity": 1,
        "invoice_date": pd.Timestamp(invoice_date),
        "unit_price": 10.0,
        "customer_id": customer_id,
        "country": "United Kingdom",
    }


def _boundary_transactions() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _transaction("A-1", "A", "2021-01-01"),
            _transaction("B-1", "B", "2021-02-01"),
            _transaction("A-2", "A", "2021-03-31"),
            _transaction("K-1", "C", "2021-04-01"),
            _transaction("A-3", "A", "2021-06-29"),
        ],
        columns=TRANSACTION_COLUMNS,
    )


def _split_transactions() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _transaction("A-1", "A", "2021-01-01"),
            _transaction("B-1", "B", "2021-01-02"),
            _transaction("A-2", "A", "2021-04-20"),
            _transaction("K-1", "C", "2021-05-01"),
            _transaction("A-3", "A", "2021-07-20"),
            _transaction("D-1", "D", "2021-08-01"),
            _transaction("A-4", "A", "2021-10-20"),
            _transaction("E-1", "E", "2021-12-31"),
        ],
        columns=TRANSACTION_COLUMNS,
    )


def test_churn_snapshot_features_equal_explicit_as_of_features() -> None:
    transactions = _boundary_transactions()
    dataset = build_churn_dataset(transactions, "2021-03-31")
    observation = transactions.loc[
        transactions["invoice_date"].le(dataset.observation_end)
    ]
    expected = build_customer_features(
        observation, as_of=dataset.observation_end + pd.Timedelta(days=1)
    )
    columns = ["customer_id", *CHURN_FEATURE_COLUMNS]

    assert_frame_equal(dataset.data.loc[:, columns], expected.loc[:, columns])


def test_churn_snapshot_recency_matches_cutoff_arithmetic() -> None:
    dataset = build_churn_dataset(_boundary_transactions(), "2021-03-31")
    features = dataset.data.set_index("customer_id")

    assert features.loc["A", "recency_days"] == 1
    assert features.loc["B", "recency_days"] == 59
    assert "C" not in features.index


def test_each_temporal_snapshot_recomputes_its_own_cutoff_features() -> None:
    transactions = _split_transactions()
    split = build_temporal_churn_split(transactions)
    columns = ["customer_id", *CHURN_FEATURE_COLUMNS]

    for dataset in (split.train, split.validation, split.test):
        observation = transactions.loc[
            transactions["invoice_date"].le(dataset.observation_end)
        ]
        expected = build_customer_features(
            observation, as_of=dataset.observation_end + pd.Timedelta(days=1)
        )
        assert_frame_equal(dataset.data.loc[:, columns], expected.loc[:, columns])


def test_extended_features_stay_descriptive_and_out_of_model_inputs() -> None:
    dataset = build_churn_dataset(_boundary_transactions(), "2021-03-31")

    assert set(CLUSTERING_FEATURES) == set(NUMERIC_FEATURE_COLUMNS)
    assert "lifecycle_stage" not in CLUSTERING_FEATURES
    assert "return_rate" not in CLUSTERING_FEATURES
    assert "tenure_days" not in CLUSTERING_FEATURES
    assert tuple(CHURN_FEATURE_COLUMNS) == NUMERIC_FEATURE_COLUMNS
    assert "lifecycle_stage" not in CHURN_DATA_COLUMNS
    assert "tenure_days" not in dataset.data.columns


def test_extended_features_are_available_on_the_customer_profile_frame() -> None:
    dataset = build_churn_dataset(_boundary_transactions(), "2021-03-31")

    assert "tenure_days" not in dataset.data.columns
    features = build_customer_features(
        _boundary_transactions().loc[
            _boundary_transactions()["invoice_date"].le(dataset.observation_end)
        ],
        as_of=dataset.observation_end + pd.Timedelta(days=1),
    )
    assert {"tenure_days", "return_rate", "lifecycle_stage"}.issubset(features.columns)
    assert features.set_index("customer_id").loc["A", "tenure_days"] == 90


def test_snapshot_as_of_is_restricted_to_the_observation_window() -> None:
    dataset = build_churn_dataset(_boundary_transactions(), "2021-03-31")

    with pytest.raises(ValueError, match="later than at least one eligible purchase"):
        build_customer_features(
            _boundary_transactions().loc[
                _boundary_transactions()["invoice_date"].le(dataset.observation_end)
            ],
            as_of=pd.Timestamp("2020-12-31"),
        )
