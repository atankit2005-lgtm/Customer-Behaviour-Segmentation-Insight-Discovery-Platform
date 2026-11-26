from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

from cbsi.churn.dataset import CHURN_TARGET_COLUMN, ChurnDataset
from cbsi.churn.models import FittedChurnModel, predict_churn_probabilities, validate_threshold
from cbsi.profiling.segments import NOISE_CLUSTER, NOISE_SEGMENT_LABEL

ABOVE_THRESHOLD_CATEGORY: Final[str] = "At-or-above threshold"
BELOW_THRESHOLD_CATEGORY: Final[str] = "Below threshold"
DECISION_CATEGORIES: Final[tuple[str, ...]] = (
    ABOVE_THRESHOLD_CATEGORY,
    BELOW_THRESHOLD_CATEGORY,
)
PREDICTION_COLUMNS: Final[tuple[str, ...]] = (
    "customer_id",
    "actual_churn",
    "churn_probability",
    "churn_prediction",
    "decision_category",
)
DECISION_DISTRIBUTION_COLUMNS: Final[tuple[str, ...]] = (
    "decision_category",
    "count",
    "share",
)
FEATURE_IMPORTANCE_COLUMNS: Final[tuple[str, ...]] = (
    "feature",
    "importance",
    "direction",
    "rank",
)
SEGMENT_CHURN_COLUMNS: Final[tuple[str, ...]] = (
    "cluster",
    "segment_label",
    "customer_count",
    "average_churn_probability",
    "churn_rate",
    "above_threshold_customer_count",
    "above_threshold_share",
)
SEGMENT_CHURN_NUMERIC_COLUMNS: Final[tuple[str, ...]] = (
    "customer_count",
    "average_churn_probability",
    "churn_rate",
    "above_threshold_customer_count",
    "above_threshold_share",
)


def predict_churn_risk(
    model: FittedChurnModel,
    dataset: ChurnDataset,
    *,
    probabilities: np.ndarray | None = None,
) -> pd.DataFrame:
    """Build deterministic customer-level scores, decisions and two decision categories.

    ``probabilities`` lets the caller supply calibrated test probabilities while keeping the
    same threshold. The binary prediction and the category are derived from the single frozen
    threshold, so ``churn_prediction == 1`` exactly matches the at-or-above category.
    """
    validate_threshold(model.threshold)
    if probabilities is None:
        scores = predict_churn_probabilities(model, dataset)
    else:
        scores = np.asarray(probabilities, dtype=float)
    predictions = (scores >= model.threshold).astype(int)
    decision_categories = np.where(
        scores >= model.threshold,
        ABOVE_THRESHOLD_CATEGORY,
        BELOW_THRESHOLD_CATEGORY,
    )
    result = pd.DataFrame(
        {
            "customer_id": dataset.data["customer_id"].to_numpy(copy=True),
            "actual_churn": dataset.data[CHURN_TARGET_COLUMN].to_numpy(dtype=int, copy=True),
            "churn_probability": scores,
            "churn_prediction": predictions,
            "decision_category": decision_categories,
        },
        columns=PREDICTION_COLUMNS,
    )
    _validate_predictions(result, dataset.customer_count)
    return result


def build_decision_distribution(predictions: pd.DataFrame) -> pd.DataFrame:
    """Count the two threshold-derived decision categories without re-banding scores."""
    _validate_predictions(predictions, len(predictions))
    counts = (
        predictions["decision_category"]
        .value_counts()
        .reindex(DECISION_CATEGORIES, fill_value=0)
        .astype(int)
    )
    result = counts.rename("count").rename_axis("decision_category").reset_index()
    result["share"] = result["count"] / len(predictions)
    return result.loc[:, list(DECISION_DISTRIBUTION_COLUMNS)]


