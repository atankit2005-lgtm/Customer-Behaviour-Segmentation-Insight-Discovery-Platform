"""Stage 13.1 — focused tests for the e-commerce industry profiles.

Covers:
- Profile identity, lineage and immutability
- Explicit design decisions (duplicate policy, return rules, row disposition,
  feature spec, clustering, insights, KPIs, target horizon)
- Column recognition synonym coverage
- Differences from retail profiles (duplicate policy, column synonyms, id)
- Import UI selector registration
- Module-level integrity assertions (via import)
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from cbsi.churn.dataset import PREDICTION_WINDOW_DAYS
from cbsi.config import (
    ECOMMERCE_BASE_PROFILE,
    ECOMMERCE_COLUMN_RECOGNITION,
    ECOMMERCE_DUPLICATE_POLICY,
    ECOMMERCE_TARGET_DEFINITION,
    GENERIC_ECOMMERCE_PROFILE,
    ONLINE_RETAIL_II_PROFILE,
    RETAIL_BASE_PROFILE,
    RETAIL_CLUSTERING_SPEC,
    RETAIL_FEATURE_SPEC,
    RETAIL_INSIGHT_SPEC,
    RETAIL_KPI_REF,
    RETAIL_RETURN_RULES,
    RETAIL_ROW_DISPOSITION,
)
from cbsi.data.schema import TRANSACTION_COLUMNS

# ---------------------------------------------------------------------------
# Identity and lineage
# ---------------------------------------------------------------------------


def test_ecommerce_base_profile_identity() -> None:
    assert ECOMMERCE_BASE_PROFILE.id == "ecommerce.base"
    assert ECOMMERCE_BASE_PROFILE.version == "1.0.0"
    assert ECOMMERCE_BASE_PROFILE.extends is None
    assert ECOMMERCE_BASE_PROFILE.canonical_schema_version == "cbsi-canonical/1.0.0"
    assert ECOMMERCE_BASE_PROFILE.active_modules == ("commerce",)
    assert ECOMMERCE_BASE_PROFILE.required_fields == TRANSACTION_COLUMNS


def test_generic_ecommerce_profile_identity() -> None:
    assert GENERIC_ECOMMERCE_PROFILE.id == "ecommerce.generic"
    assert GENERIC_ECOMMERCE_PROFILE.version == "1.0.0"
    assert GENERIC_ECOMMERCE_PROFILE.extends == ECOMMERCE_BASE_PROFILE.id
    assert GENERIC_ECOMMERCE_PROFILE.display_name == "E-commerce (generic)"


def test_ecommerce_base_has_no_source_adapter() -> None:
    assert ECOMMERCE_BASE_PROFILE.source_adapters == ()


def test_generic_ecommerce_has_no_source_adapter() -> None:
    # Generic e-commerce has no hard-coded column mapping; the import UI handles it.
    assert GENERIC_ECOMMERCE_PROFILE.source_adapters == ()


def test_ecommerce_ids_differ_from_retail_ids() -> None:
    assert ECOMMERCE_BASE_PROFILE.id != RETAIL_BASE_PROFILE.id
    assert GENERIC_ECOMMERCE_PROFILE.id != ONLINE_RETAIL_II_PROFILE.id
    assert GENERIC_ECOMMERCE_PROFILE.id != RETAIL_BASE_PROFILE.id


# ---------------------------------------------------------------------------
# Explicit design decisions
# ---------------------------------------------------------------------------


def test_ecommerce_duplicate_policy_is_preserve_all() -> None:
    """preserve_all is the explicit e-commerce choice; see ecommerce.py docstring."""
    assert ECOMMERCE_DUPLICATE_POLICY.policy == "preserve_all"
    assert ECOMMERCE_BASE_PROFILE.duplicate_policy is ECOMMERCE_DUPLICATE_POLICY
    assert GENERIC_ECOMMERCE_PROFILE.duplicate_policy is ECOMMERCE_DUPLICATE_POLICY


def test_ecommerce_duplicate_policy_differs_from_retail() -> None:
    from cbsi.config import RETAIL_DUPLICATE_POLICY

    assert ECOMMERCE_DUPLICATE_POLICY.policy != RETAIL_DUPLICATE_POLICY.policy
    assert RETAIL_DUPLICATE_POLICY.policy == "collapse_exact"


def test_ecommerce_return_rules_reuse_retail() -> None:
    """Return rules are reused unchanged; see ecommerce.py docstring."""
    assert ECOMMERCE_BASE_PROFILE.return_rules is RETAIL_RETURN_RULES
    assert GENERIC_ECOMMERCE_PROFILE.return_rules is RETAIL_RETURN_RULES


def test_ecommerce_row_disposition_reuses_retail() -> None:
    """Row disposition taxonomy is reused unchanged; see ecommerce.py docstring."""
    assert ECOMMERCE_BASE_PROFILE.row_disposition is RETAIL_ROW_DISPOSITION
    assert GENERIC_ECOMMERCE_PROFILE.row_disposition is RETAIL_ROW_DISPOSITION


def test_ecommerce_feature_spec_reuses_retail() -> None:
    assert ECOMMERCE_BASE_PROFILE.feature_engineering is RETAIL_FEATURE_SPEC
    assert GENERIC_ECOMMERCE_PROFILE.feature_engineering is RETAIL_FEATURE_SPEC


def test_ecommerce_clustering_spec_reuses_retail() -> None:
    assert ECOMMERCE_BASE_PROFILE.clustering is RETAIL_CLUSTERING_SPEC
    assert GENERIC_ECOMMERCE_PROFILE.clustering is RETAIL_CLUSTERING_SPEC


def test_ecommerce_insight_spec_reuses_retail() -> None:
    assert ECOMMERCE_BASE_PROFILE.insights is RETAIL_INSIGHT_SPEC
    assert GENERIC_ECOMMERCE_PROFILE.insights is RETAIL_INSIGHT_SPEC


def test_ecommerce_kpi_ref_reuses_retail() -> None:
    assert ECOMMERCE_BASE_PROFILE.kpis is RETAIL_KPI_REF
    assert GENERIC_ECOMMERCE_PROFILE.kpis is RETAIL_KPI_REF


# ---------------------------------------------------------------------------
# Target definition
# ---------------------------------------------------------------------------


def test_ecommerce_target_horizon_is_90_days() -> None:
    """90-day horizon matches retail; see ecommerce.py docstring for rationale."""
    assert ECOMMERCE_TARGET_DEFINITION.prediction_horizon_days == PREDICTION_WINDOW_DAYS == 90


def test_ecommerce_target_kind_and_labels() -> None:
    assert ECOMMERCE_TARGET_DEFINITION.target_kind == "inactivity"
    assert ECOMMERCE_TARGET_DEFINITION.labels.positive_label == "churned"
    assert ECOMMERCE_TARGET_DEFINITION.labels.negative_label == "active"
    assert ECOMMERCE_TARGET_DEFINITION.observation_cutoff_rule.exclusive is True


def test_ecommerce_target_provenance_references_module() -> None:
    assert ECOMMERCE_TARGET_DEFINITION.provenance.config_version == "ecommerce.base@1.0.0"
    assert any(
        "ecommerce.py" in ref
        for ref in ECOMMERCE_TARGET_DEFINITION.provenance.source_references
    )


def test_ecommerce_target_differs_from_retail_target() -> None:
    from cbsi.config import RETAIL_TARGET_DEFINITION

    # Same horizon but different provenance and business_meaning text
    assert ECOMMERCE_TARGET_DEFINITION is not RETAIL_TARGET_DEFINITION
    assert (
        ECOMMERCE_TARGET_DEFINITION.provenance.config_version
        != RETAIL_TARGET_DEFINITION.provenance.config_version
    )


def test_ecommerce_base_and_generic_share_target() -> None:
    assert ECOMMERCE_BASE_PROFILE.target_definition is ECOMMERCE_TARGET_DEFINITION
    assert GENERIC_ECOMMERCE_PROFILE.target_definition is ECOMMERCE_TARGET_DEFINITION


# ---------------------------------------------------------------------------
# Column recognition
# ---------------------------------------------------------------------------


def test_ecommerce_column_recognition_covers_all_canonical_fields() -> None:
    synonym_fields = tuple(field for field, _ in ECOMMERCE_COLUMN_RECOGNITION.column_synonyms)
    hint_fields = tuple(field for field, _ in ECOMMERCE_COLUMN_RECOGNITION.value_shape_hints)
    assert synonym_fields == TRANSACTION_COLUMNS
    assert hint_fields == TRANSACTION_COLUMNS


def test_ecommerce_column_recognition_includes_ecommerce_synonyms() -> None:
    synonyms_by_field = dict(ECOMMERCE_COLUMN_RECOGNITION.column_synonyms)
    assert "order_id" in synonyms_by_field["invoice_no"]
    assert "product_id" in synonyms_by_field["stock_code"]
    assert "user_id" in synonyms_by_field["customer_id"]
    assert "region" in synonyms_by_field["country"]
    assert "created_at" in synonyms_by_field["invoice_date"]


def test_ecommerce_column_recognition_differs_from_retail() -> None:
    from cbsi.config import RETAIL_COLUMN_RECOGNITION

    assert ECOMMERCE_COLUMN_RECOGNITION is not RETAIL_COLUMN_RECOGNITION
    # E-commerce has more synonyms for at least one field
    ecom_synonyms = dict(ECOMMERCE_COLUMN_RECOGNITION.column_synonyms)
    retail_synonyms = dict(RETAIL_COLUMN_RECOGNITION.column_synonyms)
    assert len(ecom_synonyms["invoice_no"]) > len(retail_synonyms["invoice_no"])


def test_ecommerce_low_confidence_threshold_matches_retail() -> None:
    assert ECOMMERCE_COLUMN_RECOGNITION.low_confidence_threshold == 0.60


# ---------------------------------------------------------------------------
# Generic profile reuses base specs by identity
# ---------------------------------------------------------------------------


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


def test_generic_ecommerce_reuses_base_specs_by_identity() -> None:
    for field in _SPEC_FIELDS:
        assert getattr(GENERIC_ECOMMERCE_PROFILE, field) is getattr(
            ECOMMERCE_BASE_PROFILE, field
        ), f"Field {field!r} is not shared by identity"


# ---------------------------------------------------------------------------
# Immutability
# ---------------------------------------------------------------------------


def test_ecommerce_profiles_are_immutable() -> None:
    with pytest.raises(FrozenInstanceError):
        ECOMMERCE_BASE_PROFILE.id = "changed"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        GENERIC_ECOMMERCE_PROFILE.version = "2.0.0"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        ECOMMERCE_TARGET_DEFINITION.prediction_horizon_days = 60  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        ECOMMERCE_DUPLICATE_POLICY.policy = "collapse_exact"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Import UI selector registration
# ---------------------------------------------------------------------------


def test_generic_ecommerce_profile_in_import_ui_selector() -> None:
    from cbsi.app.views.import_data import _AVAILABLE_PROFILES

    ids = [p.id for p in _AVAILABLE_PROFILES]
    assert GENERIC_ECOMMERCE_PROFILE.id in ids


def test_online_retail_ii_still_first_in_import_ui_selector() -> None:
    """Retail default must remain the first (default) option in the selector."""
    from cbsi.app.views.import_data import _AVAILABLE_PROFILES

    assert _AVAILABLE_PROFILES[0] is ONLINE_RETAIL_II_PROFILE


def test_retail_base_still_in_import_ui_selector() -> None:
    from cbsi.app.views.import_data import _AVAILABLE_PROFILES

    ids = [p.id for p in _AVAILABLE_PROFILES]
    assert RETAIL_BASE_PROFILE.id in ids


# ---------------------------------------------------------------------------
# DEFAULT_INDUSTRY_PROFILE is unchanged
# ---------------------------------------------------------------------------


def test_default_industry_profile_is_still_online_retail_ii() -> None:
    from cbsi.config import DEFAULT_INDUSTRY_PROFILE

    assert DEFAULT_INDUSTRY_PROFILE is ONLINE_RETAIL_II_PROFILE


# ---------------------------------------------------------------------------
# Profile validation rejects bad construction
# ---------------------------------------------------------------------------


def test_ecommerce_profile_rejects_self_extension() -> None:
    with pytest.raises(ValueError, match="must differ"):
        replace(ECOMMERCE_BASE_PROFILE, extends=ECOMMERCE_BASE_PROFILE.id)


def test_ecommerce_profile_rejects_empty_id() -> None:
    with pytest.raises(ValueError, match="Profile id"):
        replace(ECOMMERCE_BASE_PROFILE, id="")


def test_ecommerce_duplicate_policy_version_is_set() -> None:
    assert ECOMMERCE_DUPLICATE_POLICY.version == "1.0.0"
