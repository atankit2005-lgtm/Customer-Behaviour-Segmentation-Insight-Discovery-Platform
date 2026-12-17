from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from cbsi.app import state, theme
from cbsi.app.pipeline import AnalysisBundle
from cbsi.app.views import churn as churn_view
from cbsi.app.views import shared
from cbsi.app.views.shared import customer_id_text, label
from cbsi.churn.analysis import ABOVE_THRESHOLD_CATEGORY
from cbsi.churn.dataset import TARGET_DEFINITION
from cbsi.profiling.insights import _decisive_signals, _key_opportunities, _key_risks
from cbsi.profiling.kpis import kpi_definition

APP_FILE = Path(__file__).resolve().parents[1] / "src" / "cbsi" / "app" / "main.py"
SIGNAL_FEATURES = ("recency_days", "unique_products", "avg_order_value", "active_days")


def _capture_vega(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[pd.DataFrame, dict[str, Any]]]:
    captured: list[tuple[pd.DataFrame, dict[str, Any]]] = []
    monkeypatch.setattr(
        shared.st,
        "vega_lite_chart",
        lambda data, spec, **kwargs: captured.append((data, spec)),
    )
    return captured



def _indices(**overrides: float) -> dict[str, float]:
    base = {
        "monetary": 1.0,
        "frequency": 1.0,
        "recency_days": 1.0,
        "active_days": 1.0,
        "unique_products": 1.0,
        "avg_order_value": 1.0,
    }
    base.update(overrides)
    return base


@pytest.fixture
def dashboard(
    analysis_bundle: AnalysisBundle, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> AppTest:
    workbook = tmp_path / "retail.xlsx"
    workbook.write_bytes(b"Synthetic workbook path for mocked presentation tests")
    monkeypatch.setattr(state, "cached_analysis", lambda *args, **kwargs: deepcopy(analysis_bundle))
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(workbook))
    next(button for button in app.button if button.label == "Run analysis").click()
    return app.run(timeout=30)


@pytest.mark.parametrize(
    ("value", "expected"),
    (
        (12347.0, "12347"),
        (12347.5, "12347.5"),
        ("00123", "00123"),
        ("U-000", "U-000"),
        (42, "42"),
    ),
)
def test_customer_id_text_never_invents_a_decimal_suffix(
    value: object, expected: str
) -> None:
    assert customer_id_text(value) == expected


def test_segment_bar_chart_keeps_full_names_and_cluster_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_vega(monkeypatch)
    long_label = "High-value, frequent buyers across urban markets, holiday shoppers"
    frame = pd.DataFrame(
        {
            "segment_display": [
                f"{long_label} (cluster 7)",
                "Low value, recent (cluster 3)",
            ],
            "customer_count": [1234, 5],
        }
    )

    shared.horizontal_bar_chart(frame, "segment_display", "customer_count")

    data, spec = captured[0]
    rendered = data["Segment (cluster)"].tolist()
    assert rendered == frame["segment_display"].tolist()
    assert all("(cluster " in name for name in rendered)
    assert not any("…" in name or "..." in name for name in rendered)
    assert spec["config"]["axis"]["labelLimit"] == 0
    assert spec["encoding"]["y"] == {
        "field": "Segment (cluster)",
        "type": "nominal",
        "title": "Segment (cluster)",
    }
    assert spec["encoding"]["x"]["title"] == "Customers"
    assert spec["encoding"]["color"] == {"value": shared.ACCENT}
    assert "yOffset" not in spec["encoding"]


def test_grouped_bar_chart_offsets_a_second_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_vega(monkeypatch)
    frame = pd.DataFrame(
        {
            "Segment (cluster)": ["Alpha (cluster 0)", "Beta (cluster 1)"],
            "Feature": ["Recency (days)", "Recency (days)"],
            "Value": [1.2, 0.8],
        }
    )

    shared.horizontal_bar_chart(
        frame, "Segment (cluster)", "Value", color="Feature", stack=False
    )

    _, spec = captured[0]
    assert spec["config"]["axis"]["labelLimit"] == 0
    assert spec["encoding"]["color"] == {
        "field": "Feature",
        "type": "nominal",
        "title": "Feature",
    }
    assert spec["encoding"]["yOffset"] == {"field": "Feature", "type": "nominal"}


