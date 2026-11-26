from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.app.pipeline import AnalysisBundle
from cbsi.clustering import stability
from cbsi.clustering.selection import (
    COMPARISON_COLUMNS,
    select_best_clustering_result,
)
from cbsi.clustering.stability import (
    STABILITY_REPORT_COLUMNS,
    StabilityCandidate,
    StabilityConfig,
    align_labels_by_customer,
    build_sampling_schedule,
    build_stability_report,
    evaluate_clustering_stability,
    evaluate_selection_stability,
    representative_stability_candidates,
)
from cbsi.clustering.validation import ClusteringResult
from cbsi.features.customer import CUSTOMER_FEATURE_COLUMNS


def _features(groups: int = 3, per_group: int = 20) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    profiles = (
        (5, 50, 5000, 1000, 40, 100, 20, 100, 300, "United Kingdom"),
        (60, 15, 1200, 300, 12, 80, 20, 35, 120, "France"),
        (250, 3, 150, 40, 3, 50, 14, 6, 20, "Germany"),
        (400, 2, 80, 20, 2, 40, 10, 4, 5, "Spain"),
    )
    for group in range(groups):
        base = profiles[group]
        for offset in range(per_group):
            rows.append(
                {
                    "customer_id": f"g-{group}-{offset:03d}",
                    "recency_days": base[0] + offset,
                    "frequency": base[1] + offset,
                    "monetary": base[2] + 10 * offset,
                    "total_quantity": base[3] + 2 * offset,
                    "active_days": base[4] + offset,
                    "avg_order_value": base[5] + offset,
                    "avg_items_per_invoice": base[6] + offset,
                    "unique_products": base[7] + offset,
                    "purchase_span_days": base[8] + offset,
                    "tenure_days": 200 + offset,
                    "return_rate": (offset % 3) / 10,
                    "lifecycle_stage": "Active",
                    "country": base[9],
                }
            )
    return pd.DataFrame(rows, columns=CUSTOMER_FEATURE_COLUMNS)


@pytest.fixture
def features() -> pd.DataFrame:
    return _features()


def _config(**overrides: object) -> StabilityConfig:
    values = {
        "n_repetitions": 5,
        "sample_fraction": 0.8,
        "random_state": 42,
        "lower_percentile": 10.0,
        "min_non_noise_customers": 10,
    }
    values.update(overrides)
    return StabilityConfig(**values)


def _candidates() -> tuple[StabilityCandidate, ...]:
    return (
        StabilityCandidate(
            "kmeans",
            {"n_clusters": 3, "random_state": 42, "n_init": 20},
        ),
        StabilityCandidate(
            "agglomerative",
            {"n_clusters": 3, "linkage": "ward", "metric": "euclidean"},
        ),
    )


