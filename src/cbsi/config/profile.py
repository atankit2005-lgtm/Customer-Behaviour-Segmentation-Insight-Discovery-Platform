"""Typed, immutable ``IndustryProfile`` and its component specifications.

An industry profile is declarative, versioned configuration: identity, source adapters,
column-recognition hints, return and duplicate rules, the row-disposition taxonomy, feature
engineering, the nested ``TargetDefinition``, clustering, insight and KPI references. It is
data, not code, and is validated strictly on construction so a malformed profile fails
loudly instead of silently changing analysis behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from cbsi.config._validation import (
    require_bool,
    require_float,
    require_float_tuple,
    require_int_min,
    require_int_tuple,
    require_optional_text,
    require_positive_int,
    require_text,
    require_text_tuple,
    require_unique,
    require_unit_interval,
)
from cbsi.config.target import TargetDefinition

_DUPLICATE_POLICIES: Final[tuple[str, ...]] = ("collapse_exact", "preserve_all")
_ROW_OUTCOMES: Final[tuple[str, ...]] = ("excluded", "eligible")


@dataclass(frozen=True)
class ColumnRename:
    """A single source-column to canonical-column rename performed at ingestion."""

    source_name: str
    canonical_name: str

    def __post_init__(self) -> None:
        require_text("Column source name", self.source_name)
        require_text("Column canonical name", self.canonical_name)
        if self.source_name == self.canonical_name:
            raise ValueError("Column source and canonical names must differ")


@dataclass(frozen=True)
class SourceAdapterSpec:
    """How one concrete source is read and mapped onto the canonical schema."""

    kind: str
    expected_sheets: tuple[str, ...]
    column_mapping: tuple[ColumnRename, ...]
    description: str

    def __post_init__(self) -> None:
        require_text("Source adapter kind", self.kind)
        if not isinstance(self.expected_sheets, tuple):
            raise ValueError("Expected sheets must be a tuple of strings")
        if not self.expected_sheets:
            raise ValueError("Expected sheets must not be empty")
        for sheet in self.expected_sheets:
            require_text("Expected sheet", sheet)
        require_unique("Expected sheets", self.expected_sheets)
        if not isinstance(self.column_mapping, tuple) or not self.column_mapping:
            raise ValueError("Column mapping must be a non-empty tuple of ColumnRename")
        for rename in self.column_mapping:
            if not isinstance(rename, ColumnRename):
                raise ValueError("Column mapping entries must be ColumnRename values")
        require_unique(
            "Column mapping source names",
            tuple(rename.source_name for rename in self.column_mapping),
        )
        require_unique(
            "Column mapping canonical names",
            tuple(rename.canonical_name for rename in self.column_mapping),
        )
        require_text("Source adapter description", self.description)


@dataclass(frozen=True)
class ColumnRecognitionSpec:
    """Deterministic source-header synonyms and value-shape hints."""

    column_synonyms: tuple[tuple[str, tuple[str, ...]], ...]
    value_shape_hints: tuple[tuple[str, str], ...]
    low_confidence_threshold: float

    def __post_init__(self) -> None:
        if not isinstance(self.column_synonyms, tuple) or not self.column_synonyms:
            raise ValueError("Column synonyms must be a non-empty tuple")
        for field_name, synonyms in self.column_synonyms:
            require_text("Column synonym field", field_name)
            require_text_tuple("Column synonyms", synonyms)
        require_unique(
            "Column synonym fields",
            tuple(field_name for field_name, _ in self.column_synonyms),
        )
        if not isinstance(self.value_shape_hints, tuple) or not self.value_shape_hints:
            raise ValueError("Value-shape hints must be a non-empty tuple")
        for field_name, hint in self.value_shape_hints:
            require_text("Value-shape field", field_name)
            require_text("Value-shape hint", hint)
            if hint not in {"identifier", "text", "numeric", "date"}:
                raise ValueError(
                    "Value-shape hints must be identifier, text, numeric or date"
                )
        hint_fields = tuple(field_name for field_name, _ in self.value_shape_hints)
        require_unique("Value-shape fields", hint_fields)
        if set(hint_fields) != {
            field_name for field_name, _ in self.column_synonyms
        }:
            raise ValueError("Column synonyms and value-shape hints must cover the same fields")
        require_unit_interval(
            "Low-confidence threshold",
            self.low_confidence_threshold,
            include_zero=True,
            include_one=False,
        )


@dataclass(frozen=True)
class ReturnRuleSet:
    """How return, cancellation and refund rows are recognised and stored."""

    cancellation_invoice_prefix: str
    negative_quantity_is_return: bool
    stores_return_magnitude: bool
    description: str

    def __post_init__(self) -> None:
        require_text("Cancellation invoice prefix", self.cancellation_invoice_prefix)
        require_bool("Negative quantity is return", self.negative_quantity_is_return)
        require_bool("Stores return magnitude", self.stores_return_magnitude)
        require_text("Return rule description", self.description)


@dataclass(frozen=True)
class DuplicatePolicy:
    """Explicit, versioned duplicate handling applied before other cleaning."""

    policy: str
    applied_at: str
    version: str
    description: str

    def __post_init__(self) -> None:
        require_text("Duplicate policy", self.policy)
        if self.policy not in _DUPLICATE_POLICIES:
            raise ValueError(
                f"Duplicate policy must be one of {_DUPLICATE_POLICIES}, "
                f"got {self.policy!r}"
            )
        require_text("Duplicate policy stage", self.applied_at)
        require_text("Duplicate policy version", self.version)
        require_text("Duplicate policy description", self.description)


@dataclass(frozen=True)
class RowDispositionBucket:
    """One mutually-exclusive primary row bucket in a profile's taxonomy."""

    name: str
    report_field: str
    outcome: str
    description: str

    def __post_init__(self) -> None:
        require_text("Row disposition bucket name", self.name)
        require_text("Row disposition report field", self.report_field)
        require_text("Row disposition outcome", self.outcome)
        if self.outcome not in _ROW_OUTCOMES:
            raise ValueError(
                f"Row disposition outcome must be one of {_ROW_OUTCOMES}, "
                f"got {self.outcome!r}"
            )
        require_text("Row disposition description", self.description)


