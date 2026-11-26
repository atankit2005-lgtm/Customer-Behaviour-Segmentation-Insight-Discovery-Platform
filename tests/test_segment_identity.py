from __future__ import annotations

import pandas as pd

from cbsi.app.pipeline import attach_segment_labels, filter_scored_customers
from cbsi.churn import (
    ABOVE_THRESHOLD_CATEGORY,
    BELOW_THRESHOLD_CATEGORY,
    PREDICTION_COLUMNS,
    build_segment_churn_summary,
)
from cbsi.features.customer import NUMERIC_FEATURE_COLUMNS
from cbsi.profiling import (
    NOISE_CLUSTER,
    NOISE_SEGMENT_LABEL,
    SUMMARY_COLUMNS,
    build_segment_insights,
)

DUPLICATE_LABEL = "Typical Customers"


def _predictions() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D", "E"],
            "actual_churn": [0, 1, 0, 0, 1],
            "churn_probability": [0.10, 0.90, 0.25, 0.75, 0.60],
            "churn_prediction": [0, 1, 0, 1, 1],
            "decision_category": [
                BELOW_THRESHOLD_CATEGORY,
                ABOVE_THRESHOLD_CATEGORY,
                BELOW_THRESHOLD_CATEGORY,
                ABOVE_THRESHOLD_CATEGORY,
                ABOVE_THRESHOLD_CATEGORY,
            ],
        },
        columns=PREDICTION_COLUMNS,
    )


def _profiled_customers() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D", "E"],
            "cluster": [10, 10, 20, 20, NOISE_CLUSTER],
        }
    )


def _segment_summary() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "cluster": [10, 20],
            "segment_label": [DUPLICATE_LABEL, DUPLICATE_LABEL],
        }
    )


def _summary_row(
    cluster: int,
    label: str,
    customer_count: int,
    customer_share: float,
    **indices: float,
) -> dict[str, object]:
    record: dict[str, object] = {
        "cluster": cluster,
        "segment_label": label,
        "description": f"Measured profile for cluster {cluster}.",
        "characteristics": ("measured characteristic",),
        "customer_count": customer_count,
        "customer_share": customer_share,
        "dominant_country": "United Kingdom",
        "dominant_country_share": 0.75,
        "monetary_total": 1000.0,
        "total_quantity_total": 500.0,
    }
    for feature in NUMERIC_FEATURE_COLUMNS:
        record[f"{feature}_mean"] = 10.0
        record[f"{feature}_median"] = 9.0
        record[f"{feature}_index"] = indices.get(feature, 1.0)
    return record


def test_duplicate_labels_remain_separate_churn_rows_with_separate_counts() -> None:
    result = build_segment_churn_summary(
        _predictions(), _profiled_customers(), _segment_summary()
    )

    duplicate_rows = result.loc[result["segment_label"].eq(DUPLICATE_LABEL)]
    assert duplicate_rows["cluster"].tolist() == [10, 20]
    assert duplicate_rows["customer_count"].tolist() == [2, 2]
    assert duplicate_rows["above_threshold_customer_count"].tolist() == [1, 1]
    noise = result.loc[result["cluster"].eq(NOISE_CLUSTER)].iloc[0]
    assert noise["segment_label"] == NOISE_SEGMENT_LABEL
    assert noise["customer_count"] == 1
    assert result["customer_count"].sum() == len(_predictions())


def test_cluster_identity_filter_distinguishes_duplicate_labels() -> None:
    scored = attach_segment_labels(
        _predictions(), _profiled_customers(), _segment_summary()
    )
    assert scored["cluster"].tolist() == [10, 10, 20, 20, NOISE_CLUSTER]
    assert scored.loc[scored["cluster"].eq(NOISE_CLUSTER), "segment_label"].item() == (
        NOISE_SEGMENT_LABEL
    )
    assert set(scored.loc[scored["cluster"].isin([10, 20]), "segment_label"]) == {
        DUPLICATE_LABEL
    }

    first = filter_scored_customers(scored, clusters=(10,))
    second = filter_scored_customers(scored, clusters=(20,))
    noise = filter_scored_customers(scored, clusters=(NOISE_CLUSTER,))
    by_label = filter_scored_customers(scored, segment_labels=(DUPLICATE_LABEL,))

    assert first["customer_id"].tolist() == ["A", "B"]
    assert second["customer_id"].tolist() == ["C", "D"]
    assert noise["customer_id"].tolist() == ["E"]
    assert by_label["customer_id"].tolist() == ["A", "B", "C", "D"]
    assert len(first) + len(second) + len(noise) == len(scored)


def test_duplicate_labels_remain_separate_business_insights() -> None:
    summary = pd.DataFrame(
        [
            _summary_row(
                10,
                DUPLICATE_LABEL,
                60,
                0.6,
                monetary=1.6,
                frequency=1.4,
                recency_days=0.6,
            ),
            _summary_row(
                20,
                DUPLICATE_LABEL,
                40,
                0.4,
                monetary=0.5,
                frequency=0.6,
                recency_days=1.5,
            ),
        ],
        columns=SUMMARY_COLUMNS,
    )

    insights = build_segment_insights(summary)

    assert insights["cluster"].tolist() == [10, 20]
    assert insights["segment_label"].tolist() == [DUPLICATE_LABEL, DUPLICATE_LABEL]
    assert insights["strategy_category"].tolist() == ["LOYALTY", "REACTIVATION"]
    assert insights["customer_share"].tolist() == [0.6, 0.4]
    assert insights.drop(columns=["cluster"]).duplicated().sum() == 0