def build_churn_feature_importance(model: FittedChurnModel) -> pd.DataFrame:
    """Rank native model importance values against the supervised feature schema."""
    classifier = model.estimator.named_steps["classifier"]
    if hasattr(classifier, "coef_"):
        signed = np.asarray(classifier.coef_, dtype=float)[0]
        importance = np.abs(signed)
        direction = np.where(signed >= 0, "increases_risk", "decreases_risk")
    elif hasattr(classifier, "feature_importances_"):
        importance = np.asarray(classifier.feature_importances_, dtype=float)
        direction = np.repeat("not_available", len(importance))
    else:
        raise ValueError("Selected churn model does not expose native feature importance")
    if len(importance) != len(model.feature_names):
        raise ValueError("Feature importance values must align with churn feature names")
    if not np.isfinite(importance).all() or (importance < 0).any():
        raise ValueError("Feature importance values must be finite and non-negative")

    result = pd.DataFrame(
        {
            "feature": model.feature_names,
            "importance": importance,
            "direction": direction,
        }
    )
    result = result.sort_values(
        ["importance", "feature"],
        ascending=[False, True],
        kind="stable",
    ).reset_index(drop=True)
    result["rank"] = np.arange(1, len(result) + 1)
    return result.loc[:, list(FEATURE_IMPORTANCE_COLUMNS)]


