from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.app.pipeline import (
    DEFAULT_ANALYSIS_CONFIG,
    AnalysisConfig,
    analyze_transactions,
)
from cbsi.churn import PREDICTION_WINDOW_DAYS, TARGET_CAVEAT, TARGET_DEFINITION
from cbsi.churn.calibration import (
    CALIBRATION_METHOD,
    MIN_CALIBRATION_CLASS_SAMPLES,
    MIN_CALIBRATION_SAMPLES,
)
from cbsi.churn.models import DEFAULT_CLASSIFICATION_THRESHOLD, THRESHOLD_POLICY
from cbsi.clustering.models import (
    DBSCAN_EPS_VALUES,
    DBSCAN_MIN_SAMPLES_VALUES,
    K_VALUES,
    KMEANS_N_INIT,
    KMEANS_RANDOM_STATE,
)
from cbsi.clustering.preprocessing import CLUSTERING_FEATURES
from cbsi.clustering.selection import DEFAULT_SELECTION_CRITERIA
from cbsi.clustering.stability import DEFAULT_STABILITY_CONFIG
from cbsi.config import (
    DEFAULT_INDUSTRY_PROFILE,
    ONLINE_RETAIL_II_PROFILE,
    RETAIL_BASE_PROFILE,
    RETAIL_CLUSTERING_SPEC,
    RETAIL_COLUMN_RECOGNITION,
    RETAIL_DUPLICATE_POLICY,
    RETAIL_FEATURE_SPEC,
    RETAIL_INSIGHT_SPEC,
    RETAIL_KPI_REF,
    RETAIL_ROW_DISPOSITION,
    RETAIL_SOURCE_ADAPTER,
    RETAIL_TARGET_DEFINITION,
    ColumnRename,
    CutoffRule,
    DataSufficiency,
    DuplicatePolicy,
    IndustryProfile,
    LabelSpec,
    SelectionPolicy,
    TargetDefinition,
)
from cbsi.data.ingestion import EXPECTED_SHEETS, SOURCE_TO_CANONICAL
from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.features.customer import (
    ACTIVE_MAX_RECENCY_DAYS,
    LAPSING_MAX_RECENCY_DAYS,
    LIFECYCLE_STAGES,
    NEW_CUSTOMER_MAX_TENURE_DAYS,
    NUMERIC_FEATURE_COLUMNS,
)
from cbsi.preprocessing.transactions import CANCELLATION_PREFIX, DataQualityReport
from cbsi.profiling.insights import (
    HIGH_INDEX_THRESHOLD,
    LOW_INDEX_THRESHOLD,
    PRIORITIES,
    STRATEGY_CATEGORIES,
)

_SPEC_FIELDS = (
    "return_rules",
    "duplicate_policy",
    "row_disposition",
    "column_recognition",
    "feature_engineering",
    "target_definition",
    "clustering",
    "insights",
    "kpis",
)


def test_retail_profile_identity_and_lineage() -> None:
    assert DEFAULT_INDUSTRY_PROFILE is ONLINE_RETAIL_II_PROFILE
    assert ONLINE_RETAIL_II_PROFILE.id == "retail.online_retail_ii"
    assert ONLINE_RETAIL_II_PROFILE.extends == RETAIL_BASE_PROFILE.id == "retail.base"
    assert RETAIL_BASE_PROFILE.extends is None
    assert ONLINE_RETAIL_II_PROFILE.version == RETAIL_BASE_PROFILE.version == "1.0.0"
    assert ONLINE_RETAIL_II_PROFILE.canonical_schema_version == "cbsi-canonical/1.0.0"
    assert ONLINE_RETAIL_II_PROFILE.active_modules == ("commerce",)
    assert ONLINE_RETAIL_II_PROFILE.required_fields == TRANSACTION_COLUMNS
    assert tuple(adapter.kind for adapter in ONLINE_RETAIL_II_PROFILE.source_adapters) == (
        "excel",
    )


def test_base_profile_is_reusable_and_has_no_concrete_source() -> None:
    assert RETAIL_BASE_PROFILE.source_adapters == ()
    assert RETAIL_BASE_PROFILE.extends is None


def test_adapter_reuses_immutable_base_specs() -> None:
    for name in _SPEC_FIELDS:
        assert getattr(ONLINE_RETAIL_II_PROFILE, name) is getattr(
            RETAIL_BASE_PROFILE, name
        )


