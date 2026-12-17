from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from cbsi.app import pipeline, state
from cbsi.app.pipeline import AnalysisConfig
from cbsi.clustering.stability import StabilityConfig
from cbsi.profiling import NOISE_SEGMENT_LABEL

APP_FILE = Path(__file__).resolve().parents[1] / "src" / "cbsi" / "app" / "main.py"


def _force_dbscan_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    original = pipeline.select_best_clustering_result

    def forced(results: object, criteria: object = None) -> object:
        base = original(results, criteria=criteria)
        return replace(
            base,
            selected=replace(
                base.selected,
                model="dbscan",
                parameters={"eps": 1.0, "min_samples": 2},
            ),
        )

    monkeypatch.setattr(pipeline, "select_best_clustering_result", forced)


@pytest.fixture
def noise_dashboard(
    app_transactions: object,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> AppTest:
    _force_dbscan_selection(monkeypatch)
    config = AnalysisConfig(
        k_values=(2, 3),
        dbscan_eps_values=(1.0,),
        dbscan_min_samples_values=(2,),
        silhouette_sample_size=None,
        stability=StabilityConfig(n_repetitions=5, sample_fraction=0.8, random_state=42),
    )
    bundle = pipeline.analyze_transactions(app_transactions, config=config)
    assert bundle.current.profiles.noise_count >= 1
    assert bundle.historical.profiles.noise_count >= 1
    monkeypatch.setattr(state, "cached_analysis", lambda *args, **kwargs: deepcopy(bundle))
    workbook = tmp_path / "retail.xlsx"
    workbook.write_bytes(b"Synthetic workbook path for mocked UI tests")
    app = AppTest.from_file(str(APP_FILE)).run(timeout=30)
    app.text_input(key="dataset_path").set_value(str(workbook))
    next(button for button in app.button if button.label == "Run analysis").click()
    return app.run(timeout=60)


def test_noise_is_reported_and_reconciled_on_existing_pages(noise_dashboard: AppTest) -> None:
    app = noise_dashboard
    bundle = app.session_state["analysis_bundle"]
    assert len(app.radio(key="page").options) == 8
    noise = bundle.current.profiles.noise_count

    app.radio(key="page").set_value("Customer Segmentation").run(timeout=30)
    assert not app.exception
    infos = " ".join(message.value for message in app.info)
    assert NOISE_SEGMENT_LABEL in infos
    assert f"{noise:,} customers" in infos
    assert "excluded from segment profiles" in infos
    captions = " ".join(caption.value for caption in app.caption)
    assert "including any noise/unassigned records" in captions
    assert "noise customers divided by the total customers in that resample" in captions
    assert "non-noise cluster divided by the total customers in that resample" in captions

    app.radio(key="page").set_value("Churn Intelligence").run(timeout=30)
    assert not app.exception
    churn_infos = " ".join(message.value for message in app.info)
    historical_noise = bundle.historical.profiles.noise_count
    assert NOISE_SEGMENT_LABEL in churn_infos
    assert f"{historical_noise:,} of" in churn_infos
    assert "Normal segment rows exclude DBSCAN noise" in churn_infos or any(
        "Normal segment rows exclude DBSCAN noise" in caption.value for caption in app.caption
    )

    app.radio(key="page").set_value("Intelligence Overview").run(timeout=30)
    assert not app.exception
    overview_text = " ".join(
        [message.value for message in app.info]
        + [caption.value for caption in app.caption]
    )
    assert NOISE_SEGMENT_LABEL in overview_text


def test_explorer_can_inspect_noise_without_a_strategy(noise_dashboard: AppTest) -> None:
    app = noise_dashboard
    bundle = app.session_state["analysis_bundle"]
    noise_ids = (
        bundle.scored_customers.loc[
            bundle.scored_customers["segment_label"].eq(NOISE_SEGMENT_LABEL), "customer_id"
        ]
        .astype(str)
        .tolist()
    )
    assert noise_ids

    app.radio(key="page").set_value("Customer Intelligence Explorer").run(timeout=30)
    noise_option = next(
        option
        for option in app.multiselect(key="explorer_segments").options
        if option.startswith(NOISE_SEGMENT_LABEL) and "cluster -1" in option
    )
    app.multiselect(key="explorer_segments").set_value([noise_option]).run(timeout=30)
    assert not app.exception
    assert app.selectbox(key="selected_customer").options == noise_ids

    app.selectbox(key="selected_customer").set_value(noise_ids[0]).run(timeout=30)
    assert not app.exception
    infos = " ".join(message.value for message in app.info)
    assert "DBSCAN did not place this historical test customer in a genuine segment" in infos
    assert any(
        "technical historical cluster ID: -1 (noise)" in caption.value
        for caption in app.caption
    )


def test_stability_is_explicit_on_demand_and_cached(noise_dashboard: AppTest) -> None:
    app = noise_dashboard
    app.radio(key="page").set_value("Customer Segmentation").run(timeout=30)

    assert not app.exception
    assert any(
        "Stability analysis has not been run for this analysis" in message.value
        for message in app.info
    )
    captions = " ".join(caption.value for caption in app.caption)
    assert "5 repetitions" in captions
    assert "80% subsample without replacement" in captions
    assert "random seed 42" in captions
    assert "Adjusted Rand Index" in captions
    assert "stability_results" not in app.session_state

    app.button(key="run_stability").click()
    app.run(timeout=60)
    assert not app.exception
    assert not app.error
    results = app.session_state["stability_results"]
    assert results is not None and len(results) == 3
    for result in results:
        assert result.successful_repetitions + result.failed_repetitions == 5
    assert not any(
        "Stability analysis has not been run for this analysis" in message.value
        for message in app.info
    )
    after_run = " ".join(caption.value for caption in app.caption)
    assert "empirical estimates under this resampling configuration" in after_run
    assert "Conditional non-noise ARI" in after_run

    from cbsi.app.views.segmentation import STABILITY_DISPLAY_COLUMNS

    assert "stability_non_noise_available_repetitions" in STABILITY_DISPLAY_COLUMNS
    assert "stability_non_noise_unavailable_repetitions" in STABILITY_DISPLAY_COLUMNS
    dbscan = next(result for result in results if result.model == "dbscan")
    assert dbscan.non_noise_available_repetitions is not None
    assert dbscan.non_noise_unavailable_repetitions is not None
    assert (
        dbscan.non_noise_available_repetitions + dbscan.non_noise_unavailable_repetitions
        == dbscan.successful_repetitions
    )

    app.radio(key="page").set_value("Intelligence Overview").run(timeout=30)
    app.radio(key="page").set_value("Customer Segmentation").run(timeout=30)
    assert app.session_state["stability_results"] is results
    assert not app.exception

    from cbsi.app.views import segmentation

    def unexpected(*args: object, **kwargs: object) -> object:
        raise AssertionError("Cached stability must not be refitted")

    app.button(key="run_stability").click()
    original = segmentation.evaluate_selection_stability
    segmentation.evaluate_selection_stability = unexpected
    try:
        app.run(timeout=60)
    finally:
        segmentation.evaluate_selection_stability = original
    assert not app.exception
    assert app.session_state["stability_results"] is results


def test_changed_source_clears_cached_stability(noise_dashboard: AppTest) -> None:
    app = noise_dashboard
    app.radio(key="page").set_value("Customer Segmentation").run(timeout=30)
    app.button(key="run_stability").click()
    app.run(timeout=60)
    assert app.session_state["stability_results"] is not None

    Path(app.text_input(key="dataset_path").value).write_bytes(b"Changed source fingerprint")
    app.run(timeout=30)

    assert app.warning
    assert app.session_state["analysis_bundle"] is None
    assert "stability_results" not in app.session_state
    assert "stability_key" not in app.session_state