@dataclass(frozen=True)
class RowDispositionTaxonomy:
    """A versioned, mutually-exclusive row accounting with explicit precedence."""

    reference: str
    version: str
    buckets: tuple[RowDispositionBucket, ...]
    precedence: tuple[str, ...]
    notes: str

    def __post_init__(self) -> None:
        require_text("Row disposition reference", self.reference)
        require_text("Row disposition version", self.version)
        if not isinstance(self.buckets, tuple) or not self.buckets:
            raise ValueError("Row disposition buckets must be a non-empty tuple")
        for bucket in self.buckets:
            if not isinstance(bucket, RowDispositionBucket):
                raise ValueError(
                    "Row disposition buckets must be RowDispositionBucket values"
                )
        names = tuple(bucket.name for bucket in self.buckets)
        require_unique("Row disposition bucket names", names)
        require_unique(
            "Row disposition report fields",
            tuple(bucket.report_field for bucket in self.buckets),
        )
        if not isinstance(self.precedence, tuple) or not self.precedence:
            raise ValueError("Row disposition precedence must be a non-empty tuple")
        if len(self.precedence) != len(names) or set(self.precedence) != set(names):
            raise ValueError(
                "Row disposition precedence must be a permutation of the bucket names"
            )
        eligible = tuple(
            bucket.name for bucket in self.buckets if bucket.outcome == "eligible"
        )
        if len(eligible) != 1:
            raise ValueError("Exactly one row disposition bucket must be eligible")
        if self.precedence[-1] != eligible[0]:
            raise ValueError(
                "The eligible row disposition bucket must be last in precedence"
            )
        require_text("Row disposition notes", self.notes)


@dataclass(frozen=True)
class FeatureDefinition:
    """A named feature and the exact aggregation that produces it."""

    name: str
    definition: str

    def __post_init__(self) -> None:
        require_text("Feature name", self.name)
        require_text("Feature definition", self.definition)