def test_industry_profile_has_seventeen_fields() -> None:
    assert len(IndustryProfile.__dataclass_fields__) == 17


def test_target_definition_has_sixteen_fields() -> None:
    assert len(TargetDefinition.__dataclass_fields__) == 16


def test_source_adapter_matches_ingestion_constants() -> None:
    adapter = RETAIL_SOURCE_ADAPTER
    assert adapter.expected_sheets == EXPECTED_SHEETS
    mapping = {rename.source_name: rename.canonical_name for rename in adapter.column_mapping}
    assert mapping == SOURCE_TO_CANONICAL
    assert tuple(rename.canonical_name for rename in adapter.column_mapping) == (
        TRANSACTION_COLUMNS
    )


def test_column_recognition_profile_covers_canonical_fields() -> None:
    recognition = RETAIL_COLUMN_RECOGNITION
    assert tuple(field for field, _ in recognition.column_synonyms) == TRANSACTION_COLUMNS
    assert tuple(field for field, _ in recognition.value_shape_hints) == TRANSACTION_COLUMNS
    assert recognition.low_confidence_threshold == 0.60


def test_return_and_duplicate_policy_match_behaviour() -> None:
    rules = DEFAULT_INDUSTRY_PROFILE.return_rules
    assert rules.cancellation_invoice_prefix == CANCELLATION_PREFIX
    assert rules.negative_quantity_is_return is True
    assert rules.stores_return_magnitude is True

    duplicate = RETAIL_DUPLICATE_POLICY
    assert duplicate.policy == "collapse_exact"
    assert duplicate.version == "1.0.0"
    assert "drop_duplicates" in duplicate.applied_at


def test_row_disposition_is_a_seven_bucket_partition() -> None:
    taxonomy = RETAIL_ROW_DISPOSITION
    assert len(taxonomy.buckets) == 7
    names = tuple(bucket.name for bucket in taxonomy.buckets)
    assert taxonomy.precedence == names
    assert tuple(bucket.report_field for bucket in taxonomy.buckets) == (
        "duplicate_rows",
        "missing_customer_rows",
        "return_rows",
        "invalid_date_rows",
        "invalid_quantity_rows",
        "invalid_price_rows",
        "eligible_purchase_rows",
    )
    eligible = [bucket for bucket in taxonomy.buckets if bucket.outcome == "eligible"]
    assert len(eligible) == 1
    assert eligible[0].name == "eligible"
    assert taxonomy.precedence[-1] == "eligible"


def test_row_disposition_report_fields_exist_on_quality_report() -> None:
    fields = DataQualityReport.__dataclass_fields__
    for bucket in RETAIL_ROW_DISPOSITION.buckets:
        assert bucket.report_field in fields


def test_feature_spec_matches_customer_feature_constants() -> None:
    spec = RETAIL_FEATURE_SPEC
    assert spec.numeric_features == NUMERIC_FEATURE_COLUMNS
    assert tuple(item.name for item in spec.numeric_definitions) == NUMERIC_FEATURE_COLUMNS
    assert spec.clustering_features == CLUSTERING_FEATURES
    assert spec.lifecycle_stages == LIFECYCLE_STAGES
    assert spec.derived_features == (
        "tenure_days",
        "return_rate",
        "lifecycle_stage",
        "country",
    )
    assert spec.new_customer_max_tenure_days == NEW_CUSTOMER_MAX_TENURE_DAYS == 90
    assert spec.active_max_recency_days == ACTIVE_MAX_RECENCY_DAYS == 90
    assert spec.lapsing_max_recency_days == LAPSING_MAX_RECENCY_DAYS == 180


