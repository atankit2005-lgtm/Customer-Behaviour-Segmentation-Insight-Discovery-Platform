from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
import pytest

import cbsi.churn.calibration as calibration
import cbsi.churn.models as churn_models
from cbsi.churn import (
    ABOVE_THRESHOLD_CATEGORY,
    BELOW_THRESHOLD_CATEGORY,
    CHURN_DATA_COLUMNS,
    CHURN_FEATURE_COLUMNS,
    DECISION_CATEGORIES,
    MIN_CALIBRATION_CLASS_SAMPLES,
    MIN_CALIBRATION_SAMPLES,
    RELIABILITY_BIN_COUNT,
    ChurnDataset,
    InsufficientClassDiversityError,
    TemporalChurnSplit,
    build_customer_overlap_summary,
    build_decision_distribution,
    compute_calibration_diagnostics,
    evaluate_churn_scores,
    fit_churn_model,
    fit_sigmoid_calibrator,
    predict_churn_probabilities,
    predict_churn_risk,
    predict_decision_probabilities,
    select_churn_threshold,
)


def _model_dataset(
    name: str,
    observation_end: str,
    prediction_end: str,
    *,
    offset: float = 0.0,
    rows: int = 60,
) -> ChurnDataset:
    records = []
    for index in range(rows):
        churned = int(index % 3 != 0)
        records.append(
            {
                "customer_id": f"{name}-{index:03d}",
                "recency_days": offset + (80 + index % 10 if churned else 5 + index % 3),
                "frequency": offset + (1 + index % 2 if churned else 8 + index % 4),
                "monetary": offset + (100 + index if churned else 1_000 + 10 * index),
                "total_quantity": offset + (10 + index if churned else 100 + index),
                "active_days": offset + (1 + index % 2 if churned else 6 + index % 3),
                "avg_order_value": offset + (50 + index if churned else 125 + index),
                "avg_items_per_invoice": offset + (2 + index % 3 if churned else 12 + index % 5),
                "unique_products": offset + (3 + index % 3 if churned else 20 + index % 5),
                "purchase_span_days": offset + (5 + index if churned else 100 + index),
                "churned": churned,
            }
        )
    return ChurnDataset(
        data=pd.DataFrame(records, columns=CHURN_DATA_COLUMNS),
        observation_end=pd.Timestamp(observation_end),
        prediction_end=pd.Timestamp(prediction_end),
        observation_transaction_count=rows * 3,
        prediction_transaction_count=rows,
    )


@pytest.fixture(scope="module")
def temporal_data() -> tuple[ChurnDataset, ChurnDataset, ChurnDataset]:
    return (
        _model_dataset("train", "2020-03-31", "2020-06-29"),
        _model_dataset("validation", "2020-06-29", "2020-09-27", offset=10.0),
        _model_dataset("test", "2020-09-27", "2020-12-26", offset=20.0),
    )


@pytest.fixture(scope="module")
def trained_model(temporal_data: tuple[ChurnDataset, ChurnDataset, ChurnDataset]):
    train, _, _ = temporal_data
    return fit_churn_model("logistic_regression", train)


@pytest.fixture(scope="module")
def fitted_calibrator(
    trained_model,
    temporal_data: tuple[ChurnDataset, ChurnDataset, ChurnDataset],
):
    _, validation, _ = temporal_data
    return fit_sigmoid_calibrator(trained_model, validation)


@dataclass(frozen=True)
class _CalibrationTrace:
    model: object
    calibrator: object
    coefficients: np.ndarray
    intercept: np.ndarray


@pytest.fixture(scope="module")
def calibration_trace(
    temporal_data: tuple[ChurnDataset, ChurnDataset, ChurnDataset],
) -> _CalibrationTrace:
    train, validation, _ = temporal_data
    model = fit_churn_model("logistic_regression", train)
    classifier = model.estimator.named_steps["classifier"]
    coefficients = classifier.coef_.copy()
    intercept = classifier.intercept_.copy()
    calibrator = fit_sigmoid_calibrator(model, validation)
    return _CalibrationTrace(model, calibrator, coefficients, intercept)


def _sigmoid_parameters(calibrator) -> tuple[float, float]:
    assert calibrator.estimator is not None
    fitted = calibrator.estimator.calibrated_classifiers_[0].calibrators[0]
    return float(fitted.a_), float(fitted.b_)


