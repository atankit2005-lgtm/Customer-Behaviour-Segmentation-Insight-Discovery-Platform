"""Temporal subscription churn model training and baseline evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

_BLOCKED_FEATURE_PARTS = (
    "label",
    "target",
    "churn",
    "cancel",
    "termination",
    "effective_end",
    "recovered",
    "prediction_end",
    "observation_end",
    "future",
    "outcome",
    "customer_id",
    "subscription_id",
)


@dataclass(frozen=True)
class ChurnModelEvaluation:
    status: str
    reason: str | None
    model: Any | None
    feature_names: tuple[str, ...]
    train_rows: int
    test_rows: int
    train_end: pd.Timestamp | None
    test_start: pd.Timestamp | None
    metrics: pd.DataFrame


def train_evaluate_subscription_churn(
    dataset: pd.DataFrame,
    *,
    min_train_rows: int = 30,
    min_test_rows: int = 10,
) -> ChurnModelEvaluation:
    """Train logistic regression only on chronological customer snapshots with a prior baseline.

    Required fields: customer_id, observation_cutoff, label, plus at least one numeric feature.
    Identifier/outcome/future columns are excluded by name. The function returns a clear
    insufficient-data result instead of fitting on random or overlapping snapshots.
    """
    required = {"customer_id", "observation_cutoff", "label"}
    missing = required - set(dataset.columns)
    if missing:
        return _unavailable(f"Missing required fields: {', '.join(sorted(missing))}")
    frame = dataset.copy()
    frame["observation_cutoff"] = pd.to_datetime(frame["observation_cutoff"], errors="coerce")
    frame = frame.dropna(subset=["customer_id", "observation_cutoff", "label"])
    frame["label"] = pd.to_numeric(frame["label"], errors="coerce")
    frame = frame.loc[frame["label"].isin([0, 1])].sort_values("observation_cutoff")
    feature_names = tuple(
        column
        for column in frame.columns
        if column not in required
        and pd.api.types.is_numeric_dtype(frame[column])
        and not any(part in column.casefold() for part in _BLOCKED_FEATURE_PARTS)
    )
    if not feature_names:
        return _unavailable("No numeric, non-outcome features are available", train=frame)
    dates = sorted(frame["observation_cutoff"].unique())
    if len(dates) < 2:
        return _unavailable(
            "At least two distinct observation dates are required for temporal evaluation",
            feature_names,
            frame,
        )
    split_index = max(1, min(len(dates) - 1, int(len(dates) * 0.8)))
    train_end = pd.Timestamp(dates[split_index - 1])
    test_start = pd.Timestamp(dates[split_index])
    train = frame.loc[frame["observation_cutoff"].le(train_end)]
    test = frame.loc[frame["observation_cutoff"].ge(test_start)]
    if len(train) < min_train_rows or len(test) < min_test_rows:
        return _unavailable(
            f"Insufficient chronological samples: train={len(train)} (minimum {min_train_rows}), "
            f"test={len(test)} (minimum {min_test_rows})",
            feature_names,
            train,
            test,
            train_end,
            test_start,
        )
    if train["label"].nunique() != 2:
        return _unavailable(
            "Training window must contain both churn classes",
            feature_names,
            train,
            test,
            train_end,
            test_start,
        )
    if test["label"].nunique() != 2:
        return _unavailable(
            "Test window must contain both churn classes for discrimination metrics",
            feature_names,
            train,
            test,
            train_end,
            test_start,
        )
    x_train, x_test = train.loc[:, feature_names], test.loc[:, feature_names]
    y_train, y_test = train["label"].astype(int), test["label"].astype(int)
    baseline = make_pipeline(SimpleImputer(strategy="median"), DummyClassifier(strategy="prior"))
    model = make_pipeline(
        SimpleImputer(strategy="median", add_indicator=True),
        StandardScaler(),
        LogisticRegression(class_weight="balanced", max_iter=1000, random_state=7),
    )
    baseline.fit(x_train, y_train)
    model.fit(x_train, y_train)
    records: list[dict[str, object]] = []
    for name, estimator in (("prior_baseline", baseline), ("logistic_regression", model)):
        scores = estimator.predict_proba(x_test)[:, 1]
        predictions = estimator.predict(x_test)
        records.append(
            {
                "model": name,
                "roc_auc": float(roc_auc_score(y_test, scores)),
                "average_precision": float(average_precision_score(y_test, scores)),
                "balanced_accuracy": float(balanced_accuracy_score(y_test, predictions)),
                "precision": float(precision_score(y_test, predictions, zero_division=0)),
                "recall": float(recall_score(y_test, predictions, zero_division=0)),
                "accuracy": float(accuracy_score(y_test, predictions)),
                "test_positive_rate": float(y_test.mean()),
            }
        )
    return ChurnModelEvaluation(
        "trained",
        None,
        model,
        feature_names,
        len(train),
        len(test),
        train_end,
        test_start,
        pd.DataFrame(records),
    )


def _unavailable(
    reason: str,
    feature_names: tuple[str, ...] = (),
    train: pd.DataFrame | None = None,
    test: pd.DataFrame | None = None,
    train_end: pd.Timestamp | None = None,
    test_start: pd.Timestamp | None = None,
) -> ChurnModelEvaluation:
    return ChurnModelEvaluation(
        "unavailable",
        reason,
        None,
        feature_names,
        len(train) if train is not None else 0,
        len(test) if test is not None else 0,
        train_end,
        test_start,
        pd.DataFrame(),
    )
