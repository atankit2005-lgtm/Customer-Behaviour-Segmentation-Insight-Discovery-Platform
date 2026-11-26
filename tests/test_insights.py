from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.features.customer import NUMERIC_FEATURE_COLUMNS
from cbsi.profiling import INSIGHT_COLUMNS, SUMMARY_COLUMNS, build_segment_insights


def _segment_record(
    cluster: int,
    label: str,
    *,
    customer_count: int = 100,
    customer_share: float = 1.0,
    **indices: float,
) -> dict[str, object]:
    record: dict[str, object] = {
        "cluster": cluster,
        "segment_label": label,
        "description": f"Measured profile for {label}.",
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


def _summary(*records: dict[str, object]) -> pd.DataFrame:
    if not records:
        return pd.DataFrame(columns=SUMMARY_COLUMNS)
    return pd.DataFrame(records, columns=SUMMARY_COLUMNS)


def _single_insight(**indices: float) -> pd.Series:
    summary = _summary(_segment_record(7, "Test Segment", **indices))
    return build_segment_insights(summary).iloc[0]


def test_high_value_frequent_recent_segment_uses_loyalty_strategy() -> None:
    insight = _single_insight(
        monetary=1.6,
        frequency=1.4,
        recency_days=0.6,
        unique_products=1.3,
    )

    assert insight["strategy_category"] == "LOYALTY"
    assert insight["priority"] == "High"
    assert insight["primary_objective"] == "Protect existing value"
    assert any(
        "Monetary value is above" in opportunity for opportunity in insight["key_opportunities"]
    )
    assert insight["recommended_kpis"] == (
        "monetary",
        "frequency",
        "recency_days",
        "avg_order_value",
    )


def test_high_value_less_recent_segment_uses_retention_strategy() -> None:
    insight = _single_insight(monetary=1.7, frequency=1.1, recency_days=1.5)

    assert insight["strategy_category"] == "RETENTION"
    assert insight["priority"] == "High"
    assert insight["primary_objective"] == "Protect existing value"
    assert any("Purchasing is less recent" in risk for risk in insight["key_risks"])
    assert "monetary index 1.70" in insight["rationale"].lower()
    assert "recency_days index 1.50" in insight["rationale"].lower()
    assert "less recent purchasing" in insight["rationale"].lower()


def test_low_value_infrequent_recent_segment_develops_frequency() -> None:
    insight = _single_insight(monetary=0.6, frequency=0.7, recency_days=0.6)

    assert insight["strategy_category"] == "VALUE_DEVELOPMENT"
    assert insight["priority"] == "Medium"
    assert insight["primary_objective"] == "Increase purchase frequency"
    assert any(
        "Purchasing is more recent" in opportunity for opportunity in insight["key_opportunities"]
    )
    assert any("Purchase frequency is below" in risk for risk in insight["key_risks"])
    assert "repeat_purchase_rate" in insight["recommended_kpis"]


def test_low_value_infrequent_inactive_segment_uses_low_cost_reactivation() -> None:
    insight = _single_insight(monetary=0.5, frequency=0.6, recency_days=1.6)

    assert insight["strategy_category"] == "REACTIVATION"
    assert insight["priority"] == "Medium"
    assert insight["primary_objective"] == "Reactivate inactive customers"
    assert any("low-cost reactivation" in action for action in insight["recommended_actions"])
    assert any("Purchasing is less recent" in risk for risk in insight["key_risks"])


def test_neutral_segment_uses_low_priority_engagement_strategy() -> None:
    insight = _single_insight()

    assert insight["strategy_category"] == "ENGAGEMENT"
    assert insight["priority"] == "Low"
    assert insight["primary_objective"] == "Maintain customer engagement"
    assert insight["key_opportunities"] == (
        "No strong relative opportunity signal; maintain baseline measurement.",
    )
    assert insight["key_risks"] == (
        "No strong relative risk signal; continue monitoring recency and frequency.",
    )


def test_neutral_engagement_rationale_states_no_threshold_and_single_band() -> None:
    insight = _single_insight()

    rationale = insight["rationale"]
    assert "no category threshold crossed among the category-driving indices" in rationale
    assert (
        "monetary index 1.00, frequency index 1.00 and recency index 1.00 are within "
        "the 0.80-1.20 band"
    ) in rationale
    assert "fallback descriptive category" in rationale
    assert "does not establish that engagement is the correct intervention" in rationale
    assert "These measured signals support" not in rationale
    assert "not evidence that the recommended actions change customer behaviour" in rationale


@pytest.mark.parametrize(
    ("indices", "outside_phrase", "within_phrase"),
    (
        (
            {"recency_days": 1.50},
            "recency index 1.50 is at or above the 1.20 upper threshold "
            "(less recent purchasing)",
            "monetary index 1.00 and frequency index 1.00 are within the 0.80-1.20 band",
        ),
        (
            {"recency_days": 1.20},
            "recency index 1.20 is at or above the 1.20 upper threshold "
            "(less recent purchasing)",
            "monetary index 1.00 and frequency index 1.00 are within the 0.80-1.20 band",
        ),
        (
            {"recency_days": 0.80},
            "recency index 0.80 is at or below the 0.80 lower threshold "
            "(more recent purchasing)",
            "monetary index 1.00 and frequency index 1.00 are within the 0.80-1.20 band",
        ),
        (
            {"recency_days": 0.50},
            "recency index 0.50 is at or below the 0.80 lower threshold "
            "(more recent purchasing)",
            "monetary index 1.00 and frequency index 1.00 are within the 0.80-1.20 band",
        ),
        (
            {"frequency": 1.50},
            "frequency index 1.50 is at or above the 1.20 upper threshold "
            "(above-average purchase frequency)",
            "monetary index 1.00 and recency index 1.00 are within the 0.80-1.20 band",
        ),
        (
            {"frequency": 1.20},
            "frequency index 1.20 is at or above the 1.20 upper threshold "
            "(above-average purchase frequency)",
            "monetary index 1.00 and recency index 1.00 are within the 0.80-1.20 band",
        ),
    ),
)
def test_engagement_rationale_reports_indices_outside_the_band(
    indices: dict[str, float], outside_phrase: str, within_phrase: str
) -> None:
    insight = _single_insight(**indices)

    assert insight["strategy_category"] == "ENGAGEMENT"
    rationale = insight["rationale"]
    assert outside_phrase in rationale
    assert within_phrase in rationale
    assert "no category threshold crossed" not in rationale
    assert "These measured signals support" not in rationale
    assert "fallback descriptive category" in rationale
    assert "does not establish that engagement is the correct intervention" in rationale


def test_engagement_rationale_uses_singular_neutral_wording_for_one_index() -> None:
    insight = _single_insight(frequency=1.50, recency_days=1.50)

    assert insight["strategy_category"] == "ENGAGEMENT"
    rationale = insight["rationale"]
    assert "frequency index 1.50" in rationale
    assert "recency index 1.50" in rationale
    assert "monetary index 1.00 is within the 0.80-1.20 band" in rationale
    assert "no category threshold crossed" not in rationale
    assert "These measured signals support" not in rationale


@pytest.mark.parametrize(
    ("indices", "category"),
    (
        ({"frequency": 0.79}, "VALUE_DEVELOPMENT"),
        ({"frequency": 0.80}, "VALUE_DEVELOPMENT"),
        ({"monetary": 0.79}, "VALUE_DEVELOPMENT"),
        ({"monetary": 0.80}, "VALUE_DEVELOPMENT"),
        ({"monetary": 1.20}, "LOYALTY"),
        ({"monetary": 1.21}, "LOYALTY"),
    ),
)
def test_low_frequency_and_off_band_monetary_cannot_reach_engagement(
    indices: dict[str, float], category: str
) -> None:
    insight = _single_insight(**indices)

    assert insight["strategy_category"] == category
    assert insight["strategy_category"] != "ENGAGEMENT"


def test_low_product_breadth_uses_cross_sell_strategy() -> None:
    insight = _single_insight(unique_products=0.7)

    assert insight["strategy_category"] == "CROSS_SELL"
    assert insight["priority"] == "Medium"
    assert insight["primary_objective"] == "Increase product breadth"
    assert any(
        opportunity.startswith("Product breadth has measurable room to develop")
        for opportunity in insight["key_opportunities"]
    )
    assert any(
        "unique_products index 0.70" in opportunity
        for opportunity in insight["key_opportunities"]
    )
    assert insight["recommended_kpis"] == (
        "unique_products",
        "avg_items_per_invoice",
        "monetary",
    )


def test_actions_are_concrete_non_empty_and_limited() -> None:
    scenarios = (
        {"monetary": 1.6, "frequency": 1.4, "recency_days": 0.6},
        {"monetary": 1.6, "recency_days": 1.4},
        {"frequency": 0.6, "recency_days": 1.4},
        {"monetary": 0.6, "frequency": 0.7, "recency_days": 0.6},
        {"unique_products": 0.7},
        {},
    )

    for scenario in scenarios:
        actions = _single_insight(**scenario)["recommended_actions"]
        assert 2 <= len(actions) <= 4
        assert all(isinstance(action, str) and action.strip() for action in actions)


def test_cluster_ids_do_not_determine_strategy() -> None:
    high = _segment_record(
        10,
        "High Behavior",
        customer_share=0.5,
        monetary=1.5,
        frequency=1.4,
        recency_days=0.6,
    )
    low = _segment_record(
        20,
        "Low Behavior",
        customer_share=0.5,
        monetary=0.5,
        frequency=0.6,
        recency_days=1.5,
    )
    original = build_segment_insights(_summary(high, low))

    high["cluster"] = 20
    low["cluster"] = 10
    swapped = build_segment_insights(_summary(high, low))

    behavior_columns = [column for column in INSIGHT_COLUMNS if column != "cluster"]
    original = original.sort_values("segment_label").loc[:, behavior_columns].reset_index(drop=True)
    swapped = swapped.sort_values("segment_label").loc[:, behavior_columns].reset_index(drop=True)
    assert_frame_equal(original, swapped)


def test_output_is_deterministic_and_sorted_without_mutating_input() -> None:
    summary = _summary(
        _segment_record(20, "Inactive", customer_share=0.5, frequency=0.6, recency_days=1.5),
        _segment_record(10, "Loyal", customer_share=0.5, monetary=1.5, frequency=1.4),
    )
    original = summary.copy(deep=True)

    first = build_segment_insights(summary)
    second = build_segment_insights(summary)

    assert first.columns.tolist() == list(INSIGHT_COLUMNS)
    assert first["cluster"].tolist() == [10, 20]
    assert_frame_equal(first, second)
    assert_frame_equal(summary, original)


def test_missing_required_column_is_rejected() -> None:
    summary = _summary(_segment_record(1, "Segment")).drop(columns=["monetary_index"])

    with pytest.raises(ValueError, match="missing required column.*monetary_index"):
        build_segment_insights(summary)


def test_empty_summary_is_rejected() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        build_segment_insights(_summary())


def test_non_finite_profile_metric_is_rejected() -> None:
    summary = _summary(_segment_record(1, "Segment"))
    summary.loc[0, "frequency_index"] = np.inf

    with pytest.raises(ValueError, match="numeric fields must be finite"):
        build_segment_insights(summary)


def test_invalid_customer_shares_are_rejected() -> None:
    summary = _summary(
        _segment_record(1, "One", customer_share=0.7),
        _segment_record(2, "Two", customer_share=0.4),
    )

    with pytest.raises(ValueError, match="shares must be in.*sum to 1"):
        build_segment_insights(summary)


def test_duplicate_clusters_are_rejected() -> None:
    summary = _summary(
        _segment_record(1, "One", customer_share=0.5),
        _segment_record(1, "Two", customer_share=0.5),
    )

    with pytest.raises(ValueError, match="clusters must be unique"):
        build_segment_insights(summary)


def test_invalid_cluster_and_customer_count_are_rejected() -> None:
    fractional_cluster = _summary(_segment_record(1, "Segment")).astype({"cluster": float})
    fractional_cluster.loc[0, "cluster"] = 1.5
    with pytest.raises(ValueError, match="cluster IDs must be integer"):
        build_segment_insights(fractional_cluster)

    invalid_count = _summary(_segment_record(1, "Segment", customer_count=0))
    with pytest.raises(ValueError, match="counts must be positive integers"):
        build_segment_insights(invalid_count)


@pytest.mark.parametrize(
    ("indices", "category", "phrases"),
    (
        (
            {"monetary": 1.7, "frequency": 1.0, "recency_days": 1.5},
            "RETENTION",
            (
                "monetary index 1.70",
                "above-average monetary value",
                "recency_days index 1.50",
                "less recent purchasing",
            ),
        ),
        (
            {"monetary": 1.6, "frequency": 1.4, "recency_days": 1.0},
            "LOYALTY",
            (
                "monetary index 1.60",
                "above-average monetary value",
                "frequency index 1.40",
                "above-average purchase frequency",
            ),
        ),
        (
            {"monetary": 0.5, "frequency": 0.6, "recency_days": 1.5},
            "REACTIVATION",
            (
                "frequency index 0.60",
                "below-average purchase frequency",
                "recency_days index 1.50",
                "less recent purchasing",
            ),
        ),
        (
            {"monetary": 0.6, "frequency": 0.7, "recency_days": 1.0},
            "VALUE_DEVELOPMENT",
            (
                "monetary index 0.60",
                "below-average monetary value",
                "frequency index 0.70",
                "below-average purchase frequency",
            ),
        ),
        (
            {"unique_products": 0.7},
            "CROSS_SELL",
            ("unique_products index 0.70", "below-average product breadth"),
        ),
        (
            {},
            "ENGAGEMENT",
            ("no category threshold crossed", "0.80-1.20 band"),
        ),
    ),
)
def test_rationale_cites_the_decisive_measured_signal(
    indices: dict[str, float], category: str, phrases: tuple[str, ...]
) -> None:
    insight = _single_insight(**indices)

    assert insight["strategy_category"] == category
    rationale = insight["rationale"]
    for phrase in phrases:
        assert phrase in rationale
    assert "descriptive association" in rationale
    assert "not evidence that the recommended actions change customer behaviour" in rationale


@pytest.mark.parametrize(
    "indices",
    (
        {"monetary": 1.7, "frequency": 1.0, "recency_days": 1.5},
        {"monetary": 1.6, "frequency": 1.4, "recency_days": 1.0},
        {"monetary": 0.5, "frequency": 0.6, "recency_days": 1.5},
        {"monetary": 0.6, "frequency": 0.7, "recency_days": 1.0},
        {"unique_products": 0.7},
    ),
)
def test_risks_and_opportunities_quote_measured_indices(indices: dict[str, float]) -> None:
    insight = _single_insight(**indices)

    for text in tuple(insight["key_risks"]) + tuple(insight["key_opportunities"]):
        if "No strong relative" not in text:
            assert "index " in text


@pytest.mark.parametrize(
    ("value", "category"),
    ((1.19, "ENGAGEMENT"), (1.20, "LOYALTY"), (1.21, "LOYALTY")),
)
def test_high_monetary_threshold_includes_exactly_1_20(
    value: float, category: str
) -> None:
    insight = _single_insight(monetary=value)

    assert insight["strategy_category"] == category
    assert ("above-average monetary value" in insight["rationale"]) is (value >= 1.20)


@pytest.mark.parametrize(
    ("value", "priority"),
    ((1.19, "Medium"), (1.20, "High"), (1.21, "High")),
)
def test_high_frequency_threshold_includes_exactly_1_20(
    value: float, priority: str
) -> None:
    insight = _single_insight(monetary=1.5, frequency=value)

    assert insight["strategy_category"] == "LOYALTY"
    assert insight["priority"] == priority
    assert (
        "above-average purchase frequency" in insight["rationale"]
    ) is (value >= 1.20)


@pytest.mark.parametrize(
    ("value", "category"),
    ((1.19, "LOYALTY"), (1.20, "RETENTION"), (1.21, "RETENTION")),
)
def test_high_recency_threshold_includes_exactly_1_20(
    value: float, category: str
) -> None:
    insight = _single_insight(monetary=1.5, recency_days=value)

    assert insight["strategy_category"] == category
    assert ("less recent purchasing" in insight["rationale"]) is (value >= 1.20)


@pytest.mark.parametrize(
    ("value", "category"),
    ((0.79, "VALUE_DEVELOPMENT"), (0.80, "VALUE_DEVELOPMENT"), (0.81, "ENGAGEMENT")),
)
def test_low_monetary_threshold_includes_exactly_0_80(
    value: float, category: str
) -> None:
    insight = _single_insight(monetary=value)

    assert insight["strategy_category"] == category
    assert (
        "below-average monetary value" in insight["rationale"]
    ) is (value <= 0.80)


@pytest.mark.parametrize(
    ("value", "category"),
    (
        (0.79, "VALUE_DEVELOPMENT"),
        (0.80, "VALUE_DEVELOPMENT"),
        (0.81, "ENGAGEMENT"),
    ),
)
def test_low_frequency_threshold_includes_exactly_0_80(
    value: float, category: str
) -> None:
    insight = _single_insight(frequency=value)

    assert insight["strategy_category"] == category
    assert (
        "below-average purchase frequency" in insight["rationale"]
    ) is (value <= 0.80)


@pytest.mark.parametrize(
    ("value", "category"),
    ((0.79, "CROSS_SELL"), (0.80, "CROSS_SELL"), (0.81, "ENGAGEMENT")),
)
def test_low_product_breadth_threshold_includes_exactly_0_80(
    value: float, category: str
) -> None:
    insight = _single_insight(unique_products=value)

    assert insight["strategy_category"] == category
    assert (
        "below-average product breadth" in insight["rationale"]
    ) is (value <= 0.80)


@pytest.mark.parametrize("value", (0.79, 0.80, 0.81))
def test_recent_purchase_opportunity_includes_exactly_0_80(value: float) -> None:
    insight = _single_insight(recency_days=value)
    opportunity = "Purchasing is more recent than the overall population"

    assert any(text.startswith(opportunity) for text in insight["key_opportunities"]) is (
        value <= 0.80
    )