def _single_class(dataset: ChurnDataset, value: int = 0) -> ChurnDataset:
    return replace(dataset, data=dataset.data.assign(churned=value))


def test_calibrator_fits_on_validation_only_without_refitting_the_base_estimator(
    calibration_trace: _CalibrationTrace,
    temporal_data: tuple[ChurnDataset, ChurnDataset, ChurnDataset],
) -> None:
    _, validation, _ = temporal_data
    model = calibration_trace.model
    calibrator = calibration_trace.calibrator

    assert calibrator.available
    assert calibrator.sample_count == validation.customer_count
    assert calibrator.positive_count == int(validation.data["churned"].sum())
    assert calibrator.negative_count == int((1 - validation.data["churned"]).sum())

    assert calibrator.estimator is not None
    frozen = calibrator.estimator.calibrated_classifiers_[0].estimator
    assert frozen.estimator is model.estimator

    classifier = model.estimator.named_steps["classifier"]
    assert np.array_equal(calibration_trace.coefficients, classifier.coef_)
    assert np.array_equal(calibration_trace.intercept, classifier.intercept_)
    first, second = _sigmoid_parameters(calibrator)
    assert np.isfinite((first, second)).all()


def test_calibration_changes_scores_but_reuses_the_same_base_estimator(
    trained_model, fitted_calibrator, temporal_data
) -> None:
    _, validation, test = temporal_data
    raw_validation = predict_churn_probabilities(trained_model, validation)
    raw_test = predict_churn_probabilities(trained_model, test)
    calibrated_validation = predict_decision_probabilities(
        trained_model, fitted_calibrator, validation
    )
    calibrated_test = predict_decision_probabilities(
        trained_model, fitted_calibrator, test
    )

    assert not np.allclose(calibrated_validation, raw_validation)
    assert not np.allclose(calibrated_test, raw_test)
    assert calibrated_test.size == test.customer_count


