from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

import pandas as pd

from cbsi.churn import (
    CHURN_TARGET_COLUMN,
    PREDICTION_WINDOW_DAYS,
    THRESHOLD_POLICY,
    ChurnDataset,
    ChurnDecision,
    ChurnMetrics,
    ChurnModelSelection,
    TemporalChurnSplit,
    build_churn_feature_importance,
    build_customer_overlap_summary,
    build_decision_distribution,
    build_segment_churn_summary,
    build_temporal_churn_split,
    compute_calibration_diagnostics,
    evaluate_churn_models,
    evaluate_churn_scores,
    fit_sigmoid_calibrator,
    predict_churn_risk,
    predict_decision_probabilities,
    select_best_churn_model,
    select_churn_threshold,
)
from cbsi.clustering.models import (
    DBSCAN_EPS_VALUES,
    DBSCAN_MIN_SAMPLES_VALUES,
    K_VALUES,
    evaluate_agglomerative,
    evaluate_dbscan,
    evaluate_kmeans,
)
from cbsi.clustering.preprocessing import prepare_clustering_features
from cbsi.clustering.selection import (
    DEFAULT_SELECTION_CRITERIA,
    ClusteringSelection,
    SelectionCriteria,
    fit_selected_cluster_assignments,
    select_best_clustering_result,
)
from cbsi.clustering.stability import DEFAULT_STABILITY_CONFIG, StabilityConfig
from cbsi.data.ingestion import load_workbook
from cbsi.eda import EdaBundle, build_eda_bundle
from cbsi.features.customer import CUSTOMER_FEATURE_COLUMNS, build_customer_features
from cbsi.preprocessing.transactions import DataQualityReport, split_transactions
from cbsi.profiling import (
    NOISE_CLUSTER,
    NOISE_SEGMENT_LABEL,
    SegmentProfiles,
    build_segment_insights,
    build_segment_profiles,
)


@dataclass(frozen=True)
class AnalysisConfig:
    k_values: tuple[int, ...] = K_VALUES
    dbscan_eps_values: tuple[float, ...] = DBSCAN_EPS_VALUES
    dbscan_min_samples_values: tuple[int, ...] = DBSCAN_MIN_SAMPLES_VALUES
    silhouette_sample_size: int | None = 2_000
    selection_criteria: SelectionCriteria = DEFAULT_SELECTION_CRITERIA
    prediction_window_days: int = PREDICTION_WINDOW_DAYS
    stability: StabilityConfig = DEFAULT_STABILITY_CONFIG


DEFAULT_ANALYSIS_CONFIG = AnalysisConfig()


@dataclass(frozen=True)
class AnalysisMetadata:
    raw_transaction_count: int
    eligible_transaction_count: int
    raw_customer_count: int
    customer_count: int
    invoice_count: int
    monetary_total: float
    total_quantity: float
    average_order_value: float
    first_transaction: pd.Timestamp
    last_transaction: pd.Timestamp
    quality: DataQualityReport

    @property
    def excluded_transaction_count(self) -> int:
        return self.raw_transaction_count - self.eligible_transaction_count


@dataclass(frozen=True)
class SegmentationAnalysis:
    selection: ClusteringSelection
    profiles: SegmentProfiles
    insights: pd.DataFrame = field(repr=False, compare=False)


@dataclass(frozen=True)
class AnalysisBundle:
    config: AnalysisConfig
    metadata: AnalysisMetadata
    current: SegmentationAnalysis
    historical: SegmentationAnalysis
    churn_split: TemporalChurnSplit
    churn_selection: ChurnModelSelection
    churn_decision: ChurnDecision
    test_metrics: ChurnMetrics
    predictions: pd.DataFrame = field(repr=False, compare=False)
    scored_customers: pd.DataFrame = field(repr=False, compare=False)
    feature_importance: pd.DataFrame = field(repr=False, compare=False)
    segment_churn: pd.DataFrame = field(repr=False, compare=False)
    decision_distribution: pd.DataFrame = field(repr=False, compare=False)
    customer_overlap: pd.DataFrame = field(repr=False, compare=False)
    temporal_summary: pd.DataFrame = field(repr=False, compare=False)
    eda: EdaBundle = field(repr=False, compare=False)


def run_analysis(
    workbook_path: str | Path,
    *,
    config: AnalysisConfig = DEFAULT_ANALYSIS_CONFIG,
) -> AnalysisBundle:
    loaded = load_workbook(workbook_path)
    return analyze_transactions(
        loaded.transactions,
        config=config,
        source_sheet_summary=loaded.sheet_summary,
    )


