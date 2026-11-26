from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator

from cbsi.churn.dataset import CHURN_FEATURE_COLUMNS, CHURN_TARGET_COLUMN, ChurnDataset
from cbsi.churn.models import ChurnMetrics, FittedChurnModel, predict_churn_probabilities

CALIBRATION_METHOD: Final[str] = "sigmoid"
MIN_CALIBRATION_SAMPLES: Final[int] = 30
MIN_CALIBRATION_CLASS_SAMPLES: Final[int] = 10
RELIABILITY_BIN_COUNT: Final[int] = 10
RELIABILITY_COLUMNS: Final[tuple[str, ...]] = (
    "bin_index",
    "bin_lower",
    "bin_upper",
    "customer_count",
    "mean_predicted_probability",
    "observed_positive_fraction",
)


@dataclass(frozen=True)
class SigmoidCalibrator:
    """Platt (sigmoid) calibrator fitted on validation scores and labels only.

    The wrapped estimator is never refitted after calibration: the base estimator keeps exactly
    the parameters learned on the training snapshot. When ``available`` is false the calibrator
    is absent and callers must fall back to raw, explicitly uncalibrated model scores.
    """

    available: bool
    reason: str | None
    estimator: CalibratedClassifierCV | None = field(repr=False, compare=False)
    sample_count: int
    positive_count: int
    negative_count: int

    @property
    def status(self) -> str:
        return "Available" if self.available else "Unavailable"

    @property
    def score_label(self) -> str:
        return "calibrated probability" if self.available else "uncalibrated model score"

    @property
    def score_label_plural(self) -> str:
        return "calibrated probabilities" if self.available else "uncalibrated model scores"


@dataclass(frozen=True)
class CalibrationDiagnostics:
    """Brier score, prevalence baseline, and one reliability table for a scored snapshot."""

    calibrated: bool
    sample_count: int
    positive_prevalence: float
    brier_score: float
    prevalence_baseline_brier: float
    reliability_bin_count: int
    reliability: pd.DataFrame = field(repr=False, compare=False)


@dataclass(frozen=True)
class ChurnDecision:
    """Frozen decision policy plus its validation/test diagnostics."""

    calibrator: SigmoidCalibrator = field(repr=False, compare=False)
    threshold: float
    threshold_policy: str
    validation_metrics: ChurnMetrics
    test_metrics: ChurnMetrics
    validation_diagnostics: CalibrationDiagnostics = field(repr=False, compare=False)
    test_diagnostics: CalibrationDiagnostics = field(repr=False, compare=False)

    @property
    def calibrated(self) -> bool:
        return self.calibrator.available

    @property
    def status(self) -> str:
        return self.calibrator.status

    @property
    def reason(self) -> str | None:
        return self.calibrator.reason

    @property
    def score_label(self) -> str:
        return self.calibrator.score_label

    @property
    def score_label_plural(self) -> str:
        return self.calibrator.score_label_plural


def fit_sigmoid_calibrator(
    model: FittedChurnModel,
    validation: ChurnDataset,
) -> SigmoidCalibrator:
    """Fit a Platt sigmoid on validation probabilities and labels only.

    The base estimator is wrapped frozen, so fitting the calibrator cannot alter its learned
    parameters. Unsuitable validation (too few rows, a single class, too few rows in one class,
    or constant scores) returns an explicit unavailable state with a reason instead of a
    fabricated calibrator.
    """
    target = validation.data[CHURN_TARGET_COLUMN].to_numpy()
    if not np.isin(target, [0, 1]).all():
        raise ValueError("Calibration target values must be binary (0 or 1)")
    target = target.astype(int)
    sample_count = int(target.size)
    positive_count = int(target.sum())
    negative_count = sample_count - positive_count

    reason = _unavailable_reason(model, validation, target, positive_count, negative_count)
    if reason is not None:
        return _unavailable(reason, sample_count, positive_count, negative_count)

    features = validation.data.loc[:, list(CHURN_FEATURE_COLUMNS)]
    try:
        estimator = CalibratedClassifierCV(
            FrozenEstimator(model.estimator),
            method=CALIBRATION_METHOD,
            cv=None,
        )
        estimator.fit(features, target)
        probabilities = _wrapper_probabilities(estimator, features)
    except Exception as error:  # noqa: BLE001 - reported as an explicit unavailable state
        return _unavailable(
            f"Sigmoid calibration failed on validation: {error}",
            sample_count,
            positive_count,
            negative_count,
        )
    if not np.isfinite(probabilities).all():
        return _unavailable(
            "Sigmoid calibration produced non-finite probabilities",
            sample_count,
            positive_count,
            negative_count,
        )
    return SigmoidCalibrator(
        available=True,
        reason=None,
        estimator=estimator,
        sample_count=sample_count,
        positive_count=positive_count,
        negative_count=negative_count,
    )