def test_clustering_spec_matches_candidate_grid() -> None:
    spec = RETAIL_CLUSTERING_SPEC
    assert spec.models == ("kmeans", "agglomerative", "dbscan")
    assert spec.k_values == K_VALUES
    assert spec.dbscan_eps_values == DBSCAN_EPS_VALUES
    assert spec.dbscan_min_samples_values == DBSCAN_MIN_SAMPLES_VALUES
    assert spec.kmeans_random_state == KMEANS_RANDOM_STATE
    assert spec.kmeans_n_init == KMEANS_N_INIT
    assert spec.candidate_count == 46
    assert spec.candidate_count == (
        2 * len(K_VALUES) + len(DBSCAN_EPS_VALUES) * len(DBSCAN_MIN_SAMPLES_VALUES)
    )
    assert spec.selection.min_clusters == DEFAULT_SELECTION_CRITERIA.min_clusters
    assert spec.selection.max_noise_fraction == DEFAULT_SELECTION_CRITERIA.max_noise_fraction
    assert spec.selection.min_cluster_fraction == DEFAULT_SELECTION_CRITERIA.min_cluster_fraction
    assert (
        spec.selection.max_cluster_size_ratio
        == DEFAULT_SELECTION_CRITERIA.max_cluster_size_ratio
    )
    assert spec.stability.n_repetitions == DEFAULT_STABILITY_CONFIG.n_repetitions
    assert spec.stability.sample_fraction == DEFAULT_STABILITY_CONFIG.sample_fraction
    assert spec.stability.random_state == DEFAULT_STABILITY_CONFIG.random_state
    assert spec.stability.lower_percentile == DEFAULT_STABILITY_CONFIG.lower_percentile
    assert (
        spec.stability.min_non_noise_customers
        == DEFAULT_STABILITY_CONFIG.min_non_noise_customers
    )


def test_insight_and_kpi_specs_match_registry_constants() -> None:
    spec = RETAIL_INSIGHT_SPEC
    assert spec.high_index_threshold == HIGH_INDEX_THRESHOLD == 1.20
    assert spec.low_index_threshold == LOW_INDEX_THRESHOLD == 0.80
    assert spec.strategy_categories == STRATEGY_CATEGORIES
    assert spec.priorities == PRIORITIES
    assert spec.max_risks == spec.max_opportunities == 3
    assert RETAIL_KPI_REF.registry == "cbsi.profiling.kpis"
    assert RETAIL_KPI_REF.version == "unversioned"


def test_retail_target_matches_churn_behaviour() -> None:
    target = RETAIL_TARGET_DEFINITION
    assert target.target_kind == "inactivity"
    assert target.definition_version == "1.0.0"
    assert target.prediction_horizon_days == PREDICTION_WINDOW_DAYS == 90
    assert target.labels.positive_label == "churned"
    assert target.labels.negative_label == "active"
    assert target.observation_cutoff_rule.exclusive is True
    assert target.event_or_status_interpretation == TARGET_DEFINITION
    assert target.gross_vs_net_convention == TARGET_CAVEAT
    assert target.required_history.minimum_pre_cutoff_purchases == 1

    sufficiency = target.data_sufficiency
    assert sufficiency.min_calibration_samples == MIN_CALIBRATION_SAMPLES == 30
    assert sufficiency.min_calibration_class_samples == MIN_CALIBRATION_CLASS_SAMPLES == 10
    assert sufficiency.snapshot_count == 3
    assert sufficiency.snapshot_stride_days == PREDICTION_WINDOW_DAYS
    assert sufficiency.requires_non_constant_scores is True
    assert "InsufficientClassDiversityError" in sufficiency.single_class_policy

    evaluation = target.evaluation_requirements
    assert evaluation.selection_metric_order == ("pr_auc", "roc_auc", "f1", "name")
    assert evaluation.calibration_method == CALIBRATION_METHOD == "sigmoid"
    assert evaluation.default_threshold == DEFAULT_CLASSIFICATION_THRESHOLD == 0.50
    assert evaluation.threshold_policy == THRESHOLD_POLICY
    assert evaluation.test_scored_once is True

    assert target.provenance.config_version == "retail.online_retail_ii@1.0.0"
    assert target.provenance.source_references


def test_configuration_is_immutable() -> None:
    with pytest.raises(FrozenInstanceError):
        DEFAULT_INDUSTRY_PROFILE.id = "changed"
    with pytest.raises(FrozenInstanceError):
        RETAIL_TARGET_DEFINITION.prediction_horizon_days = 30
    assert isinstance(DEFAULT_INDUSTRY_PROFILE.source_adapters, tuple)
    assert isinstance(RETAIL_ROW_DISPOSITION.precedence, tuple)
    assert isinstance(RETAIL_CLUSTERING_SPEC.k_values, tuple)


def test_industry_profile_requires_all_fields() -> None:
    with pytest.raises(TypeError):
        IndustryProfile()  # type: ignore[call-arg]


def test_industry_profile_rejects_empty_identity() -> None:
    with pytest.raises(ValueError, match="Profile id"):
        replace(DEFAULT_INDUSTRY_PROFILE, id="")


