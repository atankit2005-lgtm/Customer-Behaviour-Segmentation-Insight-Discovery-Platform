from __future__ import annotations

from copy import deepcopy
from dataclasses import fields, replace
from pathlib import Path

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from streamlit.testing.v1 import AppTest

from cbsi.app import state
from cbsi.app.pipeline import AnalysisBundle, AnalysisConfig, analyze_transactions
from cbsi.app.views.shared import label, segment_count_labels
from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.eda import build_eda_bundle
from cbsi.features.customer import CUSTOMER_FEATURE_COLUMNS
from cbsi.preprocessing.transactions import split_transactions
from cbsi.profiling import NOISE_CLUSTER, NOISE_SEGMENT_LABEL

APP_FILE = Path(__file__).resolve().parents[1] / "src" / "cbsi" / "app" / "main.py"
README_FILE = Path(__file__).resolve().parents[1] / "README.md"
UNCALIBRATED_SAMPLE_FLOOR = 10_000


def _eda_dataframes(bundle: AnalysisBundle) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for field in fields(bundle.eda):
        value = getattr(bundle.eda, field.name)
        if isinstance(value, pd.DataFrame):
            frames[field.name] = value
        elif isinstance(value, dict):
            for key, frame in value.items():
                frames[f"{field.name}.{key}"] = frame
    frames["overview.sheet_summary"] = bundle.eda.overview.sheet_summary
    frames["overview.column_summary"] = bundle.eda.overview.column_summary
    return frames


@pytest.fixture
def dashboard(
    analysis_bundle: AnalysisBundle, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> AppTest:
    workbook = tmp_path / "retail.xlsx"
    workbook.write_bytes(b"Synthetic workbook path for mocked UI tests")
    monkeypatch.setattr(state, "cached_analysis", lambda *args, **kwargs: deepcopy(analysis_bundle))
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(workbook))
    next(button for button in app.button if button.label == "Run analysis").click()
    return app.run(timeout=30)


@pytest.fixture(scope="module")
def uncalibrated_bundle(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig
) -> AnalysisBundle:
    import cbsi.churn.calibration as churn_calibration

    original_floor = churn_calibration.MIN_CALIBRATION_SAMPLES
    churn_calibration.MIN_CALIBRATION_SAMPLES = UNCALIBRATED_SAMPLE_FLOOR
    try:
        bundle = analyze_transactions(app_transactions, config=app_config)
    finally:
        churn_calibration.MIN_CALIBRATION_SAMPLES = original_floor
    assert not bundle.churn_decision.calibrated
    return bundle


@pytest.fixture
def uncalibrated_dashboard(
    uncalibrated_bundle: AnalysisBundle, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> AppTest:
    workbook = tmp_path / "retail.xlsx"
    workbook.write_bytes(b"Synthetic workbook path for mocked UI tests")
    monkeypatch.setattr(
        state, "cached_analysis", lambda *args, **kwargs: deepcopy(uncalibrated_bundle)
    )
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(workbook))
    next(button for button in app.button if button.label == "Run analysis").click()
    return app.run(timeout=30)


def test_application_import_is_side_effect_free() -> None:
    from cbsi.app.main import main

    assert callable(main)


def test_customer_ids_display_as_identifiers_without_mutating_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd

    from cbsi.app.views import shared

    frame = pd.DataFrame({"customer_id": [12347.0, "00123", "U-000", 12347.5]})
    before = frame.copy(deep=True)
    captured: list[pd.DataFrame] = []
    monkeypatch.setattr(
        shared.st, "dataframe", lambda styled, **kwargs: captured.append(styled.data)
    )
    shared.show_table(frame)
    assert captured[0]["customer_id"].tolist() == ["12347", "00123", "U-000", "12347.5"]
    assert_frame_equal(frame, before)


def test_initial_dashboard_explains_readiness_without_training() -> None:
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    assert not app.exception
    assert app.text_input(key="dataset_path").value.endswith("online_retail_II.xlsx")
    assert any(button.label == "Run analysis" for button in app.button)
    assert app.info