@dataclass(frozen=True)
class FeatureSpec:
    """Which canonical fields become which features, with their exact conventions."""

    numeric_features: tuple[str, ...]
    derived_features: tuple[str, ...]
    clustering_features: tuple[str, ...]
    lifecycle_stages: tuple[str, ...]
    numeric_definitions: tuple[FeatureDefinition, ...]
    new_customer_max_tenure_days: int
    active_max_recency_days: int
    lapsing_max_recency_days: int
    transform: str
    description: str

    def __post_init__(self) -> None:
        require_text_tuple("Numeric features", self.numeric_features)
        require_text_tuple("Derived features", self.derived_features)
        require_text_tuple("Clustering features", self.clustering_features)
        require_text_tuple("Lifecycle stages", self.lifecycle_stages)
        if not isinstance(self.numeric_definitions, tuple) or not self.numeric_definitions:
            raise ValueError("Numeric feature definitions must be a non-empty tuple")
        for item in self.numeric_definitions:
            if not isinstance(item, FeatureDefinition):
                raise ValueError(
                    "Numeric feature definitions must be FeatureDefinition values"
                )
        if tuple(item.name for item in self.numeric_definitions) != self.numeric_features:
            raise ValueError(
                "Numeric feature definitions must match the numeric feature order exactly"
            )
        require_positive_int(
            "New customer tenure threshold", self.new_customer_max_tenure_days
        )
        require_positive_int("Active recency threshold", self.active_max_recency_days)
        require_positive_int(
            "Lapsing recency threshold", self.lapsing_max_recency_days
        )
        if not (
            self.new_customer_max_tenure_days
            <= self.active_max_recency_days
            < self.lapsing_max_recency_days
        ):
            raise ValueError(
                "Recency thresholds must satisfy new <= active < lapsing"
            )
        require_text("Feature transform", self.transform)
        require_text("Feature description", self.description)


@dataclass(frozen=True)
class SelectionPolicy:
    """Eligibility gates applied when selecting a clustering candidate."""

    min_clusters: int
    max_noise_fraction: float
    min_cluster_fraction: float
    max_cluster_size_ratio: float

    def __post_init__(self) -> None:
        require_int_min("Minimum clusters", self.min_clusters, 2)
        require_unit_interval(
            "Maximum noise fraction",
            self.max_noise_fraction,
            include_zero=False,
            include_one=False,
        )
        require_unit_interval(
            "Minimum cluster fraction",
            self.min_cluster_fraction,
            include_zero=False,
            include_one=True,
        )
        ratio = require_float(
            "Maximum cluster size ratio", self.max_cluster_size_ratio
        )
        if ratio <= 1.0:
            raise ValueError("Maximum cluster size ratio must be greater than 1")


@dataclass(frozen=True)
class StabilityPolicy:
    """Reproducible subsampling configuration for clustering stability."""

    n_repetitions: int
    sample_fraction: float
    random_state: int
    lower_percentile: float
    min_non_noise_customers: int

    def __post_init__(self) -> None:
        require_positive_int("Stability repetitions", self.n_repetitions)
        require_unit_interval(
            "Stability sample fraction",
            self.sample_fraction,
            include_zero=False,
            include_one=False,
        )
        require_int_min("Stability random state", self.random_state, 0)
        percentile = require_float(
            "Stability lower percentile", self.lower_percentile
        )
        if not 0.0 < percentile < 100.0:
            raise ValueError(
                "Stability lower percentile must be strictly between 0 and 100"
            )
        require_int_min(
            "Stability minimum non-noise customers", self.min_non_noise_customers, 2
        )


@dataclass(frozen=True)
class ClusteringSpec:
    """The candidate algorithm/parameter grid and the fixed transform for clustering."""

    models: tuple[str, ...]
    k_values: tuple[int, ...]
    dbscan_eps_values: tuple[float, ...]
    dbscan_min_samples_values: tuple[int, ...]
    kmeans_random_state: int
    kmeans_n_init: int
    selection: SelectionPolicy
    stability: StabilityPolicy
    description: str

    def __post_init__(self) -> None:
        require_text_tuple("Clustering models", self.models)
        require_int_tuple("Clustering k values", self.k_values, 2)
        require_float_tuple(
            "DBSCAN eps values", self.dbscan_eps_values, positive=True
        )
        require_int_tuple(
            "DBSCAN minimum samples", self.dbscan_min_samples_values, 1
        )
        require_int_min("KMeans random state", self.kmeans_random_state, 0)
        require_positive_int("KMeans n_init", self.kmeans_n_init)
        if not isinstance(self.selection, SelectionPolicy):
            raise ValueError("clustering selection must be a SelectionPolicy")
        if not isinstance(self.stability, StabilityPolicy):
            raise ValueError("clustering stability must be a StabilityPolicy")
        require_text("Clustering description", self.description)

    @property
    def candidate_count(self) -> int:
        """Number of candidate configurations implied by the grid and model set."""
        count = 0
        if "kmeans" in self.models:
            count += len(self.k_values)
        if "agglomerative" in self.models:
            count += len(self.k_values)
        if "dbscan" in self.models:
            count += len(self.dbscan_eps_values) * len(
                self.dbscan_min_samples_values
            )
        return count


