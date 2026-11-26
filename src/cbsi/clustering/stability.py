from __future__ import annotations

import math
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from numbers import Integral, Real
from typing import Final

import numpy as np
import pandas as pd
from sklearn.metrics import adjusted_rand_score

from cbsi.clustering.models import fit_cluster_assignments
from cbsi.clustering.preprocessing import prepare_clustering_features
from cbsi.clustering.selection import COMPARISON_COLUMNS, ClusteringSelection
from cbsi.clustering.validation import ParameterValue

STABILITY_MODELS: Final[tuple[str, ...]] = ("kmeans", "agglomerative", "dbscan")
STABILITY_REPORT_COLUMNS: Final[tuple[str, ...]] = (
    "stability_repetitions",
    "stability_successful",
    "stability_failed",
    "stability_ari_mean",
    "stability_ari_std",
    "stability_ari_median",
    "stability_ari_lower",
    "stability_non_noise_ari_mean",
    "stability_non_noise_available",
    "stability_non_noise_available_repetitions",
    "stability_non_noise_unavailable_repetitions",
    "stability_non_noise_reason",
    "stability_noise_fraction_mean",
    "stability_coverage_mean",
    "stability_runtime_seconds",
)


def _require_integer(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise ValueError(f"{name} must be an integer, not {type(value).__name__}")
    return int(value)


def _require_finite_number(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number, not {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number, not {value!r}")
    return number


@dataclass(frozen=True)
class StabilityConfig:
    """Reproducible subsampling configuration for clustering stability."""

    n_repetitions: int = 10
    sample_fraction: float = 0.8
    random_state: int = 42
    lower_percentile: float = 10.0
    min_non_noise_customers: int = 20

    def __post_init__(self) -> None:
        repetitions = _require_integer("Stability repetitions", self.n_repetitions)
        fraction = _require_finite_number("Stability sample fraction", self.sample_fraction)
        seed = _require_integer("Stability random seed", self.random_state)
        percentile = _require_finite_number("Stability lower percentile", self.lower_percentile)
        minimum = _require_integer(
            "Conditional non-noise comparisons customer count",
            self.min_non_noise_customers,
        )
        if repetitions < 1:
            raise ValueError("Stability repetitions must be at least 1")
        if not 0 < fraction < 1:
            raise ValueError("Stability sample fraction must be in (0, 1)")
        if seed < 0:
            raise ValueError("Stability random seed must be non-negative")
        if not 0 < percentile < 100:
            raise ValueError("Stability lower percentile must be in (0, 100)")
        if minimum < 2:
            raise ValueError("Conditional non-noise comparisons need at least two customers")


DEFAULT_STABILITY_CONFIG: Final[StabilityConfig] = StabilityConfig()


@dataclass(frozen=True)
class StabilityCandidate:
    model: str
    parameters: dict[str, ParameterValue]

    def __post_init__(self) -> None:
        if self.model not in STABILITY_MODELS:
            raise ValueError(f"Unsupported clustering model for stability: {self.model}")


@dataclass(frozen=True)
class StabilityDistribution:
    """Summary of a repeated empirical score distribution."""

    count: int
    mean: float
    std: float
    median: float
    percentile: float
    percentile_value: float


@dataclass(frozen=True)
class ClusterStabilityResult:
    model: str
    parameters: dict[str, ParameterValue]
    repetitions_requested: int
    successful_repetitions: int
    failed_repetitions: int
    failure_reasons: tuple[str, ...]
    overall_ari_scores: tuple[float, ...]
    overall_ari: StabilityDistribution | None
    non_noise_ari_scores: tuple[float, ...]
    non_noise_ari: StabilityDistribution | None
    non_noise_available_repetitions: int | None
    non_noise_unavailable_repetitions: int | None
    non_noise_reason: str | None
    noise_fractions: tuple[float, ...]
    noise_fraction: StabilityDistribution | None
    coverage_fractions: tuple[float, ...]
    coverage: StabilityDistribution | None
    runtime_seconds: float = field(compare=False)


@dataclass
class _CandidateRecord:
    successful: int = 0
    elapsed: float = 0.0
    ari_scores: list[float] = field(default_factory=list)
    non_noise_scores: list[float] = field(default_factory=list)
    non_noise_unavailable: int = 0
    non_noise_reasons: list[str] = field(default_factory=list)
    noise_fractions: list[float] = field(default_factory=list)
    coverage_fractions: list[float] = field(default_factory=list)
    failure_reasons: list[str] = field(default_factory=list)


def build_sampling_schedule(
    n_customers: int,
    config: StabilityConfig = DEFAULT_STABILITY_CONFIG,
) -> tuple[np.ndarray, ...]:
    """Draw deterministic subsample index arrays without replacement.

    The same function and seed always return the same schedule, so every candidate
    algorithm is evaluated on the same customer subsamples.
    """
    if n_customers < 2:
        raise ValueError("Stability analysis requires at least two customers")
    sample_size = int(np.floor(config.sample_fraction * n_customers))
    if sample_size < 2 or sample_size >= n_customers:
        raise ValueError(
            "Stability sample fraction must leave at least two customers and exclude "
            "at least one customer"
        )
    rng = np.random.default_rng(config.random_state)
    return tuple(
        np.sort(rng.choice(n_customers, size=sample_size, replace=False))
        for _ in range(config.n_repetitions)
    )


def align_labels_by_customer(
    reference_assignments: pd.DataFrame,
    resample_assignments: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray]:
    """Align reference and resample labels through customer identifiers, not row order."""
    for frame, name in (
        (reference_assignments, "Reference assignments"),
        (resample_assignments, "Resample assignments"),
    ):
        missing = [column for column in ("customer_id", "cluster") if column not in frame.columns]
        if missing:
            raise ValueError(f"{name} are missing required column(s): {missing}")
        if frame.empty:
            raise ValueError(f"{name} must not be empty")
        if frame["customer_id"].isna().any() or frame["customer_id"].duplicated().any():
            raise ValueError(f"{name} require unique, non-missing customer IDs")
        labels = pd.to_numeric(frame["cluster"], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(labels).all() or not np.equal(labels, np.floor(labels)).all():
            raise ValueError(f"{name} require finite integer cluster labels")

    reference_map = reference_assignments.set_index("customer_id")["cluster"]
    aligned_reference = reference_map.reindex(resample_assignments["customer_id"])
    if aligned_reference.isna().any():
        raise ValueError("Resample assignments contain customer IDs absent from the reference")
    return (
        aligned_reference.to_numpy(dtype=int),
        resample_assignments["cluster"].to_numpy(dtype=int),
    )


def representative_stability_candidates(
    selection: ClusteringSelection,
    *,
    models: Sequence[str] = STABILITY_MODELS,
) -> tuple[StabilityCandidate, ...]:
    """Pick one deterministic configuration per model family for stability analysis.

    The best eligible configuration (lowest selection rank) represents each family. If a
    family has no eligible configuration, its highest-silhouette valid candidate is used so
    its stability limitations remain visible instead of disappearing from the comparison.
    """
    comparison = selection.comparison
    candidates: list[StabilityCandidate] = []
    for model in models:
        subset = comparison.loc[comparison["model"].eq(model)]
        if subset.empty:
            continue
        eligible = subset.loc[subset["eligible"].astype(bool)]
        if not eligible.empty:
            row = eligible.sort_values("selection_rank", kind="stable").iloc[0]
        else:
            valid = subset.loc[subset["metrics_valid"].astype(bool)]
            pool = valid if not valid.empty else subset
            row = pool.sort_values(
                "silhouette_score",
                ascending=False,
                kind="stable",
                na_position="last",
            ).iloc[0]
        candidates.append(
            StabilityCandidate(model=model, parameters=dict(row["parameters"]))
        )
    if not candidates:
        raise ValueError("No clustering candidates are available for stability analysis")
    return tuple(candidates)


def evaluate_selection_stability(
    customer_features: pd.DataFrame,
    selection: ClusteringSelection,
    config: StabilityConfig = DEFAULT_STABILITY_CONFIG,
) -> tuple[ClusterStabilityResult, ...]:
    """Evaluate the representative configuration of each algorithm family."""
    return evaluate_clustering_stability(
        customer_features,
        representative_stability_candidates(selection),
        config,
    )


def evaluate_clustering_stability(
    customer_features: pd.DataFrame,
    candidates: Iterable[StabilityCandidate],
    config: StabilityConfig = DEFAULT_STABILITY_CONFIG,
) -> tuple[ClusterStabilityResult, ...]:
    """Refit preprocessing and clustering on repeated subsamples and score label agreement.

    The full-data reference labels never change. The scaler and log transform are fitted
    inside every subsample, cluster labels are aligned by customer ID, and Adjusted Rand
    Index (ARI) compares partitions without assuming matching numeric label identifiers.
    Failed repetitions stay failures and are reported with their reason.
    """
    candidate_list = tuple(candidates)
    if not candidate_list:
        raise ValueError("At least one stability candidate is required")

    dataset = prepare_clustering_features(customer_features)
    schedule = build_sampling_schedule(len(dataset.customer_ids), config)
    records = [_CandidateRecord() for _ in candidate_list]
    references: list[pd.DataFrame | None] = []
    reference_errors: list[str | None] = []

    for index, candidate in enumerate(candidate_list):
        started = time.perf_counter()
        try:
            assignments = fit_cluster_assignments(
                dataset,
                candidate.model,
                **candidate.parameters,
            )
        except Exception as error:
            references.append(None)
            reference_errors.append(f"reference fit failed: {_error_text(error)}")
        else:
            references.append(assignments)
            reference_errors.append(None)
        records[index].elapsed += time.perf_counter() - started

    for repetition, indices in enumerate(schedule):
        try:
            subsample_dataset = prepare_clustering_features(customer_features.iloc[indices])
        except Exception as error:
            reason = f"repetition {repetition + 1}: preprocessing failed: {_error_text(error)}"
            for record in records:
                record.failure_reasons.append(reason)
            continue

        for index, candidate in enumerate(candidate_list):
            record = records[index]
            reference = references[index]
            if reference is None:
                record.failure_reasons.append(
                    f"repetition {repetition + 1}: {reference_errors[index]}"
                )
                continue
            started = time.perf_counter()
            try:
                assignments = fit_cluster_assignments(
                    subsample_dataset,
                    candidate.model,
                    **candidate.parameters,
                )
            except Exception as error:
                record.failure_reasons.append(
                    f"repetition {repetition + 1}: model fit failed: {_error_text(error)}"
                )
                continue
            try:
                reference_labels, resample_labels = align_labels_by_customer(
                    reference, assignments
                )
            except ValueError as error:
                record.failure_reasons.append(
                    f"repetition {repetition + 1}: label alignment failed: {_error_text(error)}"
                )
                continue
            record.elapsed += time.perf_counter() - started
            record.successful += 1
            record.ari_scores.append(float(adjusted_rand_score(reference_labels, resample_labels)))

            coverage = float(np.mean(resample_labels != -1))
            record.coverage_fractions.append(coverage)
            record.noise_fractions.append(1.0 - coverage)
            if candidate.model == "dbscan":
                _record_non_noise_score(
                    record,
                    reference_labels,
                    resample_labels,
                    config.min_non_noise_customers,
                )

    return tuple(
        _build_result(candidate, record, config, len(schedule))
        for candidate, record in zip(candidate_list, records, strict=True)
    )


def build_stability_report(
    selection: ClusteringSelection,
    results: Iterable[ClusterStabilityResult],
) -> pd.DataFrame:
    """Append stability columns to the representative comparison rows.

    The existing comparison schema and model selection are unchanged; stability is an
    additional empirical evaluation dimension reported alongside it.
    """
    result_list = tuple(results)
    by_key = {
        (result.model, _parameter_key(result.parameters)): result for result in result_list
    }
    rows: list[dict[str, object]] = []
    for _, candidate in selection.comparison.iterrows():
        key = (str(candidate["model"]), _parameter_key(dict(candidate["parameters"])))
        result = by_key.get(key)
        if result is None:
            continue
        rows.append({**candidate.to_dict(), **_stability_record(result)})
    if not rows:
        raise ValueError("No stability results match the clustering comparison candidates")
    return pd.DataFrame(rows, columns=[*COMPARISON_COLUMNS, *STABILITY_REPORT_COLUMNS])


def _record_non_noise_score(
    record: _CandidateRecord,
    reference_labels: np.ndarray,
    resample_labels: np.ndarray,
    minimum_customers: int,
) -> None:
    common = (reference_labels != -1) & (resample_labels != -1)
    common_count = int(common.sum())
    if (
        common_count < minimum_customers
        or np.unique(reference_labels[common]).size < 2
        or np.unique(resample_labels[common]).size < 2
    ):
        record.non_noise_unavailable += 1
        record.non_noise_reasons.append(
            "common non-noise subset had fewer than "
            f"{minimum_customers} customers or fewer than two clusters in a partition"
        )
        return
    record.non_noise_scores.append(
        float(adjusted_rand_score(reference_labels[common], resample_labels[common]))
    )


def _build_result(
    candidate: StabilityCandidate,
    record: _CandidateRecord,
    config: StabilityConfig,
    repetitions: int,
) -> ClusterStabilityResult:
    ari = _distribution(record.ari_scores, config.lower_percentile)
    non_noise = _distribution(record.non_noise_scores, config.lower_percentile)
    noise = _distribution(record.noise_fractions, config.lower_percentile)
    coverage = _distribution(record.coverage_fractions, config.lower_percentile)
    is_dbscan = candidate.model == "dbscan"
    available = len(record.non_noise_scores) if is_dbscan else None
    unavailable = record.non_noise_unavailable if is_dbscan else None
    if available is not None and unavailable is not None:
        if available + unavailable != record.successful:
            raise ValueError(
                "Conditional non-noise counts must reconcile with successful DBSCAN repetitions"
            )
    return ClusterStabilityResult(
        model=candidate.model,
        parameters=dict(candidate.parameters),
        repetitions_requested=repetitions,
        successful_repetitions=record.successful,
        failed_repetitions=repetitions - record.successful,
        failure_reasons=tuple(record.failure_reasons),
        overall_ari_scores=tuple(record.ari_scores),
        overall_ari=ari,
        non_noise_ari_scores=tuple(record.non_noise_scores),
        non_noise_ari=non_noise,
        non_noise_available_repetitions=available,
        non_noise_unavailable_repetitions=unavailable,
        non_noise_reason=_non_noise_reason(candidate, record, config),
        noise_fractions=tuple(record.noise_fractions),
        noise_fraction=noise,
        coverage_fractions=tuple(record.coverage_fractions),
        coverage=coverage,
        runtime_seconds=float(record.elapsed),
    )


def _non_noise_reason(
    candidate: StabilityCandidate,
    record: _CandidateRecord,
    config: StabilityConfig,
) -> str | None:
    if candidate.model != "dbscan":
        return None
    if record.successful == 0:
        return "No successful repetition produced a conditional non-noise comparison."
    if record.non_noise_unavailable == 0:
        return None
    available = len(record.non_noise_scores)
    prefix = (
        "No conditional non-noise ARI was available"
        if available == 0
        else f"{record.non_noise_unavailable} of {record.successful} successful repetitions "
        "had no conditional non-noise ARI"
    )
    return (
        f"{prefix}: the common non-noise subset needed at least "
        f"{config.min_non_noise_customers} customers and two clusters in both partitions."
    )


def _distribution(values: list[float], percentile: float) -> StabilityDistribution | None:
    if not values:
        return None
    scores = np.asarray(values, dtype=float)
    return StabilityDistribution(
        count=len(scores),
        mean=float(scores.mean()),
        std=float(scores.std(ddof=1)) if len(scores) > 1 else float("nan"),
        median=float(np.median(scores)),
        percentile=percentile,
        percentile_value=float(np.percentile(scores, percentile)),
    )


def _stability_record(result: ClusterStabilityResult) -> dict[str, object]:
    return {
        "stability_repetitions": result.repetitions_requested,
        "stability_successful": result.successful_repetitions,
        "stability_failed": result.failed_repetitions,
        "stability_ari_mean": _value(result.overall_ari, "mean"),
        "stability_ari_std": _value(result.overall_ari, "std"),
        "stability_ari_median": _value(result.overall_ari, "median"),
        "stability_ari_lower": _value(result.overall_ari, "percentile_value"),
        "stability_non_noise_ari_mean": _value(result.non_noise_ari, "mean"),
        "stability_non_noise_available": bool(result.non_noise_ari is not None),
        "stability_non_noise_available_repetitions": _optional_count(
            result.non_noise_available_repetitions
        ),
        "stability_non_noise_unavailable_repetitions": _optional_count(
            result.non_noise_unavailable_repetitions
        ),
        "stability_non_noise_reason": result.non_noise_reason
        or (
            "Conditional non-noise ARI applies only to DBSCAN."
            if result.model != "dbscan"
            else ""
        ),
        "stability_noise_fraction_mean": _value(result.noise_fraction, "mean"),
        "stability_coverage_mean": _value(result.coverage, "mean"),
        "stability_runtime_seconds": result.runtime_seconds,
    }


def _value(distribution: StabilityDistribution | None, attribute: str) -> float:
    if distribution is None:
        return float("nan")
    return float(getattr(distribution, attribute))


def _optional_count(value: int | None) -> float:
    if value is None:
        return float("nan")
    return float(value)


def _parameter_key(parameters: dict[str, ParameterValue]) -> tuple[tuple[str, str], ...]:
    return tuple((name, repr(value)) for name, value in sorted(parameters.items()))


def _error_text(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"