def test_import_preview_warning_confirmation_and_rejection_flow(
    analysis_bundle: AnalysisBundle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import cbsi.app.pipeline as pipeline

    content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country,Line ID\n"
        b"001,A1,Product A,2,2021-01-01 10:00:00,1.50,0007,United Kingdom,1\n"
        b"002,A2,Product B,1,2021-01-02 11:00:00,3.00,0008,France,1\n"
    )
    monkeypatch.setattr(pipeline, "analyze_transactions", lambda *args, **kwargs: analysis_bundle)
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.radio(key="page").set_value("Import & preview").run(timeout=30)
    app.file_uploader(key="stage12_import_file").set_value(
        ("orders.csv", content, "text/csv")
    ).run(timeout=30)

    next(button for button in app.button if button.label == "Inspect source").click()
    app.run(timeout=30)
    content_hash = app.session_state["stage12_import_inspection"].content_hash
    app.selectbox(key=f"stage12_map_{content_hash[:8]}_8").select(
        "External line ID (optional)"
    )
    next(button for button in app.button if button.label == "Validate and preview").click()
    app.run(timeout=30)

    confirm = app.button(key="stage12_confirm_import")
    assert confirm.disabled
    content_hash = app.session_state["stage12_import_preview"].inspection.content_hash
    app.checkbox(key=f"stage12_ack_{content_hash[:12]}").set_value(True)
    app.run(timeout=30)
    app.button(key="stage12_confirm_import").click()
    app.run(timeout=30)

    assert not app.exception
    assert app.session_state["stage12_analysis_runs"][-1].status == "ok"
    assert app.session_state["analysis_bundle"] is analysis_bundle
    lineage = app.session_state["stage12_line_identity_history"][-1]
    assert lineage.import_id == app.session_state["stage12_import_history"][-1].import_id
    assert len(lineage.line_ids) == 2
    assert set(lineage.line_id_sources) == {"source_namespaced"}
    assert lineage.external_line_ids == ("1", "1")
    next(button for button in app.button if button.label == "Reject preview and start over").click()
    app.run(timeout=30)
    assert app.session_state["stage12_import_attempts"][-1].outcome == "rejected"


def test_confirmed_analysis_failure_retains_manifest_and_records_failed_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import cbsi.app.pipeline as pipeline

    content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b"001,A1,Product A,2,2021-01-01 10:00:00,1.50,0007,United Kingdom\n"
        b"002,A2,Product B,1,2021-01-02 11:00:00,3.00,0008,France\n"
    )

    def fail_analysis(*args, **kwargs):
        raise RuntimeError("synthetic analysis failure")

    monkeypatch.setattr(pipeline, "analyze_transactions", fail_analysis)
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.radio(key="page").set_value("Import & preview").run(timeout=30)
    app.file_uploader(key="stage12_import_file").set_value(
        ("orders.csv", content, "text/csv")
    ).run(timeout=30)
    next(button for button in app.button if button.label == "Inspect source").click()
    app.run(timeout=30)
    next(button for button in app.button if button.label == "Validate and preview").click()
    app.run(timeout=30)

    preview = app.session_state["stage12_import_preview"]
    app.checkbox(key=f"stage12_ack_{preview.inspection.content_hash[:12]}").set_value(True)
    app.run(timeout=30)
    app.button(key="stage12_confirm_import").click()
    app.run(timeout=30)

    assert app.session_state["stage12_import_history"]
    assert app.session_state["stage12_line_identity_history"]
    failed_run = app.session_state["stage12_analysis_runs"][-1]
    assert failed_run.status == "error"
    assert failed_run.error == "RuntimeError: synthetic analysis failure"
    assert failed_run.import_id == app.session_state["stage12_import_history"][-1].import_id
    assert any("Analysis failed" in message.value for message in app.error)


def test_import_page_without_source_does_not_create_provenance() -> None:
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.radio(key="page").set_value("Import & preview").run(timeout=30)

    assert not app.exception
    assert not app.session_state["stage12_import_history"]
    assert not app.session_state["stage12_line_identity_history"]
    assert not app.session_state["stage12_analysis_runs"]
    assert any("Select a CSV or Excel workbook" in message.value for message in app.info)


def test_all_dashboard_pages_render_without_exceptions(dashboard: AppTest) -> None:
    navigation = dashboard.radio(key="page")
    assert len(navigation.options) == 8
    for page in navigation.options:
        dashboard.radio(key="page").set_value(page).run(timeout=30)
        assert not dashboard.exception, page
        assert not dashboard.error, page
        assert dashboard.title or dashboard.header, page