@dataclass(frozen=True)
class InsightSpec:
    """The profile-owned insight bands, categories, priorities and guard rails."""

    high_index_threshold: float
    low_index_threshold: float
    strategy_categories: tuple[str, ...]
    priorities: tuple[str, ...]
    max_risks: int
    max_opportunities: int
    causality_statement: str

    def __post_init__(self) -> None:
        high = require_float("High index threshold", self.high_index_threshold)
        low = require_float("Low index threshold", self.low_index_threshold)
        if not 0.0 < low < 1.0 < high:
            raise ValueError("Index thresholds must satisfy 0 < low < 1 < high")
        require_text_tuple("Strategy categories", self.strategy_categories)
        require_text_tuple("Priorities", self.priorities)
        require_positive_int("Maximum risks", self.max_risks)
        require_positive_int("Maximum opportunities", self.max_opportunities)
        require_text("Causality statement", self.causality_statement)


@dataclass(frozen=True)
class KpiRegistryRef:
    """A reference to the central KPI registry by name and version, never a copy."""

    registry: str
    version: str

    def __post_init__(self) -> None:
        require_text("KPI registry", self.registry)
        require_text("KPI registry version", self.version)


@dataclass(frozen=True)
class IndustryProfile:
    """A declarative, versioned industry configuration."""

    id: str
    version: str
    extends: str | None
    display_name: str
    canonical_schema_version: str
    active_modules: tuple[str, ...]
    source_adapters: tuple[SourceAdapterSpec, ...]
    column_recognition: ColumnRecognitionSpec
    required_fields: tuple[str, ...]
    return_rules: ReturnRuleSet
    duplicate_policy: DuplicatePolicy
    row_disposition: RowDispositionTaxonomy
    feature_engineering: FeatureSpec
    target_definition: TargetDefinition
    clustering: ClusteringSpec
    insights: InsightSpec
    kpis: KpiRegistryRef

    def __post_init__(self) -> None:
        require_text("Profile id", self.id)
        require_text("Profile version", self.version)
        require_optional_text("Profile base id", self.extends)
        if self.extends is not None and self.extends == self.id:
            raise ValueError("Profile base id must differ from the profile id")
        require_text("Profile display name", self.display_name)
        require_text("Canonical schema version", self.canonical_schema_version)
        require_text_tuple("Active modules", self.active_modules)
        if not isinstance(self.source_adapters, tuple):
            raise ValueError("source_adapters must be a tuple of SourceAdapterSpec")
        for adapter in self.source_adapters:
            if not isinstance(adapter, SourceAdapterSpec):
                raise ValueError(
                    "source_adapters must contain SourceAdapterSpec values"
                )
        if not isinstance(self.column_recognition, ColumnRecognitionSpec):
            raise ValueError("column_recognition must be a ColumnRecognitionSpec")
        require_text_tuple("Required fields", self.required_fields)
        for name, value, expected in (
            ("return_rules", self.return_rules, ReturnRuleSet),
            ("duplicate_policy", self.duplicate_policy, DuplicatePolicy),
            ("row_disposition", self.row_disposition, RowDispositionTaxonomy),
            ("feature_engineering", self.feature_engineering, FeatureSpec),
            ("target_definition", self.target_definition, TargetDefinition),
            ("clustering", self.clustering, ClusteringSpec),
            ("insights", self.insights, InsightSpec),
            ("kpis", self.kpis, KpiRegistryRef),
        ):
            if not isinstance(value, expected):
                raise ValueError(f"{name} must be a {expected.__name__}")
