"""Focused tests for the app-layer performance work.

Each test pins a property that the optimization relies on: cached figures are reused
byte-for-byte and invalidated when inputs change, staged progress never alters results,
table and chart preparation stay Arrow-safe without changing displayed values, and
session/interaction state survives navigation without recomputing the analysis.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pytest
from pandas.testing import assert_frame_equal
from streamlit.testing.v1 import AppTest

from cbsi.app import state
from cbsi.app.pipeline import AnalysisBundle, AnalysisConfig, analyze_transactions
from cbsi.app.views import eda as eda_view
from cbsi.app.views import segmentation as segmentation_view
from cbsi.app.views import shared

APP_FILE = Path(__file__).resolve().parents[1] / "src" / "cbsi" / "app" / "main.py"


@pytest.fixture
def dashboard(
    analysis_bundle: AnalysisBundle, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> AppTest:
    workbook = tmp_path / "retail.xlsx"
    workbook.write_bytes(b"Synthetic workbook path for performance tests")
    monkeypatch.setattr(state, "cached_analysis", lambda *args, **kwargs: deepcopy(analysis_bundle))
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(workbook))
    next(button for button in app.button if button.label == "Run analysis").click()
    return app.run(timeout=30)


def test_histogram_png_is_rendered_once_then_reused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"count": 0}
    original = shared._render_histogram_png

    def counting(values: pd.Series, title: str, probability: bool) -> bytes:
        calls["count"] += 1
        return original(values, title, probability)

    monkeypatch.setattr(shared, "_render_histogram_png", counting)
    shared._histogram_png.clear()
    try:
        values = pd.Series([0.1, 0.2, 0.3, 0.4, 0.5])
        first = shared._histogram_png(values, "Cache probe", False)
        second = shared._histogram_png(values.copy(), "Cache probe", False)
        assert calls["count"] == 1
        assert first == second
        changed = shared._histogram_png(pd.Series([0.9, 0.8]), "Cache probe", False)
        assert calls["count"] == 2
        assert changed != first
    finally:
        shared._histogram_png.clear()


def test_heatmap_png_is_rendered_once_then_reused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"count": 0}
    original = segmentation_view._render_heatmap_png

    def counting(values: pd.DataFrame, statistic: str) -> bytes:
        calls["count"] += 1
        return original(values, statistic)

    monkeypatch.setattr(segmentation_view, "_render_heatmap_png", counting)
    segmentation_view._heatmap_png.clear()
    try:
        values = pd.DataFrame(
            [[0.10, 0.20], [0.30, 0.40]], index=["a", "b"], columns=["x", "y"]
        )
        first = segmentation_view._heatmap_png(values, "Mean")
        second = segmentation_view._heatmap_png(values.copy(deep=True), "Mean")
        assert calls["count"] == 1
        assert first == second
        changed = segmentation_view._heatmap_png(values, "Median")
        assert calls["count"] == 2
        assert changed != first
    finally:
        segmentation_view._heatmap_png.clear()


def test_progress_reports_ordered_stages_without_changing_results(
    app_transactions: pd.DataFrame,
    app_config: AnalysisConfig,
    analysis_bundle: AnalysisBundle,
) -> None:
    messages: list[str] = []
    bundle = analyze_transactions(
        app_transactions, config=app_config, progress=messages.append
    )

    assert messages == [
        "Preparing transactions and customer features…",
        "Comparing segmentation algorithms across K-Means, Agglomerative and DBSCAN…",
        "Training and validating churn models…",
        "Computing exploratory aggregates…",
    ]
    assert_frame_equal(bundle.predictions, analysis_bundle.predictions)
    assert_frame_equal(bundle.scored_customers, analysis_bundle.scored_customers)
    assert_frame_equal(bundle.feature_importance, analysis_bundle.feature_importance)
    assert_frame_equal(bundle.segment_churn, analysis_bundle.segment_churn)
    assert_frame_equal(bundle.decision_distribution, analysis_bundle.decision_distribution)
    assert_frame_equal(bundle.eda.product_summary, analysis_bundle.eda.product_summary)
    assert bundle.churn_decision.threshold == analysis_bundle.churn_decision.threshold
    assert bundle.test_metrics.roc_auc == analysis_bundle.test_metrics.roc_auc
    assert bundle.test_metrics.f1 == analysis_bundle.test_metrics.f1


def test_show_table_stringifies_mixed_stock_codes_without_changing_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[pd.DataFrame] = []
    monkeypatch.setattr(
        shared.st, "dataframe", lambda styled, **kwargs: captured.append(styled.data)
    )
    frame = pd.DataFrame(
        {"stock_code": [10002, "85123A", 22633], "revenue": [1.5, 2.5, 3.5]}
    )
    before = frame.copy(deep=True)

    shared.show_table(frame)

    display = captured[0]
    assert display["stock_code"].tolist() == ["10002", "85123A", "22633"]
    assert display["revenue"].tolist() == [1.5, 2.5, 3.5]
    assert_frame_equal(frame, before)
    pa.Table.from_pandas(display)


def test_eda_stock_code_chart_data_is_arrow_serializable(
    dashboard: AppTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[pd.DataFrame] = []
    render = eda_view.st.bar_chart

    def capture(frame: pd.DataFrame, *args: object, **kwargs: object) -> object:
        captured.append(frame.copy(deep=True))
        return render(frame, *args, **kwargs)

    monkeypatch.setattr(eda_view.st, "bar_chart", capture)
    dashboard.radio(key="page").set_value("Data Laboratory").run(timeout=30)

    assert not dashboard.exception
    assert not dashboard.error
    stock_charts = [frame for frame in captured if "Stock code" in frame.columns]
    assert stock_charts
    for frame in stock_charts:
        assert all(isinstance(value, str) for value in frame["Stock code"].dropna())
        pa.Table.from_pandas(frame)


def test_navigation_preserves_analysis_bundle_across_pages(dashboard: AppTest) -> None:
    app = dashboard
    original = app.session_state["analysis_bundle"]
    for page in app.radio(key="page").options:
        app.radio(key="page").set_value(page).run(timeout=30)
        assert not app.exception, page
        assert app.session_state["analysis_bundle"] is not None, page
    retained = app.session_state["analysis_bundle"]
    assert_frame_equal(retained.predictions, original.predictions)
    assert_frame_equal(retained.eda.product_summary, original.eda.product_summary)
