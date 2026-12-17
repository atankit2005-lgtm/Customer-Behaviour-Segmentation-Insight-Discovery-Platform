"""The default retail profiles, transcribed from the existing verified behaviour.

``RETAIL_BASE_PROFILE`` holds the reusable retail defaults. ``ONLINE_RETAIL_II_PROFILE``
extends it with the workbook-specific source adapter. Every value below is read from the
existing implementation constants (imported, never retyped) so the profile is a faithful
transcription rather than a re-specification of analytical behaviour.
"""

from __future__ import annotations

from typing import Final

from cbsi.churn.calibration import (
    CALIBRATION_METHOD,
    MIN_CALIBRATION_CLASS_SAMPLES,
    MIN_CALIBRATION_SAMPLES,
)
from cbsi.churn.dataset import (
    PREDICTION_WINDOW_DAYS,
    TARGET_CAVEAT,
    TARGET_DEFINITION,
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
from cbsi.config.profile import (
    ClusteringSpec,
    ColumnRecognitionSpec,
    ColumnRename,
    DuplicatePolicy,
    FeatureDefinition,
    FeatureSpec,
    IndustryProfile,
    InsightSpec,
    KpiRegistryRef,
    ReturnRuleSet,
    RowDispositionBucket,
    RowDispositionTaxonomy,
    SelectionPolicy,
    SourceAdapterSpec,
    StabilityPolicy,
)
from cbsi.config.target import (
    CutoffRule,
    DataSufficiency,
    EvaluationRequirements,
    HistoryRequirement,
    LabelSpec,
    ProvenanceRef,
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
from cbsi.preprocessing.transactions import CANCELLATION_PREFIX
from cbsi.profiling.insights import (
    HIGH_INDEX_THRESHOLD,
    LOW_INDEX_THRESHOLD,
    PRIORITIES,
    STRATEGY_CATEGORIES,
)

_CANONICAL_SCHEMA_VERSION: Final[str] = "cbsi-canonical/1.0.0"
_ACTIVE_MODULES: Final[tuple[str, ...]] = ("commerce",)

_RETAIL_COLUMN_MAPPING: Final[tuple[ColumnRename, ...]] = tuple(
    ColumnRename(source_name=source, canonical_name=canonical)
    for source, canonical in SOURCE_TO_CANONICAL.items()
)

RETAIL_COLUMN_RECOGNITION: Final[ColumnRecognitionSpec] = ColumnRecognitionSpec(
    column_synonyms=(
        (
            "invoice_no",
            ("invoice_no", "invoice", "invoiceno", "invoiceid", "transactionid", "orderid"),
        ),
        ("stock_code", ("stock_code", "stockcode", "productcode", "sku", "itemcode")),
        ("description", ("description", "productdescription", "itemdescription")),
        ("quantity", ("quantity", "qty", "units")),
        (
            "invoice_date",
            (
                "invoice_date",
                "invoicedate",
                "date",
                "orderdate",
                "purchasedate",
                "transactiondate",
            ),
        ),
        ("unit_price", ("unit_price", "price", "unitprice", "unitcost", "priceperunit")),
        (
            "customer_id",
            ("customer_id", "customerid", "custid", "clientid", "customeridentifier"),
        ),
        ("country", ("country", "countryname", "nation")),
    ),
    value_shape_hints=(
        ("invoice_no", "identifier"),
        ("stock_code", "identifier"),
        ("description", "text"),
        ("quantity", "numeric"),
        ("invoice_date", "date"),
        ("unit_price", "numeric"),
        ("customer_id", "identifier"),
        ("country", "text"),
    ),
    low_confidence_threshold=0.60,
)

RETAIL_SOURCE_ADAPTER: Final[SourceAdapterSpec] = SourceAdapterSpec(
    kind="excel",
    expected_sheets=EXPECTED_SHEETS,
    column_mapping=_RETAIL_COLUMN_MAPPING,
    description=(
        "Both Online Retail II worksheets are read and the eight source columns are "
        "renamed to the canonical transaction schema before analysis."
    ),
)

RETAIL_RETURN_RULES: Final[ReturnRuleSet] = ReturnRuleSet(
    cancellation_invoice_prefix=CANCELLATION_PREFIX,
    negative_quantity_is_return=True,
    stores_return_magnitude=True,
    description=(
        "A cancellation (invoice number prefixed with 'C') or a negative-quantity line is "
        "treated as a return; usable return quantities are stored as absolute magnitude."
    ),
)

RETAIL_DUPLICATE_POLICY: Final[DuplicatePolicy] = DuplicatePolicy(
    policy="collapse_exact",
    applied_at="preprocessing.split_transactions raw.drop_duplicates",
    version="1.0.0",
    description=(
        "Exact duplicate source rows are collapsed before any other cleaning, preserving "
        "the first occurrence; no fuzzy or key-based deduplication is applied."
    ),
)

RETAIL_ROW_DISPOSITION: Final[RowDispositionTaxonomy] = RowDispositionTaxonomy(
    reference="docs/product/stage_12_data_architecture/ingestion_architecture.md §6.3",
    version="1.0.0",
    buckets=(
        RowDispositionBucket(
            name="duplicate",
            report_field="duplicate_rows",
            outcome="excluded",
            description="Exact duplicate source rows collapsed by the duplicate policy.",
        ),
        RowDispositionBucket(
            name="missing_customer",
            report_field="missing_customer_rows",
            outcome="excluded",
            description="Rows without a usable customer identifier.",
        ),
        RowDispositionBucket(
            name="return",
            report_field="return_rows",
            outcome="excluded",
            description=(
                "Cancellations or negative-quantity returns; unusable returns are a "
                "sub-breakdown of this bucket."
            ),
        ),
        RowDispositionBucket(
            name="invalid_date",
            report_field="invalid_date_rows",
            outcome="excluded",
            description="Remaining rows whose invoice date cannot be parsed.",
        ),
        RowDispositionBucket(
            name="invalid_quantity",
            report_field="invalid_quantity_rows",
            outcome="excluded",
            description="Remaining rows with a non-finite or non-positive quantity.",
        ),
        RowDispositionBucket(
            name="invalid_price",
            report_field="invalid_price_rows",
            outcome="excluded",
            description="Remaining rows with a non-finite or non-positive unit price.",
        ),
        RowDispositionBucket(
            name="eligible",
            report_field="eligible_purchase_rows",
            outcome="eligible",
            description=(
                "Remaining eligible purchase rows that feed features, clustering and churn."
            ),
        ),
    ),
    precedence=(
        "duplicate",
        "missing_customer",
        "return",
        "invalid_date",
        "invalid_quantity",
        "invalid_price",
        "eligible",
    ),
    notes=(
        "The seven buckets are mutually exclusive and sum to the input row count. "
        "unusable_return_rows is a sub-count of return_rows, not a separate top-level bucket."
    ),
)

_RETAIL_NUMERIC_DEFINITIONS: Final[tuple[FeatureDefinition, ...]] = (
    FeatureDefinition(
        "recency_days",
        "Whole calendar days between the normalized cutoff date and the latest eligible "
        "purchase date.",
    ),
    FeatureDefinition("frequency", "Count of distinct eligible invoices."),
    FeatureDefinition(
        "monetary", "Sum of quantity multiplied by unit price over eligible purchases."
    ),
    FeatureDefinition("total_quantity", "Sum of quantities over eligible purchases."),
    FeatureDefinition("active_days", "Count of distinct eligible purchase dates."),
    FeatureDefinition("avg_order_value", "monetary divided by frequency."),
    FeatureDefinition("avg_items_per_invoice", "total_quantity divided by frequency."),
    FeatureDefinition("unique_products", "Count of distinct eligible stock codes."),
    FeatureDefinition(
        "purchase_span_days",
        "Whole days between the first and last eligible purchase timestamps.",
    ),
)

RETAIL_FEATURE_SPEC: Final[FeatureSpec] = FeatureSpec(
    numeric_features=NUMERIC_FEATURE_COLUMNS,
    derived_features=("tenure_days", "return_rate", "lifecycle_stage", "country"),
    clustering_features=CLUSTERING_FEATURES,
    lifecycle_stages=LIFECYCLE_STAGES,
    numeric_definitions=_RETAIL_NUMERIC_DEFINITIONS,
    new_customer_max_tenure_days=NEW_CUSTOMER_MAX_TENURE_DAYS,
    active_max_recency_days=ACTIVE_MAX_RECENCY_DAYS,
    lapsing_max_recency_days=LAPSING_MAX_RECENCY_DAYS,
    transform=(
        f"log1p followed by StandardScaler on the {len(NUMERIC_FEATURE_COLUMNS)} numeric "
        "clustering features."
    ),
    description=(
        "One leakage-safe row per customer aggregated over eligible purchases strictly "
        "before the cutoff. lifecycle_stage is New when tenure <= 90 calendar days, Active "
        "when recency <= 90 days, Lapsing when recency <= 180 days, otherwise Dormant; "
        "return_rate is returned units divided by purchased units, capped at 1.0."
    ),
)

RETAIL_SELECTION_POLICY: Final[SelectionPolicy] = SelectionPolicy(
    min_clusters=DEFAULT_SELECTION_CRITERIA.min_clusters,
    max_noise_fraction=DEFAULT_SELECTION_CRITERIA.max_noise_fraction,
    min_cluster_fraction=DEFAULT_SELECTION_CRITERIA.min_cluster_fraction,
    max_cluster_size_ratio=DEFAULT_SELECTION_CRITERIA.max_cluster_size_ratio,
)

RETAIL_STABILITY_POLICY: Final[StabilityPolicy] = StabilityPolicy(
    n_repetitions=DEFAULT_STABILITY_CONFIG.n_repetitions,
    sample_fraction=DEFAULT_STABILITY_CONFIG.sample_fraction,
    random_state=DEFAULT_STABILITY_CONFIG.random_state,
    lower_percentile=DEFAULT_STABILITY_CONFIG.lower_percentile,
    min_non_noise_customers=DEFAULT_STABILITY_CONFIG.min_non_noise_customers,
)

_RETAIL_CANDIDATE_COUNT: Final[int] = (
    2 * len(K_VALUES) + len(DBSCAN_EPS_VALUES) * len(DBSCAN_MIN_SAMPLES_VALUES)
)

RETAIL_CLUSTERING_SPEC: Final[ClusteringSpec] = ClusteringSpec(
    models=("kmeans", "agglomerative", "dbscan"),
    k_values=K_VALUES,
    dbscan_eps_values=DBSCAN_EPS_VALUES,
    dbscan_min_samples_values=DBSCAN_MIN_SAMPLES_VALUES,
    kmeans_random_state=KMEANS_RANDOM_STATE,
    kmeans_n_init=KMEANS_N_INIT,
    selection=RETAIL_SELECTION_POLICY,
    stability=RETAIL_STABILITY_POLICY,
    description=(
        f"{_RETAIL_CANDIDATE_COUNT} candidate configurations (KMeans and Agglomerative over "
        "k, DBSCAN over eps and min_samples); log1p then StandardScaler; ordinal rank-sum "
        "selection with the existing eligibility gates and reproducible stability sampling."
    ),
)

RETAIL_INSIGHT_SPEC: Final[InsightSpec] = InsightSpec(
    high_index_threshold=HIGH_INDEX_THRESHOLD,
    low_index_threshold=LOW_INDEX_THRESHOLD,
    strategy_categories=STRATEGY_CATEGORIES,
    priorities=PRIORITIES,
    max_risks=3,
    max_opportunities=3,
    causality_statement=(
        "Every rationale is a descriptive association in the observed cohort, not evidence "
        "that the recommended actions change customer behaviour."
    ),
)

RETAIL_KPI_REF: Final[KpiRegistryRef] = KpiRegistryRef(
    registry="cbsi.profiling.kpis",
    version="unversioned",
)

RETAIL_TARGET_DEFINITION: Final[TargetDefinition] = TargetDefinition(
    definition_version="1.0.0",
    target_kind="inactivity",
    business_meaning=(
        f"Churn means no eligible purchase during the {PREDICTION_WINDOW_DAYS}-day "
        "prediction window that follows the observation cutoff."
    ),
    labels=LabelSpec(
        positive_label="churned",
        positive_meaning=(
            "No eligible purchase in the prediction window (cutoff start exclusive, "
            "window end inclusive)."
        ),
        negative_label="active",
        negative_meaning="At least one eligible purchase in the prediction window.",
    ),
    eligible_population=(
        "Customers with at least one eligible purchase strictly before the observation "
        "cutoff."
    ),
    observation_cutoff_rule=CutoffRule(
        exclusive=True,
        derivation=(
            "Derived from the transaction timeline; only purchases with invoice_date "
            "strictly before the cutoff are history."
        ),
    ),
    observation_window=(
        "Activity-derived: all eligible purchases strictly before the cutoff, with no fixed "
        "history length."
    ),
    prediction_horizon_days=PREDICTION_WINDOW_DAYS,
    required_history=HistoryRequirement(
        minimum_pre_cutoff_purchases=1,
        description="At least one eligible purchase strictly before the cutoff.",
    ),
    data_sufficiency=DataSufficiency(
        min_calibration_samples=MIN_CALIBRATION_SAMPLES,
        min_calibration_class_samples=MIN_CALIBRATION_CLASS_SAMPLES,
        requires_non_constant_scores=True,
        snapshot_count=3,
        snapshot_stride_days=PREDICTION_WINDOW_DAYS,
        single_class_policy=(
            "Raise InsufficientClassDiversityError for a single-class snapshot instead of "
            "reporting fabricated metrics."
        ),
    ),
    event_or_status_interpretation=TARGET_DEFINITION,
    gross_vs_net_convention=TARGET_CAVEAT,
    label_availability_and_censoring=(
        f"Customers without a fully observed {PREDICTION_WINDOW_DAYS}-day prediction "
        "horizon are not labelled."
    ),
    leakage_prevention=(
        "Features use only purchases with invoice_date strictly before the cutoff; the "
        "label window begins after the cutoff."
    ),
    evaluation_requirements=EvaluationRequirements(
        selection_metric_order=("pr_auc", "roc_auc", "f1", "name"),
        calibration_method=CALIBRATION_METHOD,
        default_threshold=DEFAULT_CLASSIFICATION_THRESHOLD,
        threshold_policy=THRESHOLD_POLICY,
        test_scored_once=True,
    ),
    provenance=ProvenanceRef(
        config_version="retail.online_retail_ii@1.0.0",
        source_references=(
            "cbsi.churn.dataset.PREDICTION_WINDOW_DAYS",
            "cbsi.churn.dataset.TARGET_DEFINITION",
            "cbsi.churn.dataset.TARGET_CAVEAT",
            "docs/product/stage_12_data_architecture/industry_configuration_design.md#43",
        ),
    ),
)

RETAIL_BASE_PROFILE: Final[IndustryProfile] = IndustryProfile(
    id="retail.base",
    version="1.0.0",
    extends=None,
    display_name="Retail (reusable base profile)",
    canonical_schema_version=_CANONICAL_SCHEMA_VERSION,
    active_modules=_ACTIVE_MODULES,
    source_adapters=(),
    column_recognition=RETAIL_COLUMN_RECOGNITION,
    required_fields=TRANSACTION_COLUMNS,
    return_rules=RETAIL_RETURN_RULES,
    duplicate_policy=RETAIL_DUPLICATE_POLICY,
    row_disposition=RETAIL_ROW_DISPOSITION,
    feature_engineering=RETAIL_FEATURE_SPEC,
    target_definition=RETAIL_TARGET_DEFINITION,
    clustering=RETAIL_CLUSTERING_SPEC,
    insights=RETAIL_INSIGHT_SPEC,
    kpis=RETAIL_KPI_REF,
)

ONLINE_RETAIL_II_PROFILE: Final[IndustryProfile] = IndustryProfile(
    id="retail.online_retail_ii",
    version="1.0.0",
    extends=RETAIL_BASE_PROFILE.id,
    display_name="Online Retail II (UCI)",
    canonical_schema_version=_CANONICAL_SCHEMA_VERSION,
    active_modules=_ACTIVE_MODULES,
    source_adapters=(RETAIL_SOURCE_ADAPTER,),
    column_recognition=RETAIL_BASE_PROFILE.column_recognition,
    required_fields=TRANSACTION_COLUMNS,
    return_rules=RETAIL_BASE_PROFILE.return_rules,
    duplicate_policy=RETAIL_BASE_PROFILE.duplicate_policy,
    row_disposition=RETAIL_BASE_PROFILE.row_disposition,
    feature_engineering=RETAIL_BASE_PROFILE.feature_engineering,
    target_definition=RETAIL_BASE_PROFILE.target_definition,
    clustering=RETAIL_BASE_PROFILE.clustering,
    insights=RETAIL_BASE_PROFILE.insights,
    kpis=RETAIL_BASE_PROFILE.kpis,
)

DEFAULT_INDUSTRY_PROFILE: Final[IndustryProfile] = ONLINE_RETAIL_II_PROFILE

if ONLINE_RETAIL_II_PROFILE.extends != RETAIL_BASE_PROFILE.id:
    raise RuntimeError("Online Retail II profile must extend the retail base profile")
if RETAIL_TARGET_DEFINITION.prediction_horizon_days != PREDICTION_WINDOW_DAYS:
    raise RuntimeError(
        "Retail target horizon must equal the churn PREDICTION_WINDOW_DAYS constant"
    )
if RETAIL_CLUSTERING_SPEC.candidate_count != _RETAIL_CANDIDATE_COUNT:
    raise RuntimeError("Retail clustering candidate count is internally inconsistent")