def test_eda_page_renders_every_section(dashboard: AppTest) -> None:
    dashboard.radio(key="page").set_value("Data Laboratory").run(timeout=30)
    assert not dashboard.exception
    assert not dashboard.error
    assert any(title.value == "Exploratory Data Analysis" for title in dashboard.title)
    sections = {element.value for element in dashboard.subheader}
    for section in (
        "Dataset scope",
        "Row-level eligibility",
        "Monthly activity",
        "Repeat purchasing and lifecycle",
        "Countries by eligible purchase revenue",
        "Top stock codes by revenue",
        "Descriptive statistics · customer behavior",
        "Deterministic observations from this dataset",
    ):
        assert section in sections, section
    assert len(dashboard.dataframe) >= 8


def test_eda_return_rate_metrics_separate_customer_mean_from_portfolio(
    dashboard: AppTest,
) -> None:
    dashboard.radio(key="page").set_value("Data Laboratory").run(timeout=30)
    labelled = {metric.label: metric.value for metric in dashboard.metric}
    assert "Mean customer return rate" in labelled
    assert "Portfolio return rate" in labelled
    flows = dashboard.session_state["analysis_bundle"].eda.purchase_return.set_index("scope")
    expected = flows.loc["Usable returns", "units"] / flows.loc["Eligible purchases", "units"]
    assert labelled["Portfolio return rate"] == f"{expected:.2%}"
    captions = " ".join(caption.value.lower() for caption in dashboard.caption)
    assert "mean customer return rate is the arithmetic mean" in captions
    assert "portfolio return rate is total returned units" in captions