def build_segment_churn_summary(
    predictions: pd.DataFrame,
    profiled_customers: pd.DataFrame,
    segment_summary: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate scored customers by stable cluster identity.

    Display labels are descriptive and are not unique, so the cluster identifier is the
    aggregation key. Two clusters that share an identical label therefore keep separate
    rows. DBSCAN noise keeps its customer-level ``-1`` assignment and is aggregated under
    an explicit ``Noise / Unassigned`` row instead of being dropped from the scored cohort
    or treated as a genuine segment.
    """
    _validate_segment_inputs(predictions, profiled_customers, segment_summary)
    assignments = profiled_customers.loc[:, ["customer_id", "cluster"]].copy(deep=True)
    labels = segment_summary.loc[:, ["cluster", "segment_label"]].copy(deep=True)
    joined = predictions.merge(
        assignments,
        on="customer_id",
        how="left",
        sort=False,
        validate="one_to_one",
    ).merge(
        labels,
        on="cluster",
        how="left",
        sort=False,
        validate="many_to_one",
    )
    if len(joined) != len(predictions):
        raise ValueError("Every churn prediction must map to exactly one assignment")
    missing_label = joined["segment_label"].isna()
    is_noise = joined["cluster"].eq(NOISE_CLUSTER)
    if (missing_label & ~is_noise).any():
        raise ValueError("Every non-noise churn prediction must map to one segment label")
    if (is_noise & ~missing_label).any():
        raise ValueError("DBSCAN noise must not be merged into a normal segment label")
    joined.loc[missing_label, "segment_label"] = NOISE_SEGMENT_LABEL

    joined["is_above_threshold"] = joined["decision_category"].eq(ABOVE_THRESHOLD_CATEGORY)
    result = (
        joined.groupby(["cluster", "segment_label"], sort=True)
        .agg(
            customer_count=("customer_id", "size"),
            average_churn_probability=("churn_probability", "mean"),
            churn_rate=("actual_churn", "mean"),
            above_threshold_customer_count=("is_above_threshold", "sum"),
        )
        .reset_index()
    )
    result["cluster"] = result["cluster"].astype(int)
    result["above_threshold_customer_count"] = result[
        "above_threshold_customer_count"
    ].astype(int)
    result["above_threshold_share"] = (
        result["above_threshold_customer_count"] / result["customer_count"]
    )
    result["_is_noise"] = result["cluster"].eq(NOISE_CLUSTER)
    result = result.sort_values(
        ["_is_noise", "cluster"], kind="stable"
    ).drop(columns="_is_noise")
    result = result.loc[:, list(SEGMENT_CHURN_COLUMNS)]
    _validate_segment_output(result, len(predictions))
    return result


def _validate_predictions(predictions: pd.DataFrame, expected_customers: int) -> None:
    if predictions.columns.tolist() != list(PREDICTION_COLUMNS):
        raise ValueError("Churn predictions do not match the required schema")
    if len(predictions) != expected_customers:
        raise ValueError("Churn predictions must contain one row per evaluated customer")
    if predictions["customer_id"].isna().any() or predictions["customer_id"].duplicated().any():
        raise ValueError("Churn predictions require unique, non-missing customer IDs")
    probabilities = predictions["churn_probability"].to_numpy(dtype=float)
    if not np.isfinite(probabilities).all() or ((probabilities < 0) | (probabilities > 1)).any():
        raise ValueError("Churn probabilities must be finite and in [0, 1]")
    if not predictions["churn_prediction"].isin([0, 1]).all():
        raise ValueError("Churn predictions must be binary")
    if not predictions["actual_churn"].isin([0, 1]).all():
        raise ValueError("Actual churn values must be binary")
    if not predictions["decision_category"].isin(DECISION_CATEGORIES).all():
        raise ValueError("Churn decision categories must be valid")
    above = predictions["decision_category"].eq(ABOVE_THRESHOLD_CATEGORY)
    if not above.equals(predictions["churn_prediction"].eq(1)):
        raise ValueError("Decision categories must match the binary churn prediction exactly")


def _validate_segment_inputs(
    predictions: pd.DataFrame,
    profiled_customers: pd.DataFrame,
    segment_summary: pd.DataFrame,
) -> None:
    missing_prediction = [
        column for column in PREDICTION_COLUMNS if column not in predictions.columns
    ]
    if missing_prediction:
        raise ValueError(f"Churn predictions are missing required column(s): {missing_prediction}")
    if predictions.empty:
        raise ValueError("Churn predictions must not be empty")
    _validate_predictions(predictions.loc[:, list(PREDICTION_COLUMNS)], len(predictions))

    for frame, name, required in (
        (profiled_customers, "Profiled customers", ("customer_id", "cluster")),
        (segment_summary, "Segment summary", ("cluster", "segment_label")),
    ):
        missing = [column for column in required if column not in frame.columns]
        if missing:
            raise ValueError(f"{name} is missing required column(s): {missing}")
        if frame.empty:
            raise ValueError(f"{name} must not be empty")
    if (
        profiled_customers["customer_id"].isna().any()
        or profiled_customers["customer_id"].duplicated().any()
    ):
        raise ValueError("Profiled customer IDs must be unique and non-missing")
    if segment_summary["cluster"].duplicated().any():
        raise ValueError("Segment summary clusters must be unique")
    if segment_summary["cluster"].eq(NOISE_CLUSTER).any():
        raise ValueError("Segment summary must exclude DBSCAN noise")
    if segment_summary["segment_label"].eq(NOISE_SEGMENT_LABEL).any():
        raise ValueError("The DBSCAN noise label must not be treated as a business segment")
    if set(predictions["customer_id"]) != set(profiled_customers["customer_id"]):
        raise ValueError("Segment/churn join requires exact customer coverage")


def _validate_segment_output(summary: pd.DataFrame, expected_customers: int) -> None:
    if summary.columns.tolist() != list(SEGMENT_CHURN_COLUMNS):
        raise ValueError("Segment churn summary does not match the required schema")
    if summary["cluster"].duplicated().any():
        raise ValueError("Segment churn summary requires one row per cluster identity")
    if summary["cluster"].lt(NOISE_CLUSTER).any():
        raise ValueError("Segment churn clusters must be non-negative or the noise label -1")
    noise_rows = summary["cluster"].eq(NOISE_CLUSTER)
    noise_label_rows = summary["segment_label"].eq(NOISE_SEGMENT_LABEL)
    if not noise_rows.equals(noise_label_rows):
        raise ValueError("Only the noise cluster may use the noise segment label")
    if summary["customer_count"].sum() != expected_customers:
        raise ValueError("Segment churn summary must preserve exact customer coverage")
    numeric = summary.loc[:, list(SEGMENT_CHURN_NUMERIC_COLUMNS)].to_numpy(dtype=float)
    if not np.isfinite(numeric).all():
        raise ValueError("Segment churn summary values must be finite")
    for column in ("average_churn_probability", "churn_rate", "above_threshold_share"):
        if not summary[column].between(0, 1).all():
            raise ValueError(f"Segment churn summary {column} must be in [0, 1]")