def analyze_transactions(
    transactions: pd.DataFrame,
    *,
    config: AnalysisConfig = DEFAULT_ANALYSIS_CONFIG,
    source_sheet_summary: pd.DataFrame | None = None,
) -> AnalysisBundle:
    prepared = split_transactions(transactions)
    eligible = prepared.purchases
    split = build_temporal_churn_split(
        eligible, prediction_window_days=config.prediction_window_days
    )
    current_features = build_customer_features(eligible, returns=prepared.returns)
    historical_features = build_observation_features(eligible, split.test, prepared.returns)
    current = _analyze_segments(current_features, config)
    historical = _analyze_segments(historical_features, config)
    churn_selection = select_best_churn_model(
        evaluate_churn_models(split.train, split.validation)
    )
    base_model = churn_selection.selected.model
    calibrator = fit_sigmoid_calibrator(base_model, split.validation)
    validation_scores = predict_decision_probabilities(
        base_model, calibrator, split.validation
    )
    threshold = select_churn_threshold(
        validation_scores,
        split.validation.data[CHURN_TARGET_COLUMN].to_numpy(),
    )
    decision_model = replace(base_model, threshold=threshold)
    validation_metrics = evaluate_churn_scores(
        split.validation, validation_scores, threshold=threshold
    )
    test_scores = predict_decision_probabilities(base_model, calibrator, split.test)
    metrics = evaluate_churn_scores(split.test, test_scores, threshold=threshold)
    decision = ChurnDecision(
        calibrator=calibrator,
        threshold=threshold,
        threshold_policy=THRESHOLD_POLICY,
        validation_metrics=validation_metrics,
        test_metrics=metrics,
        validation_diagnostics=compute_calibration_diagnostics(
            validation_scores, split.validation, calibrated=calibrator.available
        ),
        test_diagnostics=compute_calibration_diagnostics(
            test_scores, split.test, calibrated=calibrator.available
        ),
    )
    predictions = predict_churn_risk(decision_model, split.test, probabilities=test_scores)
    segment_churn = build_segment_churn_summary(
        predictions, historical.profiles.customers, historical.profiles.summary
    )
    scored = attach_segment_labels(
        predictions,
        historical.profiles.customers,
        historical.profiles.summary,
    )
    decision_distribution = build_decision_distribution(predictions)
    customer_overlap = build_customer_overlap_summary(split)
    invoice_count = distinct_invoice_count(eligible, current_features)
    monetary_total = float(current_features["monetary"].sum())
    metadata = AnalysisMetadata(
        raw_transaction_count=len(transactions),
        eligible_transaction_count=len(eligible),
        raw_customer_count=int(transactions["customer_id"].nunique()),
        customer_count=len(current_features),
        invoice_count=invoice_count,
        monetary_total=monetary_total,
        total_quantity=float(current_features["total_quantity"].sum()),
        average_order_value=monetary_total / invoice_count,
        first_transaction=eligible["invoice_date"].min(),
        last_transaction=eligible["invoice_date"].max(),
        quality=prepared.report,
    )
    temporal_summary = pd.DataFrame(
        [
            {
                "snapshot": name,
                "observation_end": dataset.observation_end,
                "prediction_end": dataset.prediction_end,
                "observation_transactions": dataset.observation_transaction_count,
                "prediction_transactions": dataset.prediction_transaction_count,
                "customers": dataset.customer_count,
                "active_customers": int(dataset.data[CHURN_TARGET_COLUMN].eq(0).sum()),
                "inactive_customers": int(dataset.data[CHURN_TARGET_COLUMN].eq(1).sum()),
                "prevalence": dataset.prevalence,
            }
            for name, dataset in (
                ("Train", split.train),
                ("Validation", split.validation),
                ("Test", split.test),
            )
        ]
    )
    eda = build_eda_bundle(
        transactions,
        prepared,
        current_features,
        source_sheet_summary=source_sheet_summary,
    )
    return AnalysisBundle(
        config=config,
        metadata=metadata,
        current=current,
        historical=historical,
        churn_split=split,
        churn_selection=churn_selection,
        churn_decision=decision,
        test_metrics=metrics,
        predictions=predictions,
        scored_customers=scored,
        feature_importance=build_churn_feature_importance(base_model),
        segment_churn=segment_churn,
        decision_distribution=decision_distribution,
        customer_overlap=customer_overlap,
        temporal_summary=temporal_summary,
        eda=eda,
    )