def test_percentage_columns_use_a_single_percentage_format(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cbsi.app.views import shared

    frame = pd.DataFrame(
        {
            "return_rate_mean": [0.0512],
            "return_rate": [0.04],
            "revenue_share": [0.25],
            "share": [0.5],
            "outlier_share": [0.125],
            "customer_count": [7],
            "revenue": [12.345],
        }
    )
    captured: list[object] = []
    monkeypatch.setattr(
        shared.st, "dataframe", lambda styled, **kwargs: captured.append(styled)
    )

    shared.show_table(frame)

    assert shared.column_format("return_rate_mean", frame["return_rate_mean"]) == "{:.1%}"
    html = captured[0].to_html()
    assert "5.1%" in html
    assert "25.0%" in html
    assert "12.5%" in html
    assert "512.0%" not in html


def test_eda_page_renders_empty_states(
    analysis_bundle: AnalysisBundle, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    empty_transactions = pd.DataFrame(columns=TRANSACTION_COLUMNS)
    empty_features = pd.DataFrame(columns=CUSTOMER_FEATURE_COLUMNS)
    empty_eda = build_eda_bundle(
        empty_transactions, split_transactions(empty_transactions), empty_features
    )
    bundle = replace(analysis_bundle, eda=empty_eda)
    workbook = tmp_path / "retail.xlsx"
    workbook.write_bytes(b"Synthetic workbook path for mocked UI tests")
    monkeypatch.setattr(state, "cached_analysis", lambda *args, **kwargs: deepcopy(bundle))

    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(workbook))
    next(button for button in app.button if button.label == "Run analysis").click()
    app.run(timeout=30)
    app.radio(key="page").set_value("Data Laboratory").run(timeout=30)

    assert not app.exception
    assert not app.error
    infos = {message.value for message in app.info}
    assert "No observations are available for this chart." in infos
    assert "No country values are available for eligible purchases." in infos
    assert "No product values are available for eligible purchases." in infos


def test_ui_navigation_does_not_recompute_pipeline(
    dashboard: AppTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_recompute(*args: object) -> AnalysisBundle:
        raise AssertionError("Navigation must reuse the session bundle")

    monkeypatch.setattr(state, "cached_analysis", unexpected_recompute)
    for page in dashboard.radio(key="page").options:
        dashboard.radio(key="page").set_value(page).run(timeout=30)
        assert not dashboard.exception
        assert not dashboard.error


def test_explorer_filters_search_and_customer_selection(dashboard: AppTest) -> None:
    dashboard.radio(key="page").set_value("Customer Intelligence Explorer").run(timeout=30)
    dashboard.text_input(key="explorer_search").set_value("U-000").run(timeout=30)
    assert dashboard.selectbox(key="selected_customer").options == ["U-000"]
    assert not dashboard.exception
    dashboard.text_input(key="explorer_search").set_value(".*").run(timeout=30)
    assert any("No customers match" in message.value for message in dashboard.info)
    assert not dashboard.exception
    dashboard.text_input(key="explorer_search").set_value("")
    dashboard.multiselect(key="explorer_decision_categories").set_value([]).run(timeout=30)
    assert any("No customers match" in message.value for message in dashboard.info)
    assert not dashboard.exception


def test_churn_page_reports_calibration_threshold_and_two_categories(
    dashboard: AppTest,
) -> None:
    dashboard.radio(key="page").set_value("Churn Intelligence").run(timeout=30)

    assert not dashboard.exception
    assert not dashboard.error
    labelled = {metric.label: metric.value for metric in dashboard.metric}
    assert labelled["Calibration status"] in {"Available", "Unavailable"}
    assert "Operating threshold" in labelled
    assert 0.0 < float(labelled["Operating threshold"]) < 1.0
    subheaders = {element.value for element in dashboard.subheader}
    assert "Probability diagnostics · Brier score and reliability" in subheaders
    assert "Historical test · decision categories" in subheaders
    captions = " ".join(caption.value.lower() for caption in dashboard.caption)
    assert "sigmoid" in captions or "not calibrated" in captions
    assert "brier" in captions


def test_churn_page_states_validation_results_are_in_sample(dashboard: AppTest) -> None:
    dashboard.radio(key="page").set_value("Churn Intelligence").run(timeout=30)

    assert not dashboard.exception
    captions = " ".join(caption.value.lower() for caption in dashboard.caption)
    assert "validation diagnostics are in-sample" in captions
    assert "not independent evidence" in captions
    assert "untouched test snapshot" in captions
    assert "not independent holdout results" in captions


def test_readme_documents_validation_in_sample_caveat() -> None:
    readme = " ".join(README_FILE.read_text(encoding="utf-8").lower().split())

    assert "validation brier and reliability figures are in-sample fit diagnostics" in readme
    assert "not independent evidence" in readme
    assert "untouched **test** snapshot provides the independent retrospective evaluation" in readme
    assert "validation figures are in-sample fit diagnostics" in readme
    assert "all figures are retrospective holdout results" not in readme


def test_reliability_labels_follow_calibration_availability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cbsi.app.views import churn as churn_view
    from cbsi.app.views import shared

    frame = pd.DataFrame(
        {
            "bin_index": [0],
            "mean_predicted_probability": [0.25],
            "observed_positive_fraction": [0.0],
        }
    )
    captured: list[dict[str, object]] = []
    monkeypatch.setattr(
        shared.st, "dataframe", lambda styled, **kwargs: captured.append(kwargs)
    )

    shared.show_table(frame, labels=churn_view.reliability_labels(False))
    shared.show_table(frame, labels=churn_view.reliability_labels(True))

    uncalibrated, calibrated = captured
    assert uncalibrated["column_config"]["mean_predicted_probability"] == "Mean predicted score"
    assert (
        calibrated["column_config"]["mean_predicted_probability"]
        == "Mean predicted probability"
    )
    assert churn_view.diagnostics_heading(False) == (
        "Uncalibrated score diagnostics · Brier score and reliability"
    )
    assert churn_view.diagnostics_heading(True) == (
        "Probability diagnostics · Brier score and reliability"
    )


def test_churn_page_reports_uncalibrated_fallback_without_probability_labels(
    uncalibrated_dashboard: AppTest,
) -> None:
    uncalibrated_dashboard.radio(key="page").set_value("Churn Intelligence").run(timeout=30)

    assert not uncalibrated_dashboard.exception
    assert not uncalibrated_dashboard.error

    warnings = " ".join(message.value for message in uncalibrated_dashboard.warning)
    assert "not calibrated" in warnings
    assert "at least 10000 are required to fit a sigmoid calibrator" in warnings

    labelled = {metric.label: metric.value for metric in uncalibrated_dashboard.metric}
    assert labelled["Calibration status"] == "Unavailable"
    assert 0.0 < float(labelled["Operating threshold"]) < 1.0
    assert "At-or-above threshold" in labelled
    assert "Below threshold" in labelled
    # Score status is wrapped text, not a metric card, so the full value stays visible
    # instead of being ellipsized in a narrow column.
    assert "Score status" in [caption.value for caption in uncalibrated_dashboard.caption]
    assert "Uncalibrated model score" in " ".join(
        message.value for message in uncalibrated_dashboard.markdown
    )

    subheaders = {element.value for element in uncalibrated_dashboard.subheader}
    assert "Uncalibrated score diagnostics · Brier score and reliability" in subheaders
    assert "Probability diagnostics · Brier score and reliability" not in subheaders

    captions = " ".join(caption.value.lower() for caption in uncalibrated_dashboard.caption)
    assert "uncalibrated score" in captions
    assert "mean predicted score" in captions
    assert "mean predicted probability" not in captions
    assert "was fitted on validation" not in captions
    assert "in-sample" in captions
    assert "not independent evidence" in captions


def test_empty_feature_selection_is_an_informative_state(dashboard: AppTest) -> None:
    dashboard.radio(key="page").set_value("Customer Segmentation").run(timeout=30)
    dashboard.multiselect(key="segment_comparison_features").set_value([]).run(timeout=30)
    assert any("Select at least one" in message.value for message in dashboard.info)
    assert not dashboard.exception


def test_views_do_not_mutate_the_session_bundle(dashboard: AppTest) -> None:
    before = deepcopy(dashboard.session_state["analysis_bundle"])
    before_frames = {
        name: frame.copy(deep=True) for name, frame in _eda_dataframes(before).items()
    }
    for page in dashboard.radio(key="page").options:
        dashboard.radio(key="page").set_value(page).run(timeout=30)
    after = dashboard.session_state["analysis_bundle"]
    assert_frame_equal(before.predictions, after.predictions)
    assert_frame_equal(before.current.profiles.summary, after.current.profiles.summary)
    assert_frame_equal(before.historical.profiles.customers, after.historical.profiles.customers)
    for name, frame in _eda_dataframes(after).items():
        assert_frame_equal(frame, before_frames[name], obj=name)


def test_changed_source_clears_previous_results(dashboard: AppTest) -> None:
    workbook = Path(dashboard.text_input(key="dataset_path").value)
    workbook.write_bytes(b"Changed synthetic source fingerprint")
    dashboard.run(timeout=30)
    assert dashboard.warning
    assert not dashboard.metric
    assert dashboard.session_state["analysis_bundle"] is None


def test_missing_workbook_has_useful_error_without_results(tmp_path: Path) -> None:
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(tmp_path / "missing.xlsx"))
    next(button for button in app.button if button.label == "Run analysis").click()
    app.run(timeout=30)
    assert app.error
    assert not app.metric


def test_non_workbook_paths_are_rejected_without_reading(tmp_path: Path) -> None:
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(tmp_path / ".env"))
    next(button for button in app.button if button.label == "Run analysis").click()
    app.run(timeout=30)
    assert app.error
    assert not app.metric