def test_bar_chart_renders_its_title_and_delegates(monkeypatch: pytest.MonkeyPatch) -> None:
    headings: list[str] = []
    delegated: list[tuple[tuple[object, ...], dict[str, object]]] = []
    monkeypatch.setattr(shared.st, "subheader", headings.append)
    monkeypatch.setattr(
        shared,
        "horizontal_bar_chart",
        lambda *args, **kwargs: delegated.append((args, kwargs)),
    )

    shared.bar_chart(
        pd.DataFrame({"segment_display": ["A (cluster 0)"], "churn_rate": [0.2]}),
        "segment_display",
        "churn_rate",
        "Historical segments · observed inactivity rate",
    )

    assert headings == ["Historical segments · observed inactivity rate"]
    assert delegated[0][1] == {"color": None, "stack": True}


def test_chart_helpers_report_empty_frames(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture_vega(monkeypatch)
    messages: list[str] = []
    monkeypatch.setattr(shared.st, "info", messages.append)

    shared.horizontal_bar_chart(pd.DataFrame(), "segment_display", "customer_count")
    shared.scatter_chart(pd.DataFrame(), x="a", y="b", size="c", color="d")

    assert messages == ["No chart data available.", "No chart data available."]
    assert captured == []


def test_scatter_chart_shows_full_legend_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _capture_vega(monkeypatch)
    frame = pd.DataFrame(
        {
            "Share of assigned customers": [0.3, 0.7],
            "Monetary value": [100.0, 900.0],
            "Customers": [10, 20],
            "Segment (cluster)": [
                "High-value, frequent buyers across urban markets (cluster 4)",
                "Low value, recent (cluster 5)",
            ],
        }
    )

    shared.scatter_chart(
        frame,
        x="Share of assigned customers",
        y="Monetary value",
        size="Customers",
        color="Segment (cluster)",
    )

    data, spec = captured[0]
    assert spec["config"]["legend"]["labelLimit"] == 0
    assert spec["mark"] == "circle"
    assert spec["encoding"]["color"]["field"] == "Segment (cluster)"
    assert spec["encoding"]["color"]["legend"]["orient"] == "bottom"
    assert spec["encoding"]["color"]["legend"]["columns"] == 1
    assert spec["encoding"]["size"]["legend"]["orient"] == "bottom"
    assert data.columns.tolist() == list(frame.columns)
    assert not any("…" in name for name in data["Segment (cluster)"])


def test_historical_segment_labels_keep_full_names_and_counts() -> None:
    frame = pd.DataFrame(
        {
            "segment_label": [
                "Low value, recent",
                "High-value, frequent buyers across urban markets",
            ],
            "cluster": [3, 8],
            "customer_count": [1234, 5],
        }
    )

    labels = shared.segment_count_labels(frame)

    assert labels == [
        "Low value, recent (cluster 3) · n=1,234",
        "High-value, frequent buyers across urban markets (cluster 8) · n=5",
    ]


def test_dashboard_labels_humanize_raw_columns() -> None:
    assert label("monetary_total") == "Monetary value"
    assert label("customer_share") == "Share of assigned customers"
    assert label("observation_end") == "Observation cutoff"
    assert label("prediction_end") == "Prediction-window end"
    assert label("increases_risk") == "Increases inactivity risk"
    assert label("decreases_risk") == "Decreases inactivity risk"
    assert label("not_available") == "Direction not available"


def test_show_table_humanizes_snapshot_window_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frame = pd.DataFrame(
        {"observation_end": ["2021-03-31"], "prediction_end": ["2021-06-29"]}
    )
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(shared.st, "dataframe", lambda styled, **kwargs: captured.append(kwargs))

    shared.show_table(frame)

    config = captured[0]["column_config"]
    assert config["observation_end"] == "Observation cutoff"
    assert config["prediction_end"] == "Prediction-window end"


def test_feature_importance_display_is_human_readable() -> None:
    importance = pd.DataFrame(
        {
            "feature": ["recency_days", "unique_products", "not_a_feature_name"],
            "importance": [0.4, 0.3, 0.2],
            "direction": ["increases_risk", "decreases_risk", "not_available"],
        }
    )

    display = churn_view.feature_importance_display(importance)

    assert display.columns.tolist() == ["Feature", "Importance", "Direction"]
    assert display["Feature"].tolist() == [
        "Recency (days)",
        "Unique products",
        "Not a feature name",
    ]
    assert display["Direction"].tolist() == [
        "Increases inactivity risk",
        "Decreases inactivity risk",
        "Direction not available",
    ]
    assert importance["feature"].tolist() == [
        "recency_days",
        "unique_products",
        "not_a_feature_name",
    ]


def test_churn_target_definition_keeps_readable_window_terms() -> None:
    assert "observation cutoff" in TARGET_DEFINITION
    assert "prediction-window end" in TARGET_DEFINITION
    assert "(exclusive start, inclusive end)" in TARGET_DEFINITION
    assert "observation_end" not in TARGET_DEFINITION
    assert "prediction_end" not in TARGET_DEFINITION

    numerator = kpi_definition("historical_inactivity_prevalence").numerator
    assert "observation cutoff" in numerator
    assert "observation_end" not in numerator


def test_churn_page_avoids_raw_window_field_names(dashboard: AppTest) -> None:
    dashboard.radio(key="page").set_value("Churn Intelligence").run(timeout=30)

    assert not dashboard.exception
    visible = " ".join(
        [message.value for message in dashboard.caption]
        + [message.value for message in dashboard.markdown]
        + [element.value for element in dashboard.subheader]
    )
    assert "observation cutoff" in visible
    assert "prediction-window end" in visible
    assert "observation_end" not in visible
    assert "prediction_end" not in visible


def test_explorer_shows_float_customer_ids_without_decimal_suffix(dashboard: AppTest) -> None:
    app = dashboard
    scored = app.session_state["analysis_bundle"].scored_customers
    position = scored.index[scored["customer_id"].eq("U-000")][0]
    scored["customer_id"] = scored["customer_id"].astype(object)
    scored.loc[position, "customer_id"] = 99999.0

    app.radio(key="page").set_value("Customer Intelligence Explorer").run(timeout=30)
    app.text_input(key="explorer_search").set_value("99999").run(timeout=30)

    assert not app.exception
    assert app.selectbox(key="selected_customer").options == ["99999"]

    app.selectbox(key="selected_customer").set_value("99999").run(timeout=30)

    assert not app.exception
    headers = [subheader.value for subheader in app.subheader]
    assert "Customer 99999" in headers
    assert "Customer 99999.0" not in headers


@pytest.mark.parametrize(
    ("indices", "category"),
    (
        ({"monetary": 1.7, "recency_days": 1.5}, "RETENTION"),
        ({"monetary": 1.6, "frequency": 1.4}, "LOYALTY"),
        ({"frequency": 0.6, "recency_days": 1.5}, "REACTIVATION"),
        ({"monetary": 0.6, "frequency": 0.7}, "VALUE_DEVELOPMENT"),
        ({"unique_products": 0.7}, "CROSS_SELL"),
    ),
)
def test_decisive_signals_are_readable_strings(
    indices: dict[str, float], category: str
) -> None:
    signals = _decisive_signals(category, _indices(**indices))

    assert isinstance(signals, str) and signals
    for raw in SIGNAL_FEATURES:
        assert raw not in signals


def test_risk_and_opportunity_text_uses_readable_signal_names() -> None:
    risk_text = " ".join(
        _key_risks(_indices(recency_days=1.5, active_days=0.6, unique_products=0.7))
    )
    opportunity_text = " ".join(_key_opportunities(_indices(unique_products=0.7)))
    average_value_text = " ".join(_key_risks(_indices(avg_order_value=0.5)))

    assert "recency index 1.50" in risk_text
    assert "active purchase days index 0.60" in risk_text
    assert "product breadth index 0.70" in risk_text
    assert "product breadth index 0.70" in opportunity_text
    assert "average order value index 0.50" in average_value_text
    for raw in SIGNAL_FEATURES:
        assert raw not in risk_text + opportunity_text + average_value_text


def test_metrics_wraps_only_the_selected_title(monkeypatch: pytest.MonkeyPatch) -> None:
    rendered: dict[str, list[object]] = {"metric": [], "caption": [], "markdown": []}

    class _Null:
        def __enter__(self) -> _Null:
            return self

        def __exit__(self, *_: object) -> bool:
            return False

    monkeypatch.setattr(shared.st, "columns", lambda count: [_Null() for _ in range(count)])
    monkeypatch.setattr(shared.st, "container", lambda **kwargs: _Null())
    monkeypatch.setattr(
        shared.st, "metric", lambda title, value: rendered["metric"].append((title, value))
    )
    monkeypatch.setattr(shared.st, "caption", lambda text: rendered["caption"].append(text))
    monkeypatch.setattr(shared.st, "markdown", lambda text: rendered["markdown"].append(text))

    shared.metrics(
        (("A", "1"), ("Long", "Calibrated probability"), ("B", "2")),
        wrap_title="Long",
    )

    assert rendered["metric"] == [("A", "1"), ("B", "2")]
    assert rendered["caption"] == ["Long"]
    assert rendered["markdown"] == ["**Calibrated probability**"]


def test_churn_score_status_is_rendered_in_full(dashboard: AppTest) -> None:
    dashboard.radio(key="page").set_value("Churn Intelligence").run(timeout=30)

    assert not dashboard.exception
    expected = dashboard.session_state["analysis_bundle"].churn_decision.score_label.capitalize()
    assert "Score status" in [message.value for message in dashboard.caption]
    assert expected not in [metric.value for metric in dashboard.metric]
    assert expected in " ".join(message.value for message in dashboard.markdown)


def test_explorer_decision_category_is_rendered_in_full(dashboard: AppTest) -> None:
    dashboard.radio(key="page").set_value("Customer Intelligence Explorer").run(timeout=30)
    dashboard.multiselect(key="explorer_decision_categories").set_value(
        [ABOVE_THRESHOLD_CATEGORY]
    ).run(timeout=30)

    assert not dashboard.exception
    assert "Decision category" in [message.value for message in dashboard.caption]
    assert ABOVE_THRESHOLD_CATEGORY not in [metric.value for metric in dashboard.metric]
    assert ABOVE_THRESHOLD_CATEGORY in " ".join(
        message.value for message in dashboard.markdown
    )


def test_navigation_exposes_customerlens_destinations_with_captions(
    dashboard: AppTest,
) -> None:
    radio = dashboard.radio(key="page")

    assert radio.options == [
        "Intelligence Overview",
        "Customer Segmentation",
        "Churn Intelligence",
        "Customer Intelligence Explorer",
        "Business Insights",
        "Data Laboratory",
        "Import & preview",
        "Subscription Intelligence",
    ]
    assert list(radio.proto.captions) == [
        "Executive customer and risk view",
        "Segments, profiles and validation",
        "Calibration, threshold and test quality",
        "Customer-level inspection",
        "Testable segment strategies",
        "Dataset, quality and exploration",
        "Read-only source inspection, mapping and confirmation",
        "Subscription lifecycle, revenue and churn workspace",
    ]
    assert "ML Workflow" not in radio.options
    assert radio.value == "Intelligence Overview"


def test_sidebar_brand_block_renders_identity_and_real_status(dashboard: AppTest) -> None:
    bundle = dashboard.session_state["analysis_bundle"]
    markdown = " ".join(element.value for element in dashboard.markdown)
    captions = " ".join(message.value for message in dashboard.caption)

    assert "CustomerLens" in markdown
    assert "Predictive Customer Intelligence" in markdown
    assert "Understand customers. Discover patterns. Predict what comes next." in markdown
    assert 'aria-hidden="true"' in markdown
    assert ">Ready<" in markdown
    assert "Source verified" in captions
    assert f"**{bundle.metadata.customer_count:,}** customers" in markdown
    assert f"**{bundle.current.selection.selected.n_clusters}** segments" in markdown
    assert f"{bundle.churn_split.test.customer_count:,}" in captions


def test_theme_tokens_and_chart_defaults_follow_the_approved_palette() -> None:
    assert theme.CANVAS == "#F7F8FA"
    assert theme.SURFACE == "#FFFFFF"
    assert theme.TEXT_PRIMARY == "#172B4D"
    assert theme.TEXT_SECONDARY == "#5E6C84"
    assert theme.ACCENT == "#2878D0"
    assert theme.ACCENT_STRONG == "#1F63B0"
    assert theme.SUCCESS == "#1F7A4D"
    assert theme.WARNING == "#B54708"
    assert theme.DANGER == "#B42318"
    assert "Segoe UI" in theme.FONT_SANS
    assert theme.VEGA_CONFIG["axis"]["labelLimit"] == 0
    assert theme.VEGA_CONFIG["legend"]["labelLimit"] == 0


def test_chart_specs_apply_shared_theme_without_changing_encodings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = _capture_vega(monkeypatch)
    frame = pd.DataFrame({"Segment (cluster)": ["A (cluster 0)"], "Value": [1.0]})

    shared.horizontal_bar_chart(frame, "Segment (cluster)", "Value")

    data, spec = captured[0]
    assert spec["config"]["axis"]["labelColor"] == theme.TEXT_SECONDARY
    assert spec["config"]["axis"]["labelLimit"] == 0
    assert spec["config"]["view"] == {"stroke": None}
    assert spec["encoding"]["x"] == {
        "field": "Value",
        "type": "quantitative",
        "title": "Value",
    }
    assert data.equals(frame)


def test_status_indicator_always_carries_text_and_a_tone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        shared.st, "markdown", lambda body, **kwargs: captured.append((body, kwargs))
    )

    shared.status_indicator("Future measurement", "neutral")
    shared.status_indicator("Computed from workbook", "success")

    neutral_body, neutral_kwargs = captured[0]
    success_body, _ = captured[1]
    assert ">Future measurement<" in neutral_body
    assert theme.NEUTRAL_SUBTLE in neutral_body
    assert ">Computed from workbook<" in success_body
    assert theme.SUCCESS_SUBTLE in success_body
    assert theme.SUCCESS in success_body
    assert neutral_kwargs == {"unsafe_allow_html": True}


