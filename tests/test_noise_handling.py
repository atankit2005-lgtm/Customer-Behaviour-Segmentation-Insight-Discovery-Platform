from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.app import pipeline
from cbsi.app.pipeline import (
    AnalysisBundle,
    AnalysisConfig,
    attach_segment_labels,
    filter_scored_customers,
)
from cbsi.churn.analysis import SEGMENT_CHURN_COLUMNS, build_segment_churn_summary
from cbsi.features.customer import CUSTOMER_FEATURE_COLUMNS
from cbsi.profiling import (
    NOISE_CLUSTER,
    NOISE_SEGMENT_LABEL,
    build_segment_insights,
    build_segment_profiles,
)


def _customer_features() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "customer_id": "A",
                "recency_days": 20,
                "frequency": 8,
                "monetary": 800.0,
                "total_quantity": 80,
                "active_days": 6,
                "avg_order_value": 100.0,
                "avg_items_per_invoice": 10.0,
                "unique_products": 15,
                "purchase_span_days": 120,
                "tenure_days": 200,
                "return_rate": 0.1,
                "lifecycle_stage": "Active",
                "country": "United Kingdom",
            },
            {
                "customer_id": "B",
                "recency_days": 40,
                "frequency": 6,
                "monetary": 600.0,
                "total_quantity": 60,
                "active_days": 5,
                "avg_order_value": 100.0,
                "avg_items_per_invoice": 12.0,
                "unique_products": 12,
                "purchase_span_days": 100,
                "tenure_days": 180,
                "return_rate": 0.0,
                "lifecycle_stage": "Active",
                "country": "France",
            },
            {
                "customer_id": "C",
                "recency_days": 5,
                "frequency": 20,
                "monetary": 2500.0,
                "total_quantity": 300,
                "active_days": 18,
                "avg_order_value": 125.0,
                "avg_items_per_invoice": 15.0,
                "unique_products": 40,
                "purchase_span_days": 200,
                "tenure_days": 400,
                "return_rate": 0.05,
                "lifecycle_stage": "Active",
                "country": "United Kingdom",
            },
            {
                "customer_id": "D",
                "recency_days": 10,
                "frequency": 16,
                "monetary": 2000.0,
                "total_quantity": 220,
                "active_days": 14,
                "avg_order_value": 125.0,
                "avg_items_per_invoice": 14.0,
                "unique_products": 30,
                "purchase_span_days": 180,
                "tenure_days": 350,
                "return_rate": 0.02,
                "lifecycle_stage": "Active",
                "country": "Germany",
            },
            {
                "customer_id": "E",
                "recency_days": 300,
                "frequency": 1,
                "monetary": 25.0,
                "total_quantity": 2,
                "active_days": 1,
                "avg_order_value": 25.0,
                "avg_items_per_invoice": 2.0,
                "unique_products": 1,
                "purchase_span_days": 0,
                "tenure_days": 15,
                "return_rate": 0.0,
                "lifecycle_stage": "Dormant",
                "country": "Spain",
            },
            {
                "customer_id": "F",
                "recency_days": 350,
                "frequency": 2,
                "monetary": 900000.0,
                "total_quantity": 5000,
                "active_days": 2,
                "avg_order_value": 450000.0,
                "avg_items_per_invoice": 2500.0,
                "unique_products": 900,
                "purchase_span_days": 5,
                "tenure_days": 20,
                "return_rate": 0.0,
                "lifecycle_stage": "Dormant",
                "country": "Spain",
            },
        ],
        columns=CUSTOMER_FEATURE_COLUMNS,
    )


def _assignments() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D", "E", "F"],
            "cluster": [10, 10, 20, 20, NOISE_CLUSTER, NOISE_CLUSTER],
        }
    )


def _predictions(customer_ids: list[str] | None = None) -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D", "E", "F"],
            "actual_churn": [0, 1, 0, 0, 1, 0],
            "churn_probability": [0.2, 0.8, 0.5, 0.1, 0.9, 0.3],
            "churn_prediction": [0, 1, 1, 0, 1, 0],
            "decision_category": [
                "Below threshold",
                "At-or-above threshold",
                "At-or-above threshold",
                "Below threshold",
                "At-or-above threshold",
                "Below threshold",
            ],
        }
    )
    if customer_ids is not None:
        frame = frame.iloc[: len(customer_ids)].copy()
        frame["customer_id"] = customer_ids
    return frame