def test_pipeline_error_is_visible_and_does_not_show_stale_results(
    dashboard: AppTest, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failed_pipeline(*args: object) -> AnalysisBundle:
        raise ValueError("Churn target must contain both binary classes")

    monkeypatch.setattr(state, "cached_analysis", failed_pipeline)
    next(button for button in dashboard.button if button.label == "Run analysis").click()
    dashboard.run(timeout=30)
    assert dashboard.error
    assert not dashboard.metric


def test_cache_isolation_and_file_fingerprint_invalidation(
    analysis_bundle: AnalysisBundle, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import cbsi.app.pipeline as pipeline

    calls: list[str] = []
    workbook = tmp_path / "cache-test.xlsx"
    workbook.write_bytes(b"Synthetic cache fixture")
    fingerprint = state.source_fingerprint(str(workbook))

    def fake_run(path: str) -> AnalysisBundle:
        calls.append(path)
        return deepcopy(analysis_bundle)

    monkeypatch.setattr(pipeline, "run_analysis", fake_run)
    state.cached_analysis.clear()
    try:
        first = state.cached_analysis(*fingerprint)
        first.predictions.loc[:, "churn_probability"] = 0
        second = state.cached_analysis(*fingerprint)
        assert_frame_equal(second.predictions, analysis_bundle.predictions)
        assert calls == [str(workbook)]
        workbook.write_bytes(b"Changed synthetic cache fixture")
        state.cached_analysis(*state.source_fingerprint(str(workbook)))
        assert calls == [str(workbook), str(workbook)]
    finally:
        state.cached_analysis.clear()


def test_business_insights_page_exposes_identity_evidence_and_kpi_status(
    dashboard: AppTest,
) -> None:
    app = dashboard
    bundle = app.session_state["analysis_bundle"]
    app.radio(key="page").set_value("Business Insights").run(timeout=30)

    assert not app.exception
    assert "Business Insights" in [title.value for title in app.title]

    infos = " ".join(message.value for message in app.info)
    assert "descriptive recommendations, not causal findings" in infos
    assert "do not estimate uplift, profitability or guaranteed retention outcomes" in infos

    captions = " ".join(caption.value for caption in app.caption)
    assert "cluster ID is the stable identity" in captions
    assert "assigned, non-noise customers as the denominator" in captions
    assert "DBSCAN noise is excluded and reported separately" in captions
    assert "Future measurements are not computed in this retrospective analysis" in captions
    for _, insight in bundle.current.insights.iterrows():
        assert f"Cluster ID {int(insight['cluster'])}" in captions
        assert (
            f"{int(insight['customer_count']):,} customers "
            f"({insight['customer_share']:.1%} of assigned, non-noise customers)"
        ) in captions
        assert (
            f"Strategy: {label(insight['strategy_category'])} · "
            f"Priority: {insight['priority']}"
        ) in captions

    subheaders = [subheader.value for subheader in app.subheader]
    for cluster in bundle.current.insights["cluster"]:
        assert any(f"(cluster {int(cluster)})" in value for value in subheaders)

    markdown = " ".join(element.value for element in app.markdown)
    assert "Measured characteristics" in markdown
    assert "x overall" in markdown
    assert "Recommended actions (hypotheses to test)" in markdown
    assert "Risks to monitor" in markdown
    assert "Opportunities to test" in markdown
    assert "Evidence and rationale" in markdown
    assert "Decisive measured signals" in markdown
    assert "not evidence that the recommended actions change customer behaviour" in markdown
    assert "Recommended KPIs" in markdown
    assert "computed from workbook" in markdown
    assert "index " in markdown
    assert NOISE_SEGMENT_LABEL not in markdown
    assert all(NOISE_SEGMENT_LABEL not in value for value in subheaders)

    assert "KPI definitions and measurement status" in [
        expander.label for expander in app.expander
    ]

    frames = [element.value for element in app.dataframe]
    insight_tables = [frame for frame in frames if "strategy_category" in frame.columns]
    assert len(insight_tables) == 1
    insight_table = insight_tables[0]
    assert insight_table.columns.tolist() == [
        "cluster",
        "segment_label",
        "customer_count",
        "customer_share",
        "strategy_category",
        "priority",
        "primary_objective",
    ]
    assert sorted(insight_table["cluster"]) == sorted(bundle.current.insights["cluster"])
    assert insight_table["customer_share"].between(0, 1).all()
    assert insight_table["customer_count"].gt(0).all()

    kpi_tables = [
        frame for frame in frames if "key" in frame.columns and "status" in frame.columns
    ]
    assert len(kpi_tables) == 1
    kpi_table = kpi_tables[0]
    used_kpis = {
        key for values in bundle.current.insights["recommended_kpis"] for key in values
    }
    assert set(kpi_table["key"]) == used_kpis
    for _, row in kpi_table.iterrows():
        assert row["status"] in {"computed from workbook", "future measurement"}
        assert row["formula"].strip()
        assert row["limitations"].strip()


def test_churn_page_states_auto_scaled_rates_and_customer_counts(dashboard: AppTest) -> None:
    app = dashboard
    bundle = app.session_state["analysis_bundle"]
    app.radio(key="page").set_value("Churn Intelligence").run(timeout=30)

    assert not app.exception
    captions = " ".join(caption.value for caption in app.caption)
    assert "plotted on an auto-scaled axis" in captions
    assert "each bar label includes its customer count (n)" in captions
    assert "0–1 chart scale" not in captions
    assert "0-1 chart scale" not in captions

    normal = bundle.segment_churn.loc[
        ~bundle.segment_churn["cluster"].eq(NOISE_CLUSTER)
    ]
    labels = segment_count_labels(normal)
    assert len(labels) == len(normal)
    for display_label, count in zip(labels, normal["customer_count"], strict=True):
        assert f"n={int(count):,}" in display_label
        assert "(cluster " in display_label

    frames = [element.value for element in app.dataframe]
    segment_tables = [
        frame
        for frame in frames
        if "cluster" in frame.columns and "churn_rate" in frame.columns
    ]
    assert len(segment_tables) == 1
    table = segment_tables[0]
    assert table["cluster"].tolist() == normal["cluster"].tolist()
    assert table["customer_count"].tolist() == normal["customer_count"].tolist()


def test_readme_documents_the_business_insights_methodology() -> None:
    text = README_FILE.read_text(encoding="utf-8")

    assert "## Business Insights Methodology" in text
    for phrase in (
        "HIGH_INDEX_THRESHOLD = 1.20",
        "LOW_INDEX_THRESHOLD = 0.80",
        "RETENTION",
        "LOYALTY",
        "REACTIVATION",
        "VALUE_DEVELOPMENT",
        "CROSS_SELL",
        "ENGAGEMENT",
        "not unique identifiers",
        "assigned non-noise customers",
        "Noise / Unassigned",
        "future measurements",
        "internal clustering",
        "do not prove business effectiveness",
        "deterministic descriptive rules",
        "No such campaign",
        "experiment, uplift measurement, margin or profit evidence exists",
    ):
        assert phrase in text


def test_readme_documents_exact_strategy_precedence_and_engagement_fallback() -> None:
    text = " ".join(README_FILE.read_text(encoding="utf-8").split())

    assert (
        "The high-value-only LOYALTY fallback is evaluated after VALUE_DEVELOPMENT"
        in text
    )
    assert "no decisive category signal exists" in text
    assert "fallback descriptive category" in text
    assert "does not claim that engagement is the proven correct intervention" in text


def test_explorer_distinguishes_clusters_with_identical_labels(dashboard: AppTest) -> None:
    app = dashboard
    bundle = deepcopy(app.session_state["analysis_bundle"])
    summary = bundle.historical.profiles.summary.copy(deep=True)
    insights = bundle.historical.insights.copy(deep=True)
    assert len(summary) >= 2
    first, second = summary["cluster"].iloc[:2].tolist()
    shared_label = "Shared Descriptive Label"

    summary.loc[summary["cluster"].isin([first, second]), "segment_label"] = shared_label
    insights.loc[insights["cluster"].isin([first, second]), "segment_label"] = shared_label
    scored = bundle.scored_customers.copy(deep=True)
    scored.loc[scored["cluster"].isin([first, second]), "segment_label"] = shared_label
    historical = replace(
        bundle.historical,
        profiles=replace(bundle.historical.profiles, summary=summary),
        insights=insights,
    )
    app.session_state["analysis_bundle"] = replace(
        bundle, scored_customers=scored, historical=historical
    )
    app.radio(key="page").set_value("Customer Intelligence Explorer").run(timeout=30)

    assert not app.exception
    options = app.multiselect(key="explorer_segments").options
    matching = [
        option
        for option in options
        if option.startswith(shared_label) and "(cluster " in option
    ]
    assert f"{shared_label} (cluster {int(first)})" in matching
    assert f"{shared_label} (cluster {int(second)})" in matching
    assert len(matching) == 2

    first_option = f"{shared_label} (cluster {int(first)})"
    app.multiselect(key="explorer_segments").set_value([first_option]).run(timeout=30)
    assert not app.exception
    expected = (
        scored.loc[scored["cluster"].eq(first)]
        .sort_values("churn_probability", ascending=False, kind="stable")["customer_id"]
        .astype(str)
        .tolist()
    )
    assert app.selectbox(key="selected_customer").options == expected
    markdown = " ".join(element.value for element in app.markdown)
    assert f"Historical segment:** {first_option}" in markdown
    assert sum(scored["cluster"].eq(second)) > 0


def test_share_denominator_is_labeled_on_segmentation_and_overview(dashboard: AppTest) -> None:
    app = dashboard
    for page in ("Customer Segmentation", "Intelligence Overview"):
        app.radio(key="page").set_value(page).run(timeout=30)
        assert not app.exception
        captions = " ".join(caption.value for caption in app.caption)
        assert "assigned, non-noise customers" in captions
        assert "noise" in captions.lower()
    app.radio(key="page").set_value("Customer Segmentation").run(timeout=30)
    captions = " ".join(caption.value for caption in app.caption)
    assert "Cluster IDs are the stable segment identity" in captions
    assert "descriptive labels are not unique" in captions


def test_import_preview_renders_canonical_tables_and_records_failed_attempts(
    app_transactions: pd.DataFrame,
) -> None:
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.radio(key="page").set_value("Import & preview").run(timeout=30)

    app.file_uploader(key="stage12_import_file").set_value(
        ("empty.csv", b"", "text/csv")
    ).run(timeout=30)
    next(button for button in app.button if button.label == "Inspect source").click()
    app.run(timeout=30)
    assert app.session_state["stage12_import_attempts"][-1].outcome == "inspection_failed"
    assert any("Source inspection failed" in message.value for message in app.error)

    conflicting = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b"I-1,A1,Product A,2,2021-01-01 10:00:00,1.50,0007,UK\n"
        b"I-1,A2,Product B,1,2021-01-01 10:00:00,2.50,0008,UK\n"
    )
    app.file_uploader(key="stage12_import_file").set_value(
        ("conflict.csv", conflicting, "text/csv")
    ).run(timeout=30)
    next(button for button in app.button if button.label == "Inspect source").click()
    app.run(timeout=30)
    next(button for button in app.button if button.label == "Validate and preview").click()
    app.run(timeout=30)
    assert app.session_state["stage12_import_attempts"][-1].outcome == "validation_blocked"
    assert any("multiple customer identities" in message.value for message in app.error)

    source = pd.concat([app_transactions, app_transactions.iloc[[0]]], ignore_index=True)
    source.loc[0, "country"] = " United Kingdom "
    source.loc[len(source) - 1, "country"] = " United Kingdom "
    csv_bytes = source.to_csv(index=False).encode("utf-8")
    app.file_uploader(key="stage12_import_file").set_value(
        ("valid_import.csv", csv_bytes, "text/csv")
    ).run(timeout=30)
    next(button for button in app.button if button.label == "Inspect source").click()
    app.run(timeout=30)
    content_hash = app.session_state["stage12_import_inspection"].content_hash
    app.checkbox(key=f"stage12_trim_text_{content_hash[:8]}").set_value(True)
    next(button for button in app.button if button.label == "Validate and preview").click()
    app.run(timeout=30)

    preview = app.session_state["stage12_import_preview"]
    assert preview is not None
    assert preview.trim_text is True
    assert preview.canonical_commerce is not None
    assert len(preview.canonical_commerce.excluded_lines) == 1
    assert any("Normalized canonical commerce tables" in exp.label for exp in app.expander)

    app.checkbox(key=f"stage12_ack_{content_hash[:12]}").set_value(True)
    app.run(timeout=30)
    app.button(key="stage12_confirm_import").click()
    app.run(timeout=60)

    assert not app.exception
    bundle = app.session_state["analysis_bundle"]
    assert bundle is not None
    assert bundle.canonical_commerce is preview.canonical_commerce
    assert bundle.import_manifest is not None
    assert bundle.analysis_run is not None
    assert bundle.analysis_run.status == "ok"
    assert bundle.analysis_run.import_id == bundle.import_manifest.import_id
    assert bundle.metadata.quality.duplicate_rows == 1


def test_import_preview_uses_selected_profile_end_to_end(
    app_transactions: pd.DataFrame,
) -> None:
    from cbsi.config import DEFAULT_INDUSTRY_PROFILE

    custom_profile = replace(
        DEFAULT_INDUSTRY_PROFILE,
        id="retail.custom_preserve",
        version="2.0.0",
        duplicate_policy=replace(
            DEFAULT_INDUSTRY_PROFILE.duplicate_policy,
            policy="preserve_all",
            applied_at="preprocessing.split_transactions",
        ),
    )
    source = pd.concat([app_transactions, app_transactions.iloc[[0]]], ignore_index=True)
    csv_bytes = source.to_csv(index=False).encode("utf-8")

    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.session_state["stage12_import_profile"] = custom_profile
    app.radio(key="page").set_value("Import & preview").run(timeout=30)
    app.file_uploader(key="stage12_import_file").set_value(
        ("preserve.csv", csv_bytes, "text/csv")
    ).run(timeout=30)
    next(button for button in app.button if button.label == "Inspect source").click()
    app.run(timeout=30)
    next(button for button in app.button if button.label == "Validate and preview").click()
    app.run(timeout=30)

    content_hash = app.session_state["stage12_import_preview"].inspection.content_hash
    app.checkbox(key=f"stage12_ack_{content_hash[:12]}").set_value(True)
    app.run(timeout=30)
    app.button(key="stage12_confirm_import").click()
    app.run(timeout=60)

    assert not app.exception
    bundle = app.session_state["analysis_bundle"]
    assert bundle.config.profile == custom_profile
    assert bundle.import_manifest is not None
    assert bundle.import_manifest.industry_config_version == "retail.custom_preserve/2.0.0"
    assert bundle.metadata.quality.duplicate_rows == 0
    assert bundle.metadata.eligible_transaction_count == len(source)
