from __future__ import annotations

import pytest

from cbsi.profiling import (
    KPI_COMPUTED,
    KPI_FUTURE,
    KPI_REGISTRY,
    kpi_definition,
    kpi_display_name,
    kpi_frame,
    kpi_status_label,
)
from cbsi.profiling.insights import _OBJECTIVE_KPIS
from cbsi.profiling.kpis import KPI_METRIC_TYPES, KPI_STATUSES

COMPUTED_KEYS = {
    "customer_count",
    "customer_share",
    "frequency",
    "monetary",
    "avg_order_value",
    "recency_days",
    "active_days",
    "unique_products",
    "avg_items_per_invoice",
    "return_rate",
    "tenure_days",
    "historical_inactivity_prevalence",
    "above_threshold_share",
}
FUTURE_KEYS = {
    "repeat_purchase_rate",
    "campaign_response_rate",
    "retention_rate_after_intervention",
    "incremental_revenue",
}
KPI_FRAME_COLUMNS = [
    "key",
    "display_name",
    "formula",
    "numerator",
    "denominator",
    "window",
    "unit",
    "status",
    "limitations",
]


def test_registry_keys_are_unique_and_match_their_definitions() -> None:
    assert len(KPI_REGISTRY) == len(set(KPI_REGISTRY))
    assert all(key == definition.key for key, definition in KPI_REGISTRY.items())


def test_every_definition_has_complete_measurement_metadata() -> None:
    for definition in KPI_REGISTRY.values():
        for value in (
            definition.key,
            definition.display_name,
            definition.formula,
            definition.numerator,
            definition.denominator,
            definition.window,
            definition.unit,
            definition.limitations,
        ):
            assert isinstance(value, str) and value.strip()
        assert definition.status in KPI_STATUSES
        assert definition.metric_type in KPI_METRIC_TYPES
        assert definition.is_computed is (definition.status == KPI_COMPUTED)
        assert definition.status_label == (
            "computed from workbook" if definition.is_computed else "future measurement"
        )


def test_computed_and_future_measurements_are_separated() -> None:
    computed = {key for key, value in KPI_REGISTRY.items() if value.is_computed}
    future = {key for key, value in KPI_REGISTRY.items() if not value.is_computed}

    assert computed == COMPUTED_KEYS
    assert future == FUTURE_KEYS
    assert computed.isdisjoint(future)
    assert all(
        KPI_REGISTRY[key].metric_type == "descriptive" for key in COMPUTED_KEYS
    )
    assert all(KPI_REGISTRY[key].metric_type == "future" for key in FUTURE_KEYS)


def test_future_measurements_are_never_presented_as_computed() -> None:
    for key in FUTURE_KEYS:
        definition = kpi_definition(key)
        assert definition.status == KPI_FUTURE
        assert definition.status_label == "future measurement"
        assert "not computed" in definition.limitations.lower()


def test_registry_marks_gross_value_and_historical_inactivity_limits() -> None:
    monetary = KPI_REGISTRY["monetary"].limitations.lower()
    inactivity = KPI_REGISTRY["historical_inactivity_prevalence"].limitations.lower()

    assert "gross revenue proxy" in monetary
    assert "not profit" in monetary
    assert "lifetime value" in monetary
    assert "not a calibrated future churn probability" in inactivity


def test_full_history_cutoff_metadata_covers_purchases_and_usable_returns() -> None:
    for key in ("recency_days", "tenure_days"):
        definition = kpi_definition(key)
        window = definition.window.lower()
        assert "full-history snapshot" in window
        assert "exclusive cutoff" in window
        assert "latest eligible purchase" in window
        assert "usable return" in window
        assert "eligible purchase date" in definition.numerator.lower()


def test_recency_limitation_explains_later_usable_return_cutoff() -> None:
    limitations = KPI_REGISTRY["recency_days"].limitations.lower()

    assert "usable return" in limitations
    assert "moves the cutoff" in limitations


def test_registry_does_not_invent_outcome_or_campaign_metrics() -> None:
    expected_absent = {
        "customer_lifetime_value",
        "clv",
        "gross_profit",
        "margin",
        "uplift",
        "campaign_conversion_rate",
    }
    assert expected_absent.isdisjoint(KPI_REGISTRY)


def test_every_recommended_objective_kpi_is_registered() -> None:
    recommended = {key for keys in _OBJECTIVE_KPIS.values() for key in keys}

    assert recommended <= set(KPI_REGISTRY)
    assert "repeat_purchase_rate" in recommended
    assert KPI_REGISTRY["repeat_purchase_rate"].status == KPI_FUTURE


def test_kpi_frame_exposes_formula_status_and_limitations() -> None:
    frame = kpi_frame(("monetary", "campaign_response_rate", "monetary"))

    assert frame.columns.tolist() == KPI_FRAME_COLUMNS
    assert frame["key"].tolist() == ["monetary", "campaign_response_rate"]
    assert frame["status"].tolist() == ["computed from workbook", "future measurement"]
    assert frame["formula"].str.strip().ne("").all()
    assert frame["limitations"].str.strip().ne("").all()


def test_kpi_frame_without_keys_returns_registry_order() -> None:
    frame = kpi_frame()

    assert frame["key"].tolist() == list(KPI_REGISTRY)


def test_unknown_kpi_key_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown KPI key"):
        kpi_definition("not_a_kpi")
    with pytest.raises(ValueError, match="Unknown KPI key"):
        kpi_display_name("not_a_kpi")
    with pytest.raises(ValueError, match="Unknown KPI key"):
        kpi_status_label("not_a_kpi")