def test_noise_is_retained_in_customer_records_and_excluded_from_summary() -> None:
    profiles = build_segment_profiles(_customer_features(), _assignments())

    assert profiles.total_customers == 6
    assert profiles.assigned_customers == 4
    assert profiles.noise_count == 2
    assert profiles.noise_fraction == pytest.approx(2 / 6)
    assert profiles.noise_label == NOISE_SEGMENT_LABEL
    assert profiles.customers["customer_id"].tolist() == ["A", "B", "C", "D", "E", "F"]
    assert profiles.customers["cluster"].tolist() == [10, 10, 20, 20, -1, -1]

    assert profiles.summary["cluster"].tolist() == [10, 20]
    assert not profiles.summary["cluster"].eq(NOISE_CLUSTER).any()
    assert profiles.summary["customer_count"].sum() == profiles.assigned_customers
    assert profiles.summary["customer_count"].sum() + profiles.noise_count == len(
        profiles.customers
    )
    assert profiles.summary["customer_share"].sum() == pytest.approx(1.0)


def test_noise_does_not_change_non_noise_profiles_or_relative_baseline() -> None:
    features = _customer_features()
    assignments = _assignments()
    with_noise = build_segment_profiles(features, assignments)
    assigned_only = build_segment_profiles(features.iloc[:4], assignments.iloc[:4])

    assert_frame_equal(with_noise.summary, assigned_only.summary)
    assert assigned_only.noise_count == 0


def test_all_noise_customers_expose_a_clear_error() -> None:
    assignments = _assignments()
    assignments["cluster"] = NOISE_CLUSTER

    with pytest.raises(ValueError, match="No non-noise customer segments"):
        build_segment_profiles(_customer_features(), assignments)


def test_insights_reject_noise_rows_and_the_noise_label() -> None:
    summary = build_segment_profiles(_customer_features(), _assignments()).summary

    noise_row = summary.iloc[[0]].copy(deep=True)
    noise_row.loc[:, "cluster"] = NOISE_CLUSTER
    with pytest.raises(ValueError, match="DBSCAN noise must be excluded from segment insights"):
        build_segment_insights(pd.concat([summary, noise_row], ignore_index=True))

    labelled = summary.copy(deep=True)
    labelled.loc[0, "segment_label"] = NOISE_SEGMENT_LABEL
    with pytest.raises(ValueError, match="noise label must not be treated as a business segment"):
        build_segment_insights(labelled)


def test_segment_churn_summary_keeps_noise_as_a_separate_reconciled_row() -> None:
    profiles = build_segment_profiles(_customer_features(), _assignments())

    result = build_segment_churn_summary(
        _predictions(), profiles.customers, profiles.summary
    )

    assert result.columns.tolist() == list(SEGMENT_CHURN_COLUMNS)
    assert result["customer_count"].sum() == len(_predictions())
    assert result["segment_label"].iloc[-1] == NOISE_SEGMENT_LABEL
    assert result["segment_label"].tolist().count(NOISE_SEGMENT_LABEL) == 1
    noise = result.loc[result["segment_label"].eq(NOISE_SEGMENT_LABEL)].iloc[0]
    assert noise["customer_count"] == 2
    assert noise["above_threshold_customer_count"] == 1
    assert noise["cluster"] == NOISE_CLUSTER
    assert result["cluster"].iloc[-1] == NOISE_CLUSTER
    assert result["segment_label"].iloc[-1] == NOISE_SEGMENT_LABEL
    assert result["cluster"].iloc[:-1].is_monotonic_increasing


def test_segment_churn_rejects_noise_in_the_summary_and_coverage_gaps() -> None:
    profiles = build_segment_profiles(_customer_features(), _assignments())

    noise_row = profiles.summary.iloc[[0]].copy(deep=True)
    noise_row.loc[:, "cluster"] = NOISE_CLUSTER
    with pytest.raises(ValueError, match="must exclude DBSCAN noise"):
        build_segment_churn_summary(
            _predictions(),
            profiles.customers,
            pd.concat([profiles.summary, noise_row], ignore_index=True),
        )

    with pytest.raises(ValueError, match="exact customer coverage"):
        build_segment_churn_summary(
            _predictions(["A", "B", "C", "D", "E"]),
            profiles.customers,
            profiles.summary,
        )


