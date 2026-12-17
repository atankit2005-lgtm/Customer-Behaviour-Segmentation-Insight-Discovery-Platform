from __future__ import annotations

import io
from typing import TYPE_CHECKING

import pandas as pd
import streamlit as st

from cbsi.app.views.shared import (
    full_history_caption,
    histogram,
    horizontal_bar_chart,
    label,
    model_label,
    segment_names,
    selection_details,
    show_table,
)
from cbsi.clustering.stability import (
    build_stability_report,
    evaluate_selection_stability,
)
from cbsi.features.customer import CUSTOMER_FEATURE_COLUMNS, NUMERIC_FEATURE_COLUMNS

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisBundle
    from cbsi.clustering.stability import ClusterStabilityResult

STABILITY_DISPLAY_COLUMNS = (
    "model",
    "parameters",
    "n_clusters",
    "silhouette_score",
    "coverage_fraction",
    "noise_fraction",
    "stability_successful",
    "stability_failed",
    "stability_ari_mean",
    "stability_ari_std",
    "stability_ari_median",
    "stability_ari_lower",
    "stability_non_noise_ari_mean",
    "stability_non_noise_available",
    "stability_non_noise_available_repetitions",
    "stability_non_noise_unavailable_repetitions",
    "stability_non_noise_reason",
    "stability_noise_fraction_mean",
    "stability_coverage_mean",
    "stability_runtime_seconds",
)


def _render_heatmap_png(values: pd.DataFrame, statistic: str) -> bytes:
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(
        figsize=(max(7, len(values.columns) * 1.8), max(3.5, len(values) * 0.7))
    )
    try:
        image = axis.imshow(values.to_numpy(dtype=float), cmap="Blues", aspect="auto")
        axis.set_xticks(range(len(values.columns)), values.columns, rotation=25, ha="right")
        axis.set_yticks(range(len(values)), values.index)
        midpoint = (values.to_numpy().max() + values.to_numpy().min()) / 2
        for row in range(len(values)):
            for column in range(len(values.columns)):
                value = values.iloc[row, column]
                axis.text(
                    column,
                    row,
                    f"{value:,.2f}",
                    ha="center",
                    va="center",
                    color="white" if value > midpoint else "#172554",
                    fontsize=9,
                )
        figure.colorbar(image, ax=axis, shrink=0.75, label=statistic)
        figure.tight_layout()
        buffer = io.BytesIO()
        # Match st.pyplot's defaults so the rendered image is byte-identical.
        figure.savefig(buffer, bbox_inches="tight", dpi=200, format="png")
        return buffer.getvalue()
    finally:
        plt.close(figure)


@st.cache_data(show_spinner=False, max_entries=16)
def _heatmap_png(values: pd.DataFrame, statistic: str) -> bytes:
    """Render one heatmap once; identical inputs reuse the cached PNG bytes."""
    return _render_heatmap_png(values, statistic)


def _heatmap(values: pd.DataFrame, statistic: str) -> None:
    st.subheader(f"Behavioral heatmap · {statistic}")
    st.image(_heatmap_png(values, statistic), width="stretch", output_format="PNG")


def _behavior_comparison(bundle: AnalysisBundle) -> None:
    st.subheader("Compare measured segment behavior")
    statistic = st.radio(
        "Statistic", ("Index", "Mean", "Median"), horizontal=True, key="segment_statistic"
    )
    features = st.multiselect(
        "Features to compare",
        NUMERIC_FEATURE_COLUMNS,
        default=["recency_days", "frequency", "monetary"],
        format_func=label,
        key="segment_comparison_features",
    )
    if not features:
        st.info("Select at least one numeric feature to compare segments.")
        return
    suffix = statistic.lower()
    summary = bundle.current.profiles.summary
    comparison = summary.loc[
        :,
        [
            "cluster",
            "segment_label",
            *[f"{item}_{suffix}" for item in features],
        ],
    ]
    values = (
        comparison.assign(segment_display=segment_names(summary))
        .set_index("segment_display")
        .loc[:, [f"{item}_{suffix}" for item in features]]
        .rename(columns={f"{feature}_{suffix}": label(feature) for feature in features})
    )
    show_table(comparison, height=300)
    chart = values.reset_index().melt(
        id_vars="segment_display", var_name="Feature", value_name="Value"
    )
    chart = chart.rename(columns={"segment_display": label("segment_display")})
    horizontal_bar_chart(
        chart,
        label("segment_display"),
        "Value",
        color="Feature",
        stack=False,
    )
    _heatmap(values, statistic)
    if statistic == "Index":
        st.caption(
            "Index = segment mean / overall customer mean. 1.00 is the population baseline; "
            "recency below 1 means more recent purchasing, not weaker engagement."
        )
    else:
        st.caption(
            "Means and medians retain each feature's units. Color and bar magnitudes across "
            "different units are not directly comparable; use Index for relative comparisons."
        )


