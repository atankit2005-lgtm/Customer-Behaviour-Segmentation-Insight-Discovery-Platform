"""E-commerce industry profiles.

``ECOMMERCE_BASE_PROFILE`` is a reusable base with no concrete source adapter.
``GENERIC_ECOMMERCE_PROFILE`` extends it with a CSV/Excel adapter that accepts any
workbook whose columns can be mapped to the canonical transaction schema.

Design decisions documented here so they are not silently inherited:

Prediction horizon — 90 days (same as retail).
  Rationale: the engine requires three non-overlapping snapshot windows.  A 90-day
  horizon keeps all three windows non-degenerate on datasets spanning at least one year
  and matches the retail baseline, making cross-profile comparisons meaningful.  60 days
  would also be structurally valid but there is no domain evidence in this codebase to
  prefer it; diverging without evidence would make comparisons misleading.

Duplicate policy — ``preserve_all``.
  Generic e-commerce exports (CSV, API dumps, multi-channel feeds) routinely contain
  legitimate rows that are identical on all eight canonical fields: the same customer
  bought the same product at the same price in the same quantity at the same second via
  two different channels or fulfilment events.  ``collapse_exact`` would silently discard
  real revenue.  ``preserve_all`` is the safe default; callers that know their source
  deduplicates upstream may override it.

Return rules — reuse ``RETAIL_RETURN_RULES``.
  The ``C``-prefix cancellation convention and negative-quantity semantics are the same
  canonical commerce pattern used by the existing engine.  No change is needed.

Row disposition — reuse ``RETAIL_ROW_DISPOSITION``.
  The seven-bucket taxonomy is the canonical commerce taxonomy enforced by
  ``_validate_report_taxonomy`` in ``preprocessing.transactions``.  E-commerce uses the
  same buckets in the same order.

Feature engineering, clustering, insights, KPIs — reuse retail specs.
  The nine RFM numeric features, lifecycle thresholds, clustering grid, insight
  thresholds, strategy categories and KPI registry are identical for e-commerce.
  Stages 13.2–13.5 are deferred to the subscription module.

Column recognition — e-commerce synonym set.
  Adds common e-commerce header variants (``order_id``, ``product_id``, ``price``,
  ``user_id``, ``region``) while keeping the retail synonyms as a superset.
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
from cbsi.config.profile import (
    ColumnRecognitionSpec,
    DuplicatePolicy,
    IndustryProfile,
)
from cbsi.config.retail import (
    RETAIL_BASE_PROFILE,
    RETAIL_CLUSTERING_SPEC,
    RETAIL_FEATURE_SPEC,
    RETAIL_INSIGHT_SPEC,
    RETAIL_KPI_REF,
    RETAIL_RETURN_RULES,
    RETAIL_ROW_DISPOSITION,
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
from cbsi.data.schema import TRANSACTION_COLUMNS

_CANONICAL_SCHEMA_VERSION: Final[str] = "cbsi-canonical/1.0.0"
_ACTIVE_MODULES: Final[tuple[str, ...]] = ("commerce",)

# ---------------------------------------------------------------------------
# Duplicate policy — preserve_all (see module docstring for rationale)
# ---------------------------------------------------------------------------

ECOMMERCE_DUPLICATE_POLICY: Final[DuplicatePolicy] = DuplicatePolicy(
    policy="preserve_all",
    applied_at="preprocessing.split_transactions (no deduplication applied)",
    version="1.0.0",
    description=(
        "Exact duplicate source rows are preserved as separate observations.  Generic "
        "e-commerce exports may contain legitimate identical rows from different channels "
        "or fulfilment events; collapsing them would silently discard real revenue."
    ),
)

# ---------------------------------------------------------------------------
# Column recognition — e-commerce synonym set
# ---------------------------------------------------------------------------

ECOMMERCE_COLUMN_RECOGNITION: Final[ColumnRecognitionSpec] = ColumnRecognitionSpec(
    column_synonyms=(
        (
            "invoice_no",
            (
                "invoice_no",
                "invoice",
                "invoiceno",
                "invoiceid",
                "transactionid",
                "orderid",
                "order_id",
                "order_number",
                "sale_id",
            ),
        ),
        (
            "stock_code",
            (
                "stock_code",
                "stockcode",
                "productcode",
                "sku",
                "itemcode",
                "product_id",
                "item_id",
                "variant_id",
            ),
        ),
        (
            "description",
            (
                "description",
                "productdescription",
                "itemdescription",
                "product_name",
                "item_name",
                "title",
            ),
        ),
        ("quantity", ("quantity", "qty", "units", "item_quantity", "line_qty")),
        (
            "invoice_date",
            (
                "invoice_date",
                "invoicedate",
                "date",
                "orderdate",
                "purchasedate",
                "transactiondate",
                "order_date",
                "created_at",
                "event_time",
            ),
        ),
        (
            "unit_price",
            (
                "unit_price",
                "price",
                "unitprice",
                "unitcost",
                "priceperunit",
                "sale_price",
                "item_price",
            ),
        ),
        (
            "customer_id",
            (
                "customer_id",
                "customerid",
                "custid",
                "clientid",
                "customeridentifier",
                "user_id",
                "userid",
                "buyer_id",
                "shopper_id",
            ),
        ),
        (
            "country",
            (
                "country",
                "countryname",
                "nation",
                "region",
                "market",
                "ship_country",
                "billing_country",
            ),
        ),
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

# ---------------------------------------------------------------------------
# Target definition — 90-day inactivity (see module docstring for rationale)
# ---------------------------------------------------------------------------

ECOMMERCE_TARGET_DEFINITION: Final[TargetDefinition] = TargetDefinition(
    definition_version="1.0.0",
    target_kind="inactivity",
    business_meaning=(
        f"Churn means no eligible purchase during the {PREDICTION_WINDOW_DAYS}-day "
        "prediction window that follows the observation cutoff.  The 90-day horizon "
        "matches the retail baseline so that cross-profile comparisons are meaningful; "
        "see ecommerce.py module docstring for the full rationale."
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
        "Activity-derived: all eligible purchases strictly before the cutoff, with no "
        "fixed history length."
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
            "Raise InsufficientClassDiversityError for a single-class snapshot instead "
            "of reporting fabricated metrics."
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
        config_version="ecommerce.base@1.0.0",
        source_references=(
            "cbsi.churn.dataset.PREDICTION_WINDOW_DAYS",
            "cbsi.churn.dataset.TARGET_DEFINITION",
            "cbsi.churn.dataset.TARGET_CAVEAT",
            "src/cbsi/config/ecommerce.py (module docstring)",
        ),
    ),
)

# ---------------------------------------------------------------------------
# Base profile (no source adapter — same pattern as RETAIL_BASE_PROFILE)
# ---------------------------------------------------------------------------
# SourceAdapterSpec requires a non-empty column_mapping, which means hard-coding
# source column names.  Generic e-commerce files have no canonical header names, so
# the import UI's explicit mapping step is the correct path.  No adapter is defined.

ECOMMERCE_BASE_PROFILE: Final[IndustryProfile] = IndustryProfile(
    id="ecommerce.base",
    version="1.0.0",
    extends=None,
    display_name="E-commerce (reusable base profile)",
    canonical_schema_version=_CANONICAL_SCHEMA_VERSION,
    active_modules=_ACTIVE_MODULES,
    source_adapters=(),
    column_recognition=ECOMMERCE_COLUMN_RECOGNITION,
    required_fields=TRANSACTION_COLUMNS,
    return_rules=RETAIL_RETURN_RULES,
    duplicate_policy=ECOMMERCE_DUPLICATE_POLICY,
    row_disposition=RETAIL_ROW_DISPOSITION,
    feature_engineering=RETAIL_FEATURE_SPEC,
    target_definition=ECOMMERCE_TARGET_DEFINITION,
    clustering=RETAIL_CLUSTERING_SPEC,
    insights=RETAIL_INSIGHT_SPEC,
    kpis=RETAIL_KPI_REF,
)

# ---------------------------------------------------------------------------
# Generic e-commerce profile (extends base, still no concrete adapter)
# ---------------------------------------------------------------------------
# A concrete source adapter requires a non-empty column_mapping, which means
# hard-coding source column names.  Generic e-commerce files have no canonical
# header names, so the import UI's explicit mapping step is the correct path.
# The profile therefore carries no adapter; the import UI handles mapping.

GENERIC_ECOMMERCE_PROFILE: Final[IndustryProfile] = IndustryProfile(
    id="ecommerce.generic",
    version="1.0.0",
    extends=ECOMMERCE_BASE_PROFILE.id,
    display_name="E-commerce (generic)",
    canonical_schema_version=_CANONICAL_SCHEMA_VERSION,
    active_modules=_ACTIVE_MODULES,
    source_adapters=(),
    column_recognition=ECOMMERCE_BASE_PROFILE.column_recognition,
    required_fields=TRANSACTION_COLUMNS,
    return_rules=ECOMMERCE_BASE_PROFILE.return_rules,
    duplicate_policy=ECOMMERCE_BASE_PROFILE.duplicate_policy,
    row_disposition=ECOMMERCE_BASE_PROFILE.row_disposition,
    feature_engineering=ECOMMERCE_BASE_PROFILE.feature_engineering,
    target_definition=ECOMMERCE_BASE_PROFILE.target_definition,
    clustering=ECOMMERCE_BASE_PROFILE.clustering,
    insights=ECOMMERCE_BASE_PROFILE.insights,
    kpis=ECOMMERCE_BASE_PROFILE.kpis,
)

# ---------------------------------------------------------------------------
# Module-level integrity assertions
# ---------------------------------------------------------------------------

if GENERIC_ECOMMERCE_PROFILE.extends != ECOMMERCE_BASE_PROFILE.id:
    raise RuntimeError(
        "Generic e-commerce profile must extend the e-commerce base profile"
    )
if ECOMMERCE_TARGET_DEFINITION.prediction_horizon_days != PREDICTION_WINDOW_DAYS:
    raise RuntimeError(
        "E-commerce target horizon must equal the churn PREDICTION_WINDOW_DAYS constant"
    )
if ECOMMERCE_BASE_PROFILE.id == RETAIL_BASE_PROFILE.id:
    raise RuntimeError(
        "E-commerce base profile id must differ from the retail base profile id"
    )