def predict_decision_probabilities(
    model: FittedChurnModel,
    calibrator: SigmoidCalibrator,
    dataset: ChurnDataset,
) -> np.ndarray:
    """Return calibrated probabilities when available, otherwise raw uncalibrated scores."""
    features = dataset.data.loc[:, list(CHURN_FEATURE_COLUMNS)]
    if calibrator.available:
        if calibrator.estimator is None:
            raise ValueError("Available calibrator is missing its fitted estimator")
        probabilities = _wrapper_probabilities(calibrator.estimator, features)
    else:
        probabilities = predict_churn_probabilities(model, dataset)
    if probabilities.size != dataset.customer_count:
        raise ValueError("Churn decision scores must contain one value per customer")
    if not np.isfinite(probabilities).all() or (
        (probabilities < 0) | (probabilities > 1)
    ).any():
        raise ValueError("Churn decision scores must be finite and in [0, 1]")
    return probabilities


def compute_calibration_diagnostics(
    probabilities: np.ndarray,
    dataset: ChurnDataset,
    *,
    calibrated: bool,
    bin_count: int = RELIABILITY_BIN_COUNT,
) -> CalibrationDiagnostics:
    """Compute Brier score, its prevalence baseline, and a fixed-width reliability table."""
    if isinstance(bin_count, bool) or not isinstance(bin_count, int) or bin_count < 1:
        raise ValueError("Reliability bin count must be a positive integer")
    scores = np.asarray(probabilities, dtype=float)
    if scores.ndim != 1 or scores.size != dataset.customer_count:
        raise ValueError("Calibration diagnostics require one score per snapshot customer")
    if not np.isfinite(scores).all() or ((scores < 0) | (scores > 1)).any():
        raise ValueError("Calibration diagnostics require finite scores in [0, 1]")

    target = dataset.data[CHURN_TARGET_COLUMN].to_numpy()
    if not np.isin(target, [0, 1]).all():
        raise ValueError("Calibration target values must be binary (0 or 1)")
    target = target.astype(float)

    prevalence = float(target.mean())
    brier = float(np.mean((scores - target) ** 2))
    baseline = float(prevalence * (1.0 - prevalence))
    reliability = _reliability_table(scores, target, bin_count)
    return CalibrationDiagnostics(
        calibrated=calibrated,
        sample_count=int(scores.size),
        positive_prevalence=prevalence,
        brier_score=brier,
        prevalence_baseline_brier=baseline,
        reliability_bin_count=bin_count,
        reliability=reliability,
    )


def _unavailable_reason(
    model: FittedChurnModel,
    validation: ChurnDataset,
    target: np.ndarray,
    positive_count: int,
    negative_count: int,
) -> str | None:
    if target.size < MIN_CALIBRATION_SAMPLES:
        return (
            f"Validation snapshot has {target.size} customers; at least "
            f"{MIN_CALIBRATION_SAMPLES} are required to fit a sigmoid calibrator."
        )
    if positive_count == 0 or negative_count == 0:
        return "Validation snapshot contains a single target class; calibration needs both."
    if min(positive_count, negative_count) < MIN_CALIBRATION_CLASS_SAMPLES:
        return (
            "Validation snapshot has fewer than "
            f"{MIN_CALIBRATION_CLASS_SAMPLES} customers in one target class."
        )
    scores = predict_churn_probabilities(model, validation)
    if float(np.ptp(scores)) == 0.0:
        return "Validation scores are constant; a sigmoid calibrator cannot be fitted."
    return None


def _unavailable(
    reason: str,
    sample_count: int,
    positive_count: int,
    negative_count: int,
) -> SigmoidCalibrator:
    return SigmoidCalibrator(
        available=False,
        reason=reason,
        estimator=None,
        sample_count=sample_count,
        positive_count=positive_count,
        negative_count=negative_count,
    )


def _wrapper_probabilities(
    estimator: CalibratedClassifierCV,
    features: pd.DataFrame,
) -> np.ndarray:
    classes = np.asarray(estimator.classes_)
    positive_indexes = np.flatnonzero(classes == 1)
    if len(positive_indexes) != 1:
        raise ValueError("Fitted calibrator must contain the positive class")
    probabilities = estimator.predict_proba(features)[:, int(positive_indexes[0])]
    return np.asarray(probabilities, dtype=float)


def _reliability_table(
    scores: np.ndarray,
    target: np.ndarray,
    bin_count: int,
) -> pd.DataFrame:
    edges = np.linspace(0.0, 1.0, bin_count + 1)
    indexes = np.clip(np.digitize(scores, edges[1:-1], right=False), 0, bin_count - 1)
    records = []
    for index in range(bin_count):
        mask = indexes == index
        count = int(mask.sum())
        records.append(
            {
                "bin_index": index + 1,
                "bin_lower": float(edges[index]),
                "bin_upper": float(edges[index + 1]),
                "customer_count": count,
                "mean_predicted_probability": (
                    float(scores[mask].mean()) if count else np.nan
                ),
                "observed_positive_fraction": (
                    float(target[mask].mean()) if count else np.nan
                ),
            }
        )
    table = pd.DataFrame(records, columns=RELIABILITY_COLUMNS)
    if int(table["customer_count"].sum()) != int(scores.size):
        raise ValueError("Reliability bins must cover every scored customer exactly once")
    return table