def test_industry_profile_rejects_self_extension() -> None:
    with pytest.raises(ValueError, match="must differ"):
        replace(
            ONLINE_RETAIL_II_PROFILE, extends=ONLINE_RETAIL_II_PROFILE.id
        )


def test_industry_profile_rejects_wrong_nested_types() -> None:
    with pytest.raises(ValueError, match="target_definition must be a TargetDefinition"):
        replace(DEFAULT_INDUSTRY_PROFILE, target_definition="not-a-target")
    with pytest.raises(ValueError, match="clustering must be a ClusteringSpec"):
        replace(DEFAULT_INDUSTRY_PROFILE, clustering="not-a-clustering")


def test_industry_profile_rejects_untuple_adapter_collection() -> None:
    with pytest.raises(ValueError, match="tuple of SourceAdapterSpec"):
        replace(DEFAULT_INDUSTRY_PROFILE, source_adapters=[RETAIL_SOURCE_ADAPTER])


def test_industry_profile_rejects_empty_modules() -> None:
    with pytest.raises(ValueError, match="Active modules"):
        replace(DEFAULT_INDUSTRY_PROFILE, active_modules=())


def test_target_definition_rejects_bad_fields() -> None:
    with pytest.raises(ValueError, match="Target kind"):
        replace(RETAIL_TARGET_DEFINITION, target_kind="")
    with pytest.raises(ValueError, match="Prediction horizon"):
        replace(RETAIL_TARGET_DEFINITION, prediction_horizon_days=0)
    with pytest.raises(ValueError, match="labels must be a LabelSpec"):
        replace(RETAIL_TARGET_DEFINITION, labels="not-a-label")
    with pytest.raises(ValueError, match="evaluation_requirements"):
        replace(RETAIL_TARGET_DEFINITION, evaluation_requirements="bad")
    with pytest.raises(ValueError, match="provenance must be a ProvenanceRef"):
        replace(RETAIL_TARGET_DEFINITION, provenance="bad")


def test_cutoff_must_be_exclusive() -> None:
    with pytest.raises(ValueError, match="exclusive by contract"):
        CutoffRule(exclusive=False, derivation="inclusive window")


def test_labels_must_differ() -> None:
    with pytest.raises(ValueError, match="must differ"):
        LabelSpec(
            positive_label="same",
            positive_meaning="a",
            negative_label="same",
            negative_meaning="b",
        )


def test_data_sufficiency_rejects_class_minimum_above_total() -> None:
    with pytest.raises(ValueError, match="cannot exceed"):
        DataSufficiency(
            min_calibration_samples=10,
            min_calibration_class_samples=20,
            requires_non_constant_scores=True,
            snapshot_count=3,
            snapshot_stride_days=90,
            single_class_policy="raise",
        )


def test_duplicate_policy_rejects_unknown_policy() -> None:
    with pytest.raises(ValueError, match="must be one of"):
        DuplicatePolicy(
            policy="fuzzy_match",
            applied_at="x",
            version="1.0.0",
            description="x",
        )


def test_row_disposition_rejects_bad_precedence_and_missing_eligible() -> None:
    with pytest.raises(ValueError, match="permutation"):
        replace(RETAIL_ROW_DISPOSITION, precedence=("duplicate",))
    demoted = tuple(
        replace(bucket, outcome="excluded") if bucket.name == "eligible" else bucket
        for bucket in RETAIL_ROW_DISPOSITION.buckets
    )
    with pytest.raises(ValueError, match="Exactly one"):
        replace(RETAIL_ROW_DISPOSITION, buckets=demoted)


def test_feature_spec_requires_matching_definitions() -> None:
    with pytest.raises(ValueError, match="match the numeric feature order"):
        replace(
            RETAIL_FEATURE_SPEC,
            numeric_definitions=RETAIL_FEATURE_SPEC.numeric_definitions[:-1],
        )


def test_selection_policy_rejects_single_cluster() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        SelectionPolicy(
            min_clusters=1,
            max_noise_fraction=0.10,
            min_cluster_fraction=0.02,
            max_cluster_size_ratio=10.0,
        )


def test_insight_spec_rejects_inverted_thresholds() -> None:
    with pytest.raises(ValueError, match="0 < low < 1 < high"):
        replace(RETAIL_INSIGHT_SPEC, high_index_threshold=0.90)


def test_clustering_spec_rejects_wrong_nested_policy() -> None:
    with pytest.raises(ValueError, match="selection must be a SelectionPolicy"):
        replace(RETAIL_CLUSTERING_SPEC, selection="bad")