def _result(
    model: str,
    cluster_sizes: dict[int, int],
    *,
    silhouette: float = 0.5,
    calinski_harabasz: float = 400.0,
    davies_bouldin: float = 0.8,
    parameters: dict[str, int | float | str] | None = None,
) -> ClusteringResult:
    labels = np.concatenate(
        [np.full(size, label, dtype=int) for label, size in cluster_sizes.items()]
    )
    noise_points = cluster_sizes.get(-1, 0)
    n_clusters = sum(label != -1 for label in cluster_sizes)
    metric_points = len(labels) - noise_points if model == "dbscan" else len(labels)
    return ClusteringResult(
        model=model,
        parameters=parameters or {"n_clusters": n_clusters},
        n_clusters=n_clusters,
        noise_points=noise_points,
        noise_fraction=noise_points / len(labels),
        silhouette_score=silhouette,
        calinski_harabasz_score=calinski_harabasz,
        davies_bouldin_score=davies_bouldin,
        metrics_include_noise=model != "dbscan",
        metric_points=metric_points,
        silhouette_points=metric_points,
        cluster_sizes=dict(cluster_sizes),
        labels=labels,
    )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"n_repetitions": 0}, "repetitions"),
        ({"sample_fraction": 0.0}, "sample fraction"),
        ({"sample_fraction": 1.0}, "sample fraction"),
        ({"random_state": -1}, "seed"),
        ({"lower_percentile": 0}, "percentile"),
        ({"lower_percentile": 100}, "percentile"),
        ({"min_non_noise_customers": 1}, "at least two"),
    ],
)
def test_configuration_validation(overrides: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _config(**overrides)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"n_repetitions": True}, "repetitions must be an integer"),
        ({"n_repetitions": 5.0}, "repetitions must be an integer"),
        ({"n_repetitions": 2.5}, "repetitions must be an integer"),
        ({"n_repetitions": "5"}, "repetitions must be an integer"),
        ({"sample_fraction": True}, "sample fraction must be a finite number"),
        ({"sample_fraction": "0.8"}, "sample fraction must be a finite number"),
        ({"sample_fraction": float("nan")}, "sample fraction must be a finite number"),
        ({"sample_fraction": float("inf")}, "sample fraction must be a finite number"),
        ({"sample_fraction": float("-inf")}, "sample fraction must be a finite number"),
        ({"random_state": True}, "seed must be an integer"),
        ({"random_state": 42.0}, "seed must be an integer"),
        ({"random_state": 4.5}, "seed must be an integer"),
        ({"lower_percentile": True}, "percentile must be a finite number"),
        ({"lower_percentile": "10"}, "percentile must be a finite number"),
        ({"lower_percentile": float("nan")}, "percentile must be a finite number"),
        ({"lower_percentile": float("inf")}, "percentile must be a finite number"),
        ({"min_non_noise_customers": True}, "customer count must be an integer"),
        ({"min_non_noise_customers": 20.0}, "customer count must be an integer"),
        ({"min_non_noise_customers": 20.5}, "customer count must be an integer"),
    ],
)
def test_configuration_rejects_invalid_types(
    overrides: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _config(**overrides)


def test_sampling_schedule_is_reproducible_and_seed_dependent() -> None:
    config = _config(n_repetitions=4, sample_fraction=0.8)

    schedule = build_sampling_schedule(100, config)
    repeated = build_sampling_schedule(100, config)
    changed = build_sampling_schedule(100, replace(config, random_state=7))

    assert len(schedule) == 4
    for sample in schedule:
        assert sample.size == 80
        assert np.unique(sample).size == 80
        assert np.all(np.diff(sample) > 0)
        assert sample.min() >= 0 and sample.max() < 100
    assert all(
        np.array_equal(first, second) for first, second in zip(schedule, repeated, strict=True)
    )
    assert not all(
        np.array_equal(first, second) for first, second in zip(schedule, changed, strict=True)
    )


def test_sampling_schedule_rejects_degenerate_populations() -> None:
    with pytest.raises(ValueError, match="at least two customers"):
        build_sampling_schedule(1, _config())
    with pytest.raises(ValueError, match="sample fraction"):
        build_sampling_schedule(2, _config())


def test_labels_align_by_customer_identifier_and_reject_unknown_customers() -> None:
    reference = pd.DataFrame(
        {"customer_id": ["b", "a", "c", "d"], "cluster": [1, 0, 0, 1]}
    )
    resample = pd.DataFrame(
        {"customer_id": ["d", "a", "b"], "cluster": [10, 20, 10]}
    )

    reference_labels, resample_labels = align_labels_by_customer(reference, resample)

    np.testing.assert_array_equal(reference_labels, [1, 0, 1])
    np.testing.assert_array_equal(resample_labels, [10, 20, 10])
    with pytest.raises(ValueError, match="absent from the reference"):
        align_labels_by_customer(
            reference,
            pd.DataFrame({"customer_id": ["a", "missing"], "cluster": [0, 0]}),
        )
    with pytest.raises(ValueError, match="unique"):
        align_labels_by_customer(
            pd.DataFrame({"customer_id": ["a", "a"], "cluster": [0, 1]}),
            resample,
        )


def test_stability_is_deterministic_for_a_fixed_configuration(features: pd.DataFrame) -> None:
    config = _config()

    first = evaluate_clustering_stability(features, _candidates(), config)
    second = evaluate_clustering_stability(features, _candidates(), config)

    assert first == second


def test_distributions_and_repetition_counts_are_reported(features: pd.DataFrame) -> None:
    results = evaluate_clustering_stability(features, _candidates(), _config())

    assert [result.model for result in results] == ["kmeans", "agglomerative"]
    for result in results:
        assert result.repetitions_requested == 5
        assert result.successful_repetitions == 5
        assert result.failed_repetitions == 0
        assert result.failure_reasons == ()
        assert result.overall_ari is not None
        assert result.overall_ari.count == 5
        assert -1 <= min(result.overall_ari_scores) <= max(result.overall_ari_scores) <= 1
        assert result.overall_ari.std >= 0
        assert result.overall_ari.percentile == 10.0
        assert result.overall_ari.percentile_value <= result.overall_ari.median
        assert result.coverage is not None
        assert result.coverage.mean == pytest.approx(1.0)
        assert result.noise_fraction is not None
        assert result.noise_fraction.mean == 0.0
        assert result.non_noise_ari is None
        assert result.non_noise_available_repetitions is None
        assert result.non_noise_unavailable_repetitions is None
        assert result.non_noise_reason is None
        assert result.runtime_seconds > 0


def test_single_successful_repetition_leaves_std_unavailable(
    features: pd.DataFrame,
) -> None:
    candidate = StabilityCandidate(
        "kmeans", {"n_clusters": 3, "random_state": 42, "n_init": 20}
    )

    result = evaluate_clustering_stability(
        features, (candidate,), _config(n_repetitions=1)
    )[0]

    assert result.successful_repetitions == 1
    assert result.overall_ari is not None
    assert result.overall_ari.count == 1
    assert math.isnan(result.overall_ari.std)
    assert result.overall_ari.mean == result.overall_ari.median
    assert result.overall_ari.percentile_value == result.overall_ari.median


def test_two_successful_repetitions_use_sample_standard_deviation(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full_size = len(features)
    subsample_calls = {"count": 0}

    def fake_fit(
        dataset: object,
        model: str,
        **parameters: object,
    ) -> pd.DataFrame:
        ids = list(dataset.customer_ids)  # type: ignore[attr-defined]
        groups = np.array([int(identifier.split("-")[1]) for identifier in ids])
        if len(ids) == full_size:
            return pd.DataFrame({"customer_id": ids, "cluster": groups})
        subsample_calls["count"] += 1
        if subsample_calls["count"] == 2:
            groups = groups.copy()
            groups[0] = (groups[0] + 1) % 3
        return pd.DataFrame({"customer_id": ids, "cluster": groups})

    monkeypatch.setattr(stability, "fit_cluster_assignments", fake_fit)
    candidate = StabilityCandidate("kmeans", {"n_clusters": 3})

    result = evaluate_clustering_stability(
        features, (candidate,), _config(n_repetitions=2)
    )[0]

    assert result.successful_repetitions == 2
    assert len(set(result.overall_ari_scores)) == 2
    assert result.overall_ari.std == pytest.approx(
        np.std(result.overall_ari_scores, ddof=1)
    )
    assert result.overall_ari.std != pytest.approx(np.std(result.overall_ari_scores))


def test_ari_compares_partitions_after_customer_alignment(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full_size = len(features)

    def fake_fit(
        dataset: object,
        model: str,
        **parameters: object,
    ) -> pd.DataFrame:
        ids = list(dataset.customer_ids)  # type: ignore[attr-defined]
        groups = np.array([int(identifier.split("-")[1]) for identifier in ids])
        if len(ids) == full_size:
            return pd.DataFrame({"customer_id": ids, "cluster": groups})
        return pd.DataFrame(
            {
                "customer_id": ids[::-1],
                "cluster": (groups + 100)[::-1],
            }
        )

    monkeypatch.setattr(stability, "fit_cluster_assignments", fake_fit)
    candidate = StabilityCandidate("kmeans", {"n_clusters": 3})

    results = evaluate_clustering_stability(features, (candidate,), _config())

    assert results[0].overall_ari_scores == pytest.approx((1.0,) * 5)


def test_preprocessing_is_refitted_independently_on_each_subsample(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = stability.prepare_clustering_features
    calls: list[tuple[int, np.ndarray]] = []

    def spy(frame: pd.DataFrame) -> object:
        prepared = original(frame)
        calls.append((len(frame), prepared.values.mean(axis=0)))
        return prepared

    monkeypatch.setattr(stability, "prepare_clustering_features", spy)
    candidate = StabilityCandidate("kmeans", {"n_clusters": 3, "random_state": 42})

    evaluate_clustering_stability(
        features,
        (candidate,),
        _config(n_repetitions=2),
    )

    assert calls[0][0] == len(features)
    assert [size for size, _ in calls[1:]] == [48, 48]
    for _, column_means in calls:
        np.testing.assert_allclose(column_means, 0.0, atol=1e-12)


def test_stability_does_not_mutate_inputs_or_read_extra_columns(
    features: pd.DataFrame,
) -> None:
    expected = features.copy(deep=True)
    enriched = features.assign(
        churned=[index % 2 for index in range(len(features))],
        future_spend=np.arange(len(features), dtype=float),
    )
    enriched_before = enriched.copy(deep=True)
    candidate = StabilityCandidate("kmeans", {"n_clusters": 3, "random_state": 42})

    enriched_results = evaluate_clustering_stability(
        enriched, (candidate,), _config(n_repetitions=2)
    )
    plain_results = evaluate_clustering_stability(
        features, (candidate,), _config(n_repetitions=2)
    )

    assert_frame_equal(enriched, enriched_before)
    assert_frame_equal(features, expected)
    for enriched_result, plain_result in zip(
        enriched_results, plain_results, strict=True
    ):
        assert replace(enriched_result, runtime_seconds=0.0) == replace(
            plain_result, runtime_seconds=0.0
        )


def test_failed_repetitions_are_counted_and_explained(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = stability.fit_cluster_assignments
    subsample_calls = {"count": 0}

    def flaky(
        dataset: object,
        model: str,
        **parameters: object,
    ) -> pd.DataFrame:
        if len(dataset.customer_ids) == len(features):  # type: ignore[attr-defined]
            return original(dataset, model, **parameters)
        subsample_calls["count"] += 1
        if subsample_calls["count"] <= 2:
            raise RuntimeError("synthetic fit failure")
        return original(dataset, model, **parameters)

    monkeypatch.setattr(stability, "fit_cluster_assignments", flaky)
    candidate = StabilityCandidate("kmeans", {"n_clusters": 3, "random_state": 42})

    result = evaluate_clustering_stability(features, (candidate,), _config())[0]

    assert result.successful_repetitions == 3
    assert result.failed_repetitions == 2
    assert len(result.failure_reasons) == 2
    assert all("synthetic fit failure" in reason for reason in result.failure_reasons)
    assert result.overall_ari is not None
    assert result.overall_ari.count == 3


def test_reference_failure_is_reported_without_fabricated_scores(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_reference(
        dataset: object,
        model: str,
        **parameters: object,
    ) -> pd.DataFrame:
        raise RuntimeError("reference boom")

    monkeypatch.setattr(stability, "fit_cluster_assignments", failing_reference)
    candidate = StabilityCandidate("kmeans", {"n_clusters": 3})

    result = evaluate_clustering_stability(features, (candidate,), _config())[0]

    assert result.successful_repetitions == 0
    assert result.failed_repetitions == 5
    assert result.overall_ari is None
    assert result.non_noise_ari is None
    assert result.noise_fraction is None
    assert result.coverage is None
    assert all("reference boom" in reason for reason in result.failure_reasons)


def test_dbscan_reports_overall_ari_and_noise_context(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full_size = len(features)

    def fake_fit(dataset: object, model: str, **parameters: object) -> pd.DataFrame:
        ids = list(dataset.customer_ids)  # type: ignore[attr-defined]
        groups = np.array([int(identifier.split("-")[1]) for identifier in ids])
        if len(ids) != full_size:
            groups = groups.copy()
            groups[::5] = -1
        return pd.DataFrame({"customer_id": ids, "cluster": groups})

    monkeypatch.setattr(stability, "fit_cluster_assignments", fake_fit)
    candidate = StabilityCandidate("dbscan", {"eps": 0.5, "min_samples": 3})

    result = evaluate_clustering_stability(features, (candidate,), _config())[0]

    assert result.successful_repetitions == 5
    assert result.overall_ari is not None
    assert result.non_noise_ari is not None
    assert result.non_noise_ari.count == 5
    assert result.non_noise_available_repetitions == 5
    assert result.non_noise_unavailable_repetitions == 0
    assert result.non_noise_available_repetitions + result.non_noise_unavailable_repetitions == (
        result.successful_repetitions
    )
    assert result.non_noise_reason is None
    assert result.coverage is not None
    assert result.noise_fraction is not None
    assert result.noise_fraction.mean == pytest.approx(1 - result.coverage.mean, abs=1e-12)
    assert 0 < result.noise_fraction.mean < 1


@pytest.mark.parametrize(
    "resample_labels",
    [
        "too_few_customers",
        "too_little_diversity",
    ],
)
def test_conditional_non_noise_ari_is_unavailable_when_not_meaningful(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
    resample_labels: str,
) -> None:
    full_size = len(features)

    def fake_fit(dataset: object, model: str, **parameters: object) -> pd.DataFrame:
        ids = list(dataset.customer_ids)  # type: ignore[attr-defined]
        groups = np.array([int(identifier.split("-")[1]) for identifier in ids])
        if len(ids) != full_size:
            groups = np.full(len(ids), -1)
            if resample_labels == "too_few_customers":
                groups[:3] = 0
            else:
                groups[1:] = 0
        return pd.DataFrame({"customer_id": ids, "cluster": groups})

    monkeypatch.setattr(stability, "fit_cluster_assignments", fake_fit)
    candidate = StabilityCandidate("dbscan", {"eps": 0.5, "min_samples": 3})

    result = evaluate_clustering_stability(features, (candidate,), _config())[0]

    assert result.successful_repetitions == 5
    assert result.non_noise_ari is None
    assert result.non_noise_ari_scores == ()
    assert result.non_noise_available_repetitions == 0
    assert result.non_noise_unavailable_repetitions == 5
    assert result.non_noise_available_repetitions + result.non_noise_unavailable_repetitions == (
        result.successful_repetitions
    )
    assert result.non_noise_reason is not None
    assert "at least 10 customers" in result.non_noise_reason
    assert result.overall_ari is not None


def test_partially_unavailable_conditional_counts_reconcile_and_report(
    features: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full_size = len(features)
    subsample_calls = {"count": 0}

    def fake_fit(dataset: object, model: str, **parameters: object) -> pd.DataFrame:
        ids = list(dataset.customer_ids)  # type: ignore[attr-defined]
        groups = np.array([int(identifier.split("-")[1]) for identifier in ids])
        if len(ids) != full_size:
            subsample_calls["count"] += 1
            if subsample_calls["count"] <= 2:
                groups = np.zeros(len(ids), dtype=int)
        return pd.DataFrame({"customer_id": ids, "cluster": groups})

    monkeypatch.setattr(stability, "fit_cluster_assignments", fake_fit)
    candidate = StabilityCandidate("dbscan", {"eps": 0.5, "min_samples": 3})

    result = evaluate_clustering_stability(features, (candidate,), _config())[0]

    assert result.successful_repetitions == 5
    assert result.non_noise_available_repetitions == 3
    assert result.non_noise_unavailable_repetitions == 2
    assert result.non_noise_available_repetitions + result.non_noise_unavailable_repetitions == (
        result.successful_repetitions
    )
    assert len(result.non_noise_ari_scores) == 3
    assert result.non_noise_ari is not None
    assert result.non_noise_ari.count == 3
    assert result.non_noise_reason is not None
    assert "2 of 5 successful repetitions" in result.non_noise_reason

    selection = select_best_clustering_result(
        [
            _result(
                "dbscan",
                {0: 30, 1: 18},
                parameters={"eps": 0.5, "min_samples": 3},
            )
        ]
    )
    report = build_stability_report(selection, (result,))
    assert report.loc[0, "stability_non_noise_available_repetitions"] == 3
    assert report.loc[0, "stability_non_noise_unavailable_repetitions"] == 2


def test_representative_candidates_choose_best_eligible_per_model() -> None:
    kmeans_good = _result(
        "kmeans",
        {0: 50, 1: 50},
        silhouette=0.7,
        calinski_harabasz=500.0,
        davies_bouldin=0.6,
        parameters={"n_clusters": 2, "random_state": 42, "n_init": 20},
    )
    kmeans_worse = _result(
        "kmeans",
        {0: 60, 1: 20, 2: 20},
        silhouette=0.3,
        calinski_harabasz=300.0,
        davies_bouldin=1.1,
        parameters={"n_clusters": 3, "random_state": 42, "n_init": 20},
    )
    agglomerative = _result(
        "agglomerative",
        {0: 50, 1: 50},
        silhouette=0.5,
        calinski_harabasz=450.0,
        davies_bouldin=0.7,
        parameters={"n_clusters": 2, "linkage": "ward", "metric": "euclidean"},
    )
    dbscan = _result(
        "dbscan",
        {-1: 30, 0: 40, 1: 30},
        silhouette=0.9,
        calinski_harabasz=900.0,
        davies_bouldin=0.2,
        parameters={"eps": 0.5, "min_samples": 5, "metric": "euclidean"},
    )
    selection = select_best_clustering_result(
        [kmeans_worse, dbscan, agglomerative, kmeans_good]
    )

    candidates = representative_stability_candidates(selection)

    assert [candidate.model for candidate in candidates] == [
        "kmeans",
        "agglomerative",
        "dbscan",
    ]
    assert candidates[0].parameters == kmeans_good.parameters
    assert candidates[1].parameters == agglomerative.parameters
    assert candidates[2].parameters == dbscan.parameters


def test_stability_report_appends_columns_without_changing_comparison(
    features: pd.DataFrame,
) -> None:
    result = _result(
        "kmeans",
        {0: 50, 1: 50},
        parameters={"n_clusters": 2, "random_state": 42, "n_init": 20},
    )
    selection = select_best_clustering_result([result])
    comparison_before = selection.comparison.copy(deep=True)
    selected_before = selection.selected

    stability_results = evaluate_selection_stability(
        features,
        selection,
        _config(n_repetitions=3),
    )
    report = build_stability_report(selection, stability_results)

    assert report.columns.tolist() == [
        *COMPARISON_COLUMNS,
        *STABILITY_REPORT_COLUMNS,
    ]
    assert len(report) == 1
    assert report.loc[0, "stability_repetitions"] == 3
    assert report.loc[0, "stability_successful"] == 3
    assert report.loc[0, "stability_ari_mean"] == pytest.approx(
        stability_results[0].overall_ari.mean  # type: ignore[union-attr]
    )
    assert bool(report.loc[0, "stability_non_noise_available"]) is False
    assert math.isnan(report.loc[0, "stability_non_noise_available_repetitions"])
    assert math.isnan(report.loc[0, "stability_non_noise_unavailable_repetitions"])
    assert "only to DBSCAN" in report.loc[0, "stability_non_noise_reason"]
    assert_frame_equal(selection.comparison, comparison_before)
    assert selection.selected == selected_before


def test_stability_report_requires_matching_results(features: pd.DataFrame) -> None:
    selection = select_best_clustering_result(
        [
            _result(
                "kmeans",
                {0: 50, 1: 50},
                parameters={"n_clusters": 2, "random_state": 42, "n_init": 20},
            )
        ]
    )

    with pytest.raises(ValueError, match="No stability results match"):
        build_stability_report(selection, [])


def test_pipeline_selection_is_unchanged_by_stability_analysis(
    analysis_bundle: AnalysisBundle,
) -> None:
    comparison_before = analysis_bundle.current.selection.comparison.copy(deep=True)
    selected_before = analysis_bundle.current.selection.selected
    features = analysis_bundle.current.profiles.customers.loc[:, list(CUSTOMER_FEATURE_COLUMNS)]

    results = evaluate_selection_stability(
        features,
        analysis_bundle.current.selection,
        analysis_bundle.config.stability,
    )

    assert {result.model for result in results} == {"kmeans", "agglomerative", "dbscan"}
    for result in results:
        assert result.successful_repetitions + result.failed_repetitions == 5
        if result.successful_repetitions:
            assert result.overall_ari is not None
    assert analysis_bundle.current.selection.selected == selected_before
    assert_frame_equal(analysis_bundle.current.selection.comparison, comparison_before)