def test_attach_segment_labels_preserves_noise_and_rejects_conflicts() -> None:
    profiles = build_segment_profiles(_customer_features(), _assignments())
    scored = attach_segment_labels(_predictions(), profiles.customers, profiles.summary)

    noise = scored.loc[scored["cluster"].eq(NOISE_CLUSTER)]
    assert noise["customer_id"].tolist() == ["E", "F"]
    assert noise["segment_label"].eq(NOISE_SEGMENT_LABEL).all()
    assert scored["segment_label"].notna().all()
    genuine_labels = set(profiles.summary["segment_label"])
    assert set(scored.loc[~scored["cluster"].eq(NOISE_CLUSTER), "segment_label"]) <= genuine_labels

    reduced = profiles.summary.loc[profiles.summary["cluster"].ne(10)]
    with pytest.raises(ValueError, match="Every non-noise scored customer"):
        attach_segment_labels(_predictions(), profiles.customers, reduced)

    noise_row = profiles.summary.iloc[[0]].copy(deep=True)
    noise_row.loc[:, "cluster"] = NOISE_CLUSTER
    noise_row.loc[:, "segment_label"] = NOISE_SEGMENT_LABEL
    with pytest.raises(ValueError, match="must not be merged into a normal segment label"):
        attach_segment_labels(
            _predictions(),
            profiles.customers,
            pd.concat([profiles.summary, noise_row], ignore_index=True),
        )


def test_explorer_filter_finds_noise_customers_by_their_explicit_label() -> None:
    profiles = build_segment_profiles(_customer_features(), _assignments())
    scored = attach_segment_labels(_predictions(), profiles.customers, profiles.summary)

    filtered = filter_scored_customers(scored, segment_labels=(NOISE_SEGMENT_LABEL,))

    assert filtered["customer_id"].tolist() == ["E", "F"]
    assert filtered["cluster"].eq(NOISE_CLUSTER).all()


def _force_dbscan_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    original = pipeline.select_best_clustering_result

    def forced(results: object, criteria: object = None) -> object:
        base = original(results, criteria=criteria)
        return replace(
            base,
            selected=replace(
                base.selected,
                model="dbscan",
                parameters={"eps": 1.0, "min_samples": 2},
            ),
        )

    monkeypatch.setattr(pipeline, "select_best_clustering_result", forced)


def test_pipeline_reconciles_dbscan_noise_without_losing_customers(
    app_transactions: pd.DataFrame,
    app_config: AnalysisConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _force_dbscan_selection(monkeypatch)
    config = replace(
        app_config,
        dbscan_eps_values=(1.0,),
        dbscan_min_samples_values=(2,),
    )
    bundle: AnalysisBundle = pipeline.analyze_transactions(app_transactions, config=config)

    current = bundle.current.profiles
    historical = bundle.historical.profiles
    assert current.noise_count >= 1
    assert historical.noise_count >= 1
    assert bundle.metadata.customer_count == current.total_customers

    for profiles in (current, historical):
        assert not profiles.summary["cluster"].eq(NOISE_CLUSTER).any()
        assert profiles.summary["customer_count"].sum() + profiles.noise_count == len(
            profiles.customers
        )

    scored = bundle.scored_customers
    assert len(scored) == len(bundle.predictions) == bundle.churn_split.test.customer_count
    assert scored["segment_label"].notna().all()
    assert scored["cluster"].eq(NOISE_CLUSTER).sum() == historical.noise_count
    assert scored["segment_label"].eq(NOISE_SEGMENT_LABEL).sum() == historical.noise_count
    assert set(scored.loc[~scored["cluster"].eq(NOISE_CLUSTER), "segment_label"]) <= set(
        historical.summary["segment_label"]
    )

    assert bundle.segment_churn["customer_count"].sum() == len(scored)
    assert bundle.segment_churn["segment_label"].iloc[-1] == NOISE_SEGMENT_LABEL


def test_share_denominator_is_assigned_non_noise_customers_and_preserves_noise_counts() -> None:
    profiles = build_segment_profiles(_customer_features(), _assignments())

    assert profiles.summary["customer_count"].tolist() == [2, 2]
    assert profiles.summary["customer_share"].tolist() == [0.5, 0.5]
    assert profiles.summary["customer_share"].sum() == pytest.approx(1.0)
    assert profiles.summary["customer_count"].sum() + profiles.noise_count == (
        profiles.total_customers
    )

    insights = build_segment_insights(profiles.summary)
    assert insights["customer_count"].tolist() == [2, 2]
    assert insights["customer_share"].tolist() == [0.5, 0.5]
    assert insights["customer_share"].sum() == pytest.approx(1.0)
    assert insights["customer_count"].sum() + profiles.noise_count == (
        profiles.total_customers
    )