def test_default_analysis_config_uses_profile_horizon() -> None:
    config = AnalysisConfig()
    assert config.prediction_window_days == (
        DEFAULT_INDUSTRY_PROFILE.target_definition.prediction_horizon_days
    )
    assert DEFAULT_ANALYSIS_CONFIG.prediction_window_days == PREDICTION_WINDOW_DAYS == 90


def test_profile_derived_horizon_is_behaviour_identical(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig
) -> None:
    from_profile = analyze_transactions(
        app_transactions,
        config=replace(
            app_config,
            prediction_window_days=DEFAULT_ANALYSIS_CONFIG.prediction_window_days,
        ),
    )
    explicit = analyze_transactions(
        app_transactions,
        config=replace(
            app_config, prediction_window_days=PREDICTION_WINDOW_DAYS
        ),
    )
    assert from_profile.metadata == explicit.metadata
    assert_frame_equal(from_profile.predictions, explicit.predictions)
    assert_frame_equal(from_profile.segment_churn, explicit.segment_churn)
    assert from_profile.churn_decision.threshold == explicit.churn_decision.threshold


def test_adapter_rejects_empty_expected_sheets() -> None:
    with pytest.raises(ValueError, match="Expected sheets must not be empty"):
        replace(RETAIL_SOURCE_ADAPTER, expected_sheets=())


def test_adapter_rejects_duplicate_expected_sheets() -> None:
    with pytest.raises(ValueError, match="Expected sheets entries must be unique"):
        replace(
            RETAIL_SOURCE_ADAPTER,
            expected_sheets=(EXPECTED_SHEETS[0], EXPECTED_SHEETS[0]),
        )


def test_adapter_rejects_duplicate_source_names() -> None:
    with pytest.raises(ValueError, match="source names entries must be unique"):
        replace(
            RETAIL_SOURCE_ADAPTER,
            column_mapping=(
                ColumnRename(source_name="Invoice", canonical_name="invoice_no"),
                ColumnRename(source_name="Invoice", canonical_name="description"),
            ),
        )


def test_adapter_rejects_duplicate_canonical_targets() -> None:
    with pytest.raises(ValueError, match="canonical names entries must be unique"):
        replace(
            RETAIL_SOURCE_ADAPTER,
            column_mapping=(
                ColumnRename(source_name="Invoice", canonical_name="invoice_no"),
                ColumnRename(source_name="StockCode", canonical_name="invoice_no"),
            ),
        )


def test_custom_profile_horizon_does_not_change_config_default() -> None:
    """A custom profile's declared horizon is metadata, not an engine input.

    ``AnalysisConfig.prediction_window_days`` is seeded once from the default profile and
    is configured independently of ``profile``: supplying a profile whose
    ``target_definition.prediction_horizon_days`` differs leaves the engine horizon at the
    default value unless ``prediction_window_days`` is also set explicitly.
    """
    custom_target = replace(
        DEFAULT_INDUSTRY_PROFILE.target_definition, prediction_horizon_days=30
    )
    custom_profile = replace(DEFAULT_INDUSTRY_PROFILE, target_definition=custom_target)
    config = AnalysisConfig(profile=custom_profile)

    assert custom_profile.target_definition.prediction_horizon_days == 30
    assert config.prediction_window_days == (
        DEFAULT_INDUSTRY_PROFILE.target_definition.prediction_horizon_days
    )
    assert replace(config, prediction_window_days=45).prediction_window_days == 45


def test_engine_horizon_follows_config_not_profile_horizon(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig
) -> None:
    """The temporal split uses ``config.prediction_window_days``, not the profile horizon."""
    custom_target = replace(
        DEFAULT_INDUSTRY_PROFILE.target_definition, prediction_horizon_days=30
    )
    custom_profile = replace(DEFAULT_INDUSTRY_PROFILE, target_definition=custom_target)
    config = replace(app_config, profile=custom_profile)

    bundle = analyze_transactions(app_transactions, config=config)

    assert custom_profile.target_definition.prediction_horizon_days == 30
    assert config.prediction_window_days == PREDICTION_WINDOW_DAYS
    for snapshot in (
        bundle.churn_split.train,
        bundle.churn_split.validation,
        bundle.churn_split.test,
    ):
        horizon = snapshot.prediction_end - snapshot.observation_end
        assert horizon == pd.Timedelta(days=PREDICTION_WINDOW_DAYS)
