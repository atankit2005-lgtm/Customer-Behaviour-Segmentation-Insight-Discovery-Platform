"""Typed, versioned ``TargetDefinition`` contract.

A target definition states, per industry profile, what "churn" means: the label values,
the eligible population, the observation cutoff and window, the prediction horizon, the
history and data sufficiency required to score a customer, the event/status interpretation,
the gross-versus-net convention, censoring, leakage prevention, the evaluation discipline,
and its own version and provenance. The shared engine does not impose a single churn
definition; each profile supplies one.
"""

from __future__ import annotations

from dataclasses import dataclass

from cbsi.config._validation import (
    require_bool,
    require_int_min,
    require_positive_int,
    require_text,
    require_text_tuple,
    require_threshold,
)


@dataclass(frozen=True)
class LabelSpec:
    """The positive and negative label values and their precise meanings."""

    positive_label: str
    positive_meaning: str
    negative_label: str
    negative_meaning: str

    def __post_init__(self) -> None:
        require_text("Positive label", self.positive_label)
        require_text("Positive label meaning", self.positive_meaning)
        require_text("Negative label", self.negative_label)
        require_text("Negative label meaning", self.negative_meaning)
        if self.positive_label == self.negative_label:
            raise ValueError("Positive and negative labels must differ")


@dataclass(frozen=True)
class CutoffRule:
    """How the observation cutoff is derived; the cutoff is exclusive by contract."""

    exclusive: bool
    derivation: str

    def __post_init__(self) -> None:
        require_bool("Observation cutoff exclusivity", self.exclusive)
        if not self.exclusive:
            raise ValueError(
                "The observation cutoff is exclusive by contract; history never includes "
                "rows at or after the cutoff"
            )
        require_text("Observation cutoff derivation", self.derivation)


@dataclass(frozen=True)
class HistoryRequirement:
    """Minimum pre-cutoff history a customer needs before being scored."""

    minimum_pre_cutoff_purchases: int
    description: str

    def __post_init__(self) -> None:
        require_int_min(
            "Required pre-cutoff purchases", self.minimum_pre_cutoff_purchases, 0
        )
        require_text("Required history description", self.description)


@dataclass(frozen=True)
class DataSufficiency:
    """Minimum sample and snapshot conditions needed for a usable evaluation."""

    min_calibration_samples: int
    min_calibration_class_samples: int
    requires_non_constant_scores: bool
    snapshot_count: int
    snapshot_stride_days: int
    single_class_policy: str

    def __post_init__(self) -> None:
        require_positive_int("Minimum calibration samples", self.min_calibration_samples)
        require_positive_int(
            "Minimum per-class calibration samples", self.min_calibration_class_samples
        )
        if self.min_calibration_class_samples > self.min_calibration_samples:
            raise ValueError(
                "Minimum per-class calibration samples cannot exceed the total minimum"
            )
        require_bool(
            "Non-constant score requirement", self.requires_non_constant_scores
        )
        require_positive_int("Snapshot count", self.snapshot_count)
        require_positive_int("Snapshot stride days", self.snapshot_stride_days)
        require_text("Single-class policy", self.single_class_policy)


@dataclass(frozen=True)
class EvaluationRequirements:
    """The metric set, calibration method and split discipline an analysis must follow."""

    selection_metric_order: tuple[str, ...]
    calibration_method: str
    default_threshold: float
    threshold_policy: str
    test_scored_once: bool

    def __post_init__(self) -> None:
        require_text_tuple("Selection metric order", self.selection_metric_order)
        require_text("Calibration method", self.calibration_method)
        require_threshold("Default threshold", self.default_threshold)
        require_text("Threshold policy", self.threshold_policy)
        require_bool("Test-scored-once flag", self.test_scored_once)


@dataclass(frozen=True)
class ProvenanceRef:
    """Where a target definition came from, recorded alongside the analysis run."""

    config_version: str
    source_references: tuple[str, ...]

    def __post_init__(self) -> None:
        require_text("Provenance config version", self.config_version)
        require_text_tuple("Provenance source references", self.source_references)


@dataclass(frozen=True)
class TargetDefinition:
    """The 16-field, versioned contract for one industry's churn target."""

    definition_version: str
    target_kind: str
    business_meaning: str
    labels: LabelSpec
    eligible_population: str
    observation_cutoff_rule: CutoffRule
    observation_window: str
    prediction_horizon_days: int
    required_history: HistoryRequirement
    data_sufficiency: DataSufficiency
    event_or_status_interpretation: str
    gross_vs_net_convention: str
    label_availability_and_censoring: str
    leakage_prevention: str
    evaluation_requirements: EvaluationRequirements
    provenance: ProvenanceRef

    def __post_init__(self) -> None:
        require_text("Target definition version", self.definition_version)
        require_text("Target kind", self.target_kind)
        require_text("Business meaning", self.business_meaning)
        if not isinstance(self.labels, LabelSpec):
            raise ValueError("labels must be a LabelSpec")
        require_text("Eligible population", self.eligible_population)
        if not isinstance(self.observation_cutoff_rule, CutoffRule):
            raise ValueError("observation_cutoff_rule must be a CutoffRule")
        require_text("Observation window", self.observation_window)
        require_positive_int("Prediction horizon days", self.prediction_horizon_days)
        if not isinstance(self.required_history, HistoryRequirement):
            raise ValueError("required_history must be a HistoryRequirement")
        if not isinstance(self.data_sufficiency, DataSufficiency):
            raise ValueError("data_sufficiency must be a DataSufficiency")
        require_text(
            "Event or status interpretation", self.event_or_status_interpretation
        )
        require_text("Gross versus net convention", self.gross_vs_net_convention)
        require_text(
            "Label availability and censoring", self.label_availability_and_censoring
        )
        require_text("Leakage prevention", self.leakage_prevention)
        if not isinstance(self.evaluation_requirements, EvaluationRequirements):
            raise ValueError(
                "evaluation_requirements must be an EvaluationRequirements"
            )
        if not isinstance(self.provenance, ProvenanceRef):
            raise ValueError("provenance must be a ProvenanceRef")