def _stability_section(bundle: AnalysisBundle) -> None:
    st.subheader("Clustering stability · empirical resampling")
    config = bundle.config.stability
    st.caption(
        f"Configuration: {config.n_repetitions} repetitions · "
        f"{config.sample_fraction:.0%} subsample without replacement · "
        f"random seed {config.random_state} · lower bound at the "
        f"{config.lower_percentile:g}th percentile. One eligible configuration per algorithm is "
        "refitted on every subsample, including log1p and StandardScaler fitted inside that "
        "subsample. Labels are aligned by customer ID and compared with the unchanged full-data "
        "reference using the Adjusted Rand Index (ARI). ARI is label-ID invariant: 1 means an "
        "identical partition grouping and about 0 means chance agreement. A high silhouette "
        "score alone does not establish a stable solution. For DBSCAN, the noise percentage is "
        "the noise customers divided by the total customers in that resample, and non-noise "
        "coverage is the customers assigned to a non-noise cluster divided by the total "
        "customers in that resample."
    )
    key = (st.session_state.get("analysis_fingerprint"), config)
    if st.button("Run stability analysis", key="run_stability"):
        if st.session_state.get("stability_key") != key:
            with st.spinner("Refitting clustering preprocessing and models on subsamples…"):
                computed: tuple[ClusterStabilityResult, ...] = evaluate_selection_stability(
                    bundle.current.profiles.customers.loc[:, list(CUSTOMER_FEATURE_COLUMNS)],
                    bundle.current.selection,
                    config,
                )
            st.session_state["stability_results"] = computed
            st.session_state["stability_key"] = key
    results: tuple[ClusterStabilityResult, ...] | None = st.session_state.get(
        "stability_results"
    )
    if results is None or st.session_state.get("stability_key") != key:
        st.info(
            "Stability analysis has not been run for this analysis. Select Run stability "
            "analysis to refit the representative configurations on repeated subsamples."
        )
        return

    report = build_stability_report(bundle.current.selection, results)
    show_table(report.loc[:, list(STABILITY_DISPLAY_COLUMNS)], height=260)
    for result in results:
        if result.failed_repetitions:
            st.warning(
                f"{model_label(result.model)}: {result.failed_repetitions} of "
                f"{result.repetitions_requested} repetitions failed. First reason: "
                f"{result.failure_reasons[0]}"
            )
        if result.model == "dbscan":
            noise = result.noise_fraction.mean if result.noise_fraction else float("nan")
            coverage = result.coverage.mean if result.coverage else float("nan")
            available = result.non_noise_available_repetitions
            unavailable = result.non_noise_unavailable_repetitions
            if available is None or unavailable is None:
                conditional = "Conditional non-noise ARI counts are not available for this run."
            else:
                conditional = (
                    f"Conditional non-noise ARI available in {available} of "
                    f"{result.successful_repetitions} successful repetitions "
                    f"({unavailable} unavailable)."
                )
            st.caption(
                f"DBSCAN noise context · mean noise {noise:.1%} of each resample's customers · "
                f"mean non-noise coverage {coverage:.1%} of each resample. {conditional} "
                "Overall ARI includes noise assignments; conditional non-noise ARI uses only "
                "customers assigned to non-noise clusters in both the reference and the resample."
            )
        if result.non_noise_reason:
            st.caption(
                f"{model_label(result.model)} conditional non-noise ARI: "
                f"{result.non_noise_reason}"
            )
    st.caption(
        "Stability results are empirical estimates under this resampling configuration, not "
        "guarantees about future data. Noise coverage describes how many customers receive a "
        "normal segment assignment; fewer noise points do not automatically mean a better model."
    )


def render(bundle: AnalysisBundle) -> None:
    st.title("Customer Segmentation")
    st.write("Explainable full-history profiles, backed by multi-algorithm validation.")
    full_history_caption(bundle)
    selection_details(bundle.current.selection, key="current_candidate_algorithms")
    _stability_section(bundle)
    profiles = bundle.current.profiles
    st.subheader("Full segment summary")
    st.caption(
        "All numeric means, medians and relative indices are included. Characteristics are "
        "rendered as readable text. Cluster IDs are the stable segment identity; descriptive "
        "labels are not unique. Customer share uses assigned, non-noise customers as the "
        "denominator, so it excludes DBSCAN noise."
    )
    show_table(profiles.summary, height=450)
    if profiles.noise_count:
        st.info(
            f"Noise / Unassigned: {profiles.noise_count:,} customers "
            f"({profiles.noise_fraction:.1%} of {profiles.total_customers:,}). DBSCAN noise "
            "keeps its -1 customer-level assignment and remains in the Customer Explorer, but "
            "it is excluded from segment profiles, labels, insights and normal segment summaries."
        )
    _behavior_comparison(bundle)
    feature = st.selectbox(
        "Customer behavior distribution",
        NUMERIC_FEATURE_COLUMNS,
        format_func=label,
        key="segmentation_histogram_feature",
    )
    histogram(profiles.customers[feature], f"Full history · {label(feature)}")
    st.caption(
        "All eligible full-history customers, including any noise/unassigned records; raw "
        "units, including distribution tails."
    )