def distinct_invoice_count(eligible: pd.DataFrame, features: pd.DataFrame) -> int:
    """Sum per-customer frequency only when no invoice is shared across customers.

    ``frequency`` counts distinct invoices per customer, so its sum equals the distinct
    invoice count only under the one-customer-per-invoice invariant. The check keeps the
    metadata from silently overstating invoices if that invariant ever breaks.
    """
    invoice_count = int(features["frequency"].sum())
    distinct = int(eligible["invoice_no"].nunique(dropna=True))
    if invoice_count != distinct:
        raise ValueError(
            "Eligible purchases contain an invoice assigned to more than one customer; "
            "per-customer frequency cannot be summed into a distinct invoice count"
        )
    return invoice_count


def build_observation_features(
    transactions: pd.DataFrame,
    snapshot: ChurnDataset,
    returns: pd.DataFrame | None = None,
) -> pd.DataFrame:
    observation = transactions.loc[transactions["invoice_date"].le(snapshot.observation_end)]
    features = build_customer_features(
        observation,
        as_of=snapshot.observation_end + pd.Timedelta(days=1),
        returns=returns,
    )
    if set(features["customer_id"]) != set(snapshot.data["customer_id"]):
        raise ValueError("Historical segmentation requires exact churn snapshot customer coverage")
    return features.loc[:, list(CUSTOMER_FEATURE_COLUMNS)].copy(deep=True)


def attach_segment_labels(
    predictions: pd.DataFrame,
    profiled_customers: pd.DataFrame,
    segment_summary: pd.DataFrame,
) -> pd.DataFrame:
    """Join predictions to customer profiles and label DBSCAN noise explicitly.

    Noise customers keep their ``-1`` cluster in customer-level records and are labelled
    ``Noise / Unassigned``; a non-noise customer without a genuine segment label is an error.
    """
    scored = predictions.merge(
        profiled_customers,
        on="customer_id",
        how="left",
        sort=False,
        validate="one_to_one",
    ).merge(
        segment_summary.loc[:, ["cluster", "segment_label"]],
        on="cluster",
        how="left",
        sort=False,
        validate="many_to_one",
    )
    missing_label = scored["segment_label"].isna()
    is_noise = scored["cluster"].eq(NOISE_CLUSTER)
    if (missing_label & ~is_noise).any():
        raise ValueError("Every non-noise scored customer must map to one segment label")
    if (is_noise & ~missing_label).any():
        raise ValueError("DBSCAN noise must not be merged into a normal segment label")
    scored.loc[missing_label, "segment_label"] = NOISE_SEGMENT_LABEL
    return scored


def filter_scored_customers(
    customers: pd.DataFrame,
    *,
    clusters: tuple[int, ...] | None = None,
    segment_labels: tuple[str, ...] | None = None,
    countries: tuple[str, ...] | None = None,
    decision_categories: tuple[str, ...] | None = None,
    probability_range: tuple[float, float] = (0.0, 1.0),
    customer_id: str = "",
) -> pd.DataFrame:
    minimum, maximum = probability_range
    if not 0 <= minimum <= maximum <= 1:
        raise ValueError("Probability range must satisfy 0 <= minimum <= maximum <= 1")
    mask = customers["churn_probability"].between(minimum, maximum)
    for column, values in (
        ("cluster", clusters),
        ("segment_label", segment_labels),
        ("country", countries),
        ("decision_category", decision_categories),
    ):
        if values is not None:
            mask &= customers[column].isin(values)
    if customer_id.strip():
        mask &= customers["customer_id"].astype(str).str.contains(customer_id.strip(), regex=False)
    return customers.loc[mask].copy(deep=True)


def _analyze_segments(features: pd.DataFrame, config: AnalysisConfig) -> SegmentationAnalysis:
    dataset = prepare_clustering_features(features)
    results = [
        *evaluate_kmeans(
            dataset,
            k_values=config.k_values,
            silhouette_sample_size=config.silhouette_sample_size,
        ),
        *evaluate_agglomerative(
            dataset,
            k_values=config.k_values,
            silhouette_sample_size=config.silhouette_sample_size,
        ),
        *evaluate_dbscan(
            dataset,
            eps_values=config.dbscan_eps_values,
            min_samples_values=config.dbscan_min_samples_values,
            silhouette_sample_size=config.silhouette_sample_size,
        ),
    ]
    selection = select_best_clustering_result(results, criteria=config.selection_criteria)
    assignments = fit_selected_cluster_assignments(dataset, selection)
    profiles = build_segment_profiles(features, assignments)
    return SegmentationAnalysis(selection, profiles, build_segment_insights(profiles.summary))
