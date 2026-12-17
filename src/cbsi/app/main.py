from __future__ import annotations

from typing import TYPE_CHECKING
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import streamlit as st

from cbsi.app import theme

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisBundle

PAGES = (
    "Intelligence Overview",
    "Customer Segmentation",
    "Churn Intelligence",
    "Customer Intelligence Explorer",
    "Business Insights",
    "Data Laboratory",
    "Import & preview",
    "Subscription Intelligence",
)
PAGE_CAPTIONS = (
    "Executive customer and risk view",
    "Segments, profiles and validation",
    "Calibration, threshold and test quality",
    "Customer-level inspection",
    "Testable segment strategies",
    "Dataset, quality and exploration",
    "Read-only source inspection, mapping and confirmation",
    "Subscription lifecycle, revenue and churn workspace",
)
EXPECTED_ERRORS = (OSError, ValueError, ImportError, BadZipFile, ParseError, EOFError)


def _run_analysis() -> None:
    from cbsi.app.state import (
        cached_analysis,
        clear_analysis,
        progress_reporter,
        source_fingerprint,
    )

    try:
        fingerprint = source_fingerprint(st.session_state["dataset_path"])
    except EXPECTED_ERRORS as error:
        clear_analysis()
        st.session_state["analysis_error"] = error
        return
    if st.session_state["analysis_fingerprint"] != fingerprint:
        # New or changed source: drop stale results, explorer selections and stability runs.
        clear_analysis()
    status = st.status("Running analysis…", expanded=True)
    token = progress_reporter.set(lambda message: status.update(label=message))
    try:
        bundle = cached_analysis(*fingerprint)
        if source_fingerprint(st.session_state["dataset_path"]) != fingerprint:
            raise ValueError("The workbook changed during analysis. Run analysis again.")
    except EXPECTED_ERRORS as error:
        status.update(
            label="Analysis failed. See the message below.", state="error", expanded=False
        )
        clear_analysis()
        st.session_state["analysis_error"] = error
        return
    finally:
        progress_reporter.reset(token)
    status.update(label="Analysis complete. Results ready.", state="complete", expanded=False)
    st.session_state["analysis_bundle"] = bundle
    st.session_state["analysis_fingerprint"] = fingerprint


def _sidebar_status(bundle: AnalysisBundle | None) -> None:
    st.divider()
    from cbsi.app.views.shared import model_label, status_indicator

    if bundle is None:
        status_indicator("Not ready", "neutral")
        st.caption("Submit a workbook or confirm a mapped import to begin.")
        return
    status_indicator("Ready", "success")
    if st.session_state["analysis_fingerprint"] is None:
        runs = st.session_state.get("stage12_analysis_runs", ())
        if runs:
            st.caption(
                "Confirmed import · analysis results and provenance are retained in this session."
            )
        else:
            st.caption("Analysis results are retained in this session.")
    else:
        st.caption(
            "Source verified · results cached by workbook path, size and modification time."
        )
    st.caption(f"Industry profile: {bundle.config.profile.display_name}")
    st.caption(f"Full-history segmentation: {model_label(bundle.current.selection.selected.model)}")
    st.caption(
        f"Historical segmentation: {model_label(bundle.historical.selection.selected.model)}"
    )
    st.caption(f"Churn model: {model_label(bundle.churn_selection.selected.model_name)}")
    st.markdown(
        f"**{bundle.metadata.customer_count:,}** customers · "
        f"**{bundle.current.selection.selected.n_clusters}** segments"
    )
    st.caption(
        f"Historical test cohort {bundle.churn_split.test.customer_count:,} · "
        f"inactivity {bundle.churn_split.test.prevalence:.1%}"
    )
    st.caption("Full-history and historical segments are benchmarked independently.")


def _readiness() -> None:
    st.title("Customer Behaviour Intelligence")
    st.write("From transaction history to explainable customer segments and retention priorities.")
    st.info("No analysis runs until you select Run analysis in the sidebar.")
    with st.container(border=True):
        st.subheader("Get your workspace ready")
        st.write(
            "1. Enter an existing transaction **.xlsx** workbook path, "
            "or use Import & preview for CSV/XLSX files."
        )
        st.write("2. Run analysis, then explore the workspace using the sidebar.")
        st.caption(
            "The sidebar defaults to the Online Retail II workbook. "
            "For other sources, use Import & preview to map columns and select a profile."
        )
        st.caption(
            "The first run compares three segmentation algorithms and three churn models. "
            "Enough transaction history and both active/inactive target classes are required. "
            "Results are cached by workbook path, size and modification time."
        )
    st.caption("Monetary values use workbook price units; no currency conversion is applied.")


def _render_page(page: str, bundle: AnalysisBundle) -> None:
    from cbsi.app.views import churn, eda, explorer, insights, overview, segmentation

    renderers = {
        "Intelligence Overview": overview.render,
        "Customer Segmentation": segmentation.render,
        "Churn Intelligence": churn.render,
        "Customer Intelligence Explorer": explorer.render,
        "Business Insights": insights.render,
        "Data Laboratory": eda.render,
    }
    renderers[page](bundle)


def _navigation() -> str:
    if st.session_state.get("page") not in PAGES:
        st.session_state["page"] = PAGES[0]
    page = st.radio("Workspace", PAGES, captions=PAGE_CAPTIONS, key="page")
    assert page is not None
    return page


def main() -> None:
    st.set_page_config(
        page_title="CustomerLens",
        page_icon=str(theme.FAVICON_PATH),
        layout="wide",
        initial_sidebar_state="expanded",
    )
    from cbsi.app.state import initialize_state, invalidate_stale_analysis
    from cbsi.app.views.shared import brand_header

    theme.apply_global_theme()
    initialize_state()
    with st.sidebar:
        brand_header()
        with st.form("dataset_form"):
            st.text_input("Workbook path (.xlsx)", key="dataset_path")
            submitted = st.form_submit_button("Run analysis", type="primary")
        page = _navigation()
    stale = invalidate_stale_analysis()
    if submitted:
        _run_analysis()
    bundle = st.session_state["analysis_bundle"]
    try:
        with st.sidebar:
            _sidebar_status(bundle)
        if stale and not submitted:
            st.warning("The workbook source changed. Previous results were cleared; run again.")
        error = st.session_state["analysis_error"]
        if error is not None:
            st.error("Analysis could not complete. Check the workbook, its data and dependencies.")
            st.exception(error)
        if page == "Import & preview":
            from cbsi.app.views.import_data import render

            render()
        elif page == "Subscription Intelligence":
            from cbsi.app.views.subscription_workspace import render

            render()
        elif bundle is None:
            _readiness()
        else:
            _render_page(page, bundle)
    except ImportError as error:
        st.error("A dashboard dependency is unavailable in this Python environment.")
        st.exception(error)


if __name__ == "__main__":
    main()