def test_calibrator_fit_receives_only_validation_labels(
    trained_model, temporal_data, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, validation, _ = temporal_data
    recorded: list[np.ndarray] = []
    real_estimator = calibration.CalibratedClassifierCV

    class Spy(real_estimator):
        def fit(self, X, y, sample_weight=None, **kwargs):
            recorded.append(np.asarray(y).copy())
            return super().fit(X, y, sample_weight=sample_weight, **kwargs)

    monkeypatch.setattr(calibration, "CalibratedClassifierCV", Spy)

    fit_sigmoid_calibrator(trained_model, validation)

    assert len(recorded) == 1
    np.testing.assert_array_equal(recorded[0], validation.data["churned"].to_numpy())


def test_test_label_changes_do_not_alter_calibration_threshold_or_scores(
    trained_model, fitted_calibrator, temporal_data
) -> None:
    _, validation, test = temporal_data
    validation_scores = predict_decision_probabilities(
        trained_model, fitted_calibrator, validation
    )
    baseline_threshold = select_churn_threshold(
        validation_scores, validation.data["churned"].to_numpy()
    )
    parameters_before = _sigmoid_parameters(fitted_calibrator)
    baseline_test_scores = predict_decision_probabilities(
        trained_model, fitted_calibrator, test
    )

    flipped = replace(test, data=test.data.assign(churned=1 - test.data["churned"]))
    flipped_scores = predict_decision_probabilities(
        trained_model, fitted_calibrator, flipped
    )

    assert _sigmoid_parameters(fitted_calibrator) == parameters_before
    assert baseline_threshold == select_churn_threshold(
        validation_scores, validation.data["churned"].to_numpy()
    )
    np.testing.assert_array_equal(flipped_scores, baseline_test_scores)


def test_calibration_is_unavailable_for_small_or_single_class_validation(
    trained_model, temporal_data
) -> None:
    _, validation, _ = temporal_data

    small = replace(
        validation,
        data=validation.data.iloc[: MIN_CALIBRATION_SAMPLES - 1].copy(deep=True),
    )
    small_calibrator = fit_sigmoid_calibrator(trained_model, small)
    assert not small_calibrator.available
    assert small_calibrator.estimator is None
    assert f"at least {MIN_CALIBRATION_SAMPLES}" in (small_calibrator.reason or "")

    single = _single_class(validation)
    single_calibrator = fit_sigmoid_calibrator(trained_model, single)
    assert not single_calibrator.available
    assert "single target class" in (single_calibrator.reason or "")

    one_positive = validation.data.copy(deep=True)
    one_positive["churned"] = 0
    one_positive.loc[one_positive.index[0], "churned"] = 1
    sparse_calibrator = fit_sigmoid_calibrator(
        trained_model, replace(validation, data=one_positive)
    )
    assert not sparse_calibrator.available
    assert f"fewer than {MIN_CALIBRATION_CLASS_SAMPLES}" in (sparse_calibrator.reason or "")


def test_calibration_is_unavailable_for_constant_scores(
    trained_model, temporal_data, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, validation, _ = temporal_data
    monkeypatch.setattr(
        calibration,
        "predict_churn_probabilities",
        lambda model, dataset: np.full(dataset.customer_count, 0.5),
    )

    calibrator = fit_sigmoid_calibrator(trained_model, validation)

    assert not calibrator.available
    assert "constant" in (calibrator.reason or "")


def test_unavailable_calibration_falls_back_to_raw_uncalibrated_scores(
    trained_model, temporal_data
) -> None:
    _, validation, test = temporal_data
    calibrator = fit_sigmoid_calibrator(
        trained_model,
        replace(
            validation,
            data=validation.data.iloc[: MIN_CALIBRATION_SAMPLES - 1].copy(deep=True),
        ),
    )

    fallback = predict_decision_probabilities(trained_model, calibrator, test)
    raw = predict_churn_probabilities(trained_model, test)

    assert not calibrator.available
    assert calibrator.score_label == "uncalibrated model score"
    np.testing.assert_array_equal(fallback, raw)


def test_calibration_and_threshold_are_deterministic(
    trained_model, temporal_data
) -> None:
    _, validation, test = temporal_data
    first = fit_sigmoid_calibrator(trained_model, validation)
    second = fit_sigmoid_calibrator(trained_model, validation)

    first_threshold = select_churn_threshold(
        predict_decision_probabilities(trained_model, first, validation),
        validation.data["churned"].to_numpy(),
    )
    second_threshold = select_churn_threshold(
        predict_decision_probabilities(trained_model, second, validation),
        validation.data["churned"].to_numpy(),
    )

    assert _sigmoid_parameters(first) == _sigmoid_parameters(second)
    assert first_threshold == second_threshold
    np.testing.assert_array_equal(
        predict_decision_probabilities(trained_model, first, test),
        predict_decision_probabilities(trained_model, second, test),
    )


def test_threshold_maximizes_validation_f1() -> None:
    scores = np.array([0.1, 0.2, 0.3, 0.4])
    labels = np.array([0, 0, 1, 1])

    assert select_churn_threshold(scores, labels) == pytest.approx(0.3)


def test_threshold_breaks_f1_ties_on_higher_precision() -> None:
    scores = np.array([0.1, 0.4, 0.6, 0.9])
    labels = np.array([1, 0, 0, 1])

    # Thresholds 0.1 and 0.9 both reach F1 = 2/3; precision is 0.5 versus 1.0.
    assert select_churn_threshold(scores, labels) == pytest.approx(0.9)


def test_threshold_breaks_remaining_ties_on_the_higher_threshold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scores = np.array([0.2, 0.4, 0.6, 0.8])
    labels = np.array([1, 0, 1, 0])
    # Force every candidate to the same F1 and precision so only the final tie-breaker
    # (the higher threshold) decides. The metric seam is where the vectorized counts become
    # (F1, precision); distinct candidates cannot genuinely tie on both real metrics, so the
    # seam is stubbed to exercise that otherwise-unreachable branch.
    monkeypatch.setattr(
        churn_models,
        "_threshold_metric_arrays",
        lambda predicted, true_positive, positives: (
            np.full(predicted.shape, 0.5, dtype=float),
            np.full(predicted.shape, 0.5, dtype=float),
        ),
    )

    assert select_churn_threshold(scores, labels) == pytest.approx(0.8)


def test_threshold_matches_brute_force_reference() -> None:
    # The vectorized selector must agree bit-for-bit with a straightforward per-candidate
    # loop built on scikit-learn's binary metrics, including tie-breaking.
    from sklearn.metrics import f1_score as reference_f1
    from sklearn.metrics import precision_score as reference_precision

    def reference(scores: np.ndarray, labels: np.ndarray) -> float:
        candidates = np.unique(scores[(scores > 0) & (scores < 1)])
        best_threshold, best_key = 0.5, None
        for threshold in candidates:
            predictions = (scores >= threshold).astype(int)
            key = (
                float(reference_f1(labels, predictions, zero_division=0)),
                float(reference_precision(labels, predictions, zero_division=0)),
                float(threshold),
            )
            if best_key is None or key > best_key:
                best_key, best_threshold = key, float(threshold)
        return best_threshold

    rng = np.random.default_rng(11)
    for _ in range(60):
        size = int(rng.integers(4, 40))
        scores = rng.random(size)
        labels = (rng.random(size) < rng.uniform(0.1, 0.9)).astype(int)
        if labels.min() == labels.max():
            continue
        assert select_churn_threshold(scores, labels) == reference(scores, labels)


def test_threshold_is_permutation_invariant() -> None:
    scores = np.array([0.2, 0.3, 0.6, 0.9])
    labels = np.array([0, 1, 0, 1])
    order = np.array([3, 0, 2, 1])

    assert select_churn_threshold(scores, labels) == select_churn_threshold(
        scores[order], labels[order]
    )


@pytest.mark.parametrize(
    "value",
    [True, False, "0.5", None, float("nan"), float("inf"), 0.0, 1.0, -0.1, 1.1],
)
def test_threshold_rejects_invalid_values_with_value_error(value: object) -> None:
    scores = np.array([0.2, 0.4, 0.6, 0.8])
    labels = np.array([0, 1, 0, 1])

    with pytest.raises(ValueError):
        select_churn_threshold(scores, labels, default=value)  # type: ignore[arg-type]


def test_evaluation_threshold_rejects_invalid_values_with_value_error(
    temporal_data: tuple[ChurnDataset, ChurnDataset, ChurnDataset],
) -> None:
    _, _, test = temporal_data
    scores = np.full(test.customer_count, 0.5)

    with pytest.raises(ValueError):
        evaluate_churn_scores(test, scores, threshold=np.nan)
    with pytest.raises(ValueError):
        evaluate_churn_scores(test, scores, threshold="0.5")  # type: ignore[arg-type]


def test_threshold_requires_both_classes() -> None:
    with pytest.raises(InsufficientClassDiversityError, match="both target classes"):
        select_churn_threshold(np.array([0.2, 0.5, 0.8]), np.array([0, 0, 0]))


def _two_customer_dataset() -> ChurnDataset:
    data = pd.DataFrame(
        {
            "customer_id": ["A", "B"],
            **{column: [1.0, 1.0] for column in CHURN_FEATURE_COLUMNS},
            "churned": [0, 1],
        },
        columns=CHURN_DATA_COLUMNS,
    )
    return ChurnDataset(
        data=data,
        observation_end=pd.Timestamp("2020-03-31"),
        prediction_end=pd.Timestamp("2020-06-29"),
        observation_transaction_count=2,
        prediction_transaction_count=2,
    )


def test_diagnostics_report_brier_reliability_counts_and_empty_bins() -> None:
    dataset = _two_customer_dataset()

    diagnostics = compute_calibration_diagnostics(
        np.array([0.0, 1.0]), dataset, calibrated=True
    )

    assert diagnostics.calibrated
    assert diagnostics.sample_count == 2
    assert diagnostics.brier_score == pytest.approx(0.0)
    assert diagnostics.prevalence_baseline_brier == pytest.approx(0.25)
    assert diagnostics.reliability_bin_count == RELIABILITY_BIN_COUNT
    table = diagnostics.reliability
    assert table["customer_count"].sum() == 2
    assert table.loc[0, "customer_count"] == 1
    assert table.loc[0, "observed_positive_fraction"] == pytest.approx(0.0)
    assert table.loc[RELIABILITY_BIN_COUNT - 1, "observed_positive_fraction"] == pytest.approx(1.0)
    assert table.loc[1 : RELIABILITY_BIN_COUNT - 2, "mean_predicted_probability"].isna().all()
    assert table.loc[1 : RELIABILITY_BIN_COUNT - 2, "observed_positive_fraction"].isna().all()


def test_single_class_snapshots_raise_typed_errors_for_fit_and_evaluation(
    temporal_data: tuple[ChurnDataset, ChurnDataset, ChurnDataset],
) -> None:
    train, validation, test = temporal_data
    single_validation = _single_class(validation)
    single_test = _single_class(test, value=1)

    with pytest.raises(
        InsufficientClassDiversityError, match="training requires both target classes"
    ):
        fit_churn_model("logistic_regression", _single_class(train))
    with pytest.raises(
        InsufficientClassDiversityError, match="evaluation requires both target classes"
    ):
        churn_models.evaluate_churn_models(train, single_validation)
    with pytest.raises(
        InsufficientClassDiversityError, match="evaluation requires both target classes"
    ):
        evaluate_churn_scores(
            single_test, np.full(single_test.customer_count, 0.5), threshold=0.5
        )


def test_decision_categories_match_the_binary_prediction_at_the_threshold(
    trained_model, temporal_data
) -> None:
    _, _, test = temporal_data
    model = replace(trained_model, threshold=0.5)
    dataset = replace(test, data=test.data.iloc[:3].copy(deep=True))

    predictions = predict_churn_risk(
        model, dataset, probabilities=np.array([0.49, 0.50, 0.51])
    )

    assert predictions["decision_category"].tolist() == [
        BELOW_THRESHOLD_CATEGORY,
        ABOVE_THRESHOLD_CATEGORY,
        ABOVE_THRESHOLD_CATEGORY,
    ]
    assert predictions["churn_prediction"].tolist() == [0, 1, 1]


def test_decision_distribution_has_exactly_two_threshold_categories(
    trained_model, fitted_calibrator, temporal_data
) -> None:
    _, _, test = temporal_data
    scores = predict_decision_probabilities(trained_model, fitted_calibrator, test)
    model = replace(trained_model, threshold=0.5)
    predictions = predict_churn_risk(model, test, probabilities=scores)

    distribution = build_decision_distribution(predictions)

    assert distribution["decision_category"].tolist() == list(DECISION_CATEGORIES)
    assert distribution["count"].sum() == len(predictions)
    assert distribution["share"].sum() == pytest.approx(1.0)
    assert np.array_equal(
        predictions["churn_prediction"].eq(1).to_numpy(),
        predictions["decision_category"].eq(ABOVE_THRESHOLD_CATEGORY).to_numpy(),
    )


def _snapshot(ids: list[str], observation_end: str, prediction_end: str) -> ChurnDataset:
    data = pd.DataFrame(
        {
            "customer_id": ids,
            **{column: [1.0] * len(ids) for column in CHURN_FEATURE_COLUMNS},
            "churned": [0] * len(ids),
        },
        columns=CHURN_DATA_COLUMNS,
    )
    return ChurnDataset(
        data=data,
        observation_end=pd.Timestamp(observation_end),
        prediction_end=pd.Timestamp(prediction_end),
        observation_transaction_count=len(ids),
        prediction_transaction_count=len(ids),
    )


def test_customer_overlap_counts_and_shares_are_exact() -> None:
    split = TemporalChurnSplit(
        train=_snapshot(["A", "B", "C", "D"], "2020-03-31", "2020-06-29"),
        validation=_snapshot(["C", "D", "E"], "2020-06-29", "2020-09-27"),
        test=_snapshot(["A", "B", "C", "F", "G"], "2020-09-27", "2020-12-26"),
    )

    overlap = build_customer_overlap_summary(split)

    assert overlap["left_snapshot"].tolist() == ["Train", "Train", "Validation"]
    assert overlap["right_snapshot"].tolist() == ["Validation", "Test", "Test"]
    assert overlap["left_customers"].tolist() == [4, 4, 3]
    assert overlap["right_customers"].tolist() == [3, 5, 5]
    assert overlap["overlap_customers"].tolist() == [2, 3, 1]
    assert overlap["overlap_share_of_left"].tolist() == pytest.approx([0.5, 0.75, 1 / 3])
    assert overlap["overlap_share_of_right"].tolist() == pytest.approx([2 / 3, 0.6, 0.2])