def test_text_metric_card_wraps_the_full_categorical_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rendered: dict[str, list[str]] = {"caption": [], "markdown": []}

    class _Null:
        def __enter__(self) -> _Null:
            return self

        def __exit__(self, *_: object) -> bool:
            return False

    monkeypatch.setattr(shared.st, "container", lambda **kwargs: _Null())
    monkeypatch.setattr(shared.st, "caption", rendered["caption"].append)
    monkeypatch.setattr(shared.st, "markdown", rendered["markdown"].append)

    shared.text_metric_card("Score status", "Calibrated probability · independent snapshot")

    assert rendered["caption"] == ["Score status"]
    assert rendered["markdown"] == ["**Calibrated probability · independent snapshot**"]


def test_callout_and_empty_states_delegate_to_native_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(shared.st, "info", lambda message: calls.append(("info", message)))
    monkeypatch.setattr(shared.st, "warning", lambda message: calls.append(("warning", message)))

    shared.callout_panel("Descriptive hypotheses only.", tone="warning")
    shared.empty_state("No records available for this view.")

    assert calls == [
        ("warning", "Descriptive hypotheses only."),
        ("info", "No records available for this view."),
    ]


def test_filter_summary_humanizes_filters_and_exposes_a_real_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captions: list[str] = []
    buttons: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(shared.st, "caption", captions.append)
    monkeypatch.setattr(
        shared.st, "button", lambda text, **kwargs: buttons.append((text, kwargs))
    )

    shared.filter_summary(
        {"explorer_segments": "2 selected", "explorer_countries": "", "explorer_search": "U-000"}
    )
    reset_calls: list[bool] = []
    shared.filter_summary({}, on_reset=lambda: reset_calls.append(True))

    assert captions == [
        "Active filters — Segments: 2 selected · Search: U-000",
        "Active filters — none",
    ]
    assert buttons[0][0] == "Reset filters"
    buttons[0][1]["on_click"]()
    assert reset_calls == [True]

