from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
import streamlit as st

from cbsi.app.views.shared import (
    bar_chart,
    histogram,
    historical_caption,
    horizontal_bar_chart,
    label,
    metrics,
    model_label,
    segment_count_labels,
    selection_details,
    show_table,
)
from cbsi.churn.analysis import (
    ABOVE_THRESHOLD_CATEGORY,
    BELOW_THRESHOLD_CATEGORY,
    DECISION_CATEGORIES,
)
from cbsi.churn.dataset import TARGET_CAVEAT, TARGET_DEFINITION
from cbsi.profiling import NOISE_CLUSTER, NOISE_SEGMENT_LABEL

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisBundle


def diagnostics_heading(calibrated: bool) -> str:
    if calibrated:
        return "Probability diagnostics · Brier score and reliability"
    return "Uncalibrated score diagnostics · Brier score and reliability"


def reliability_labels(calibrated: bool) -> dict[str, str]:
    if calibrated:
        return {"mean_predicted_probability": "Mean predicted probability"}
    return {"mean_predicted_probability": "Mean predicted score"}


def _temporal_design(bundle: AnalysisBundle) -> None:
    st.subheader("A chronological, historical validation design")
    historical_caption(bundle)
    st.write(
        f"Target: no qualifying purchase in the next {bundle.config.prediction_window_days} days. "
        "This is an inactivity proxy, not evidence that a customer has permanently left."
    )
    st.caption(TARGET_DEFINITION)
    st.caption(TARGET_CAVEAT)
    show_table(bundle.temporal_summary, height=180)
    st.caption(
        "Features use purchases at or before each observation cutoff. Training labels finish "
        "before validation features; validation labels finish before test features. The base "
        "estimator is fitted on the training snapshot only, the calibrator and operating "
        "threshold use validation only, and the test snapshot is scored once without refitting."
    )
    st.markdown("**Customer overlap between snapshots**")
    show_table(bundle.customer_overlap, height=150)
    st.caption(
        "Snapshots are built independently, so customers can appear in more than one cohort. "
        "Overlap is reported, never deduplicated or reweighted; repeated observations are not "
        "independent. Each snapshot's labels still respect its own cutoff."
    )
    with st.expander("Interpretation and limitations"):
        st.write(
            "This is a retrospective holdout, not live future scoring. New customers after the "
            "test cutoff are not in this cohort. Seasonality, incomplete purchase visibility and "
            "changing behavior can affect results. Decision categories are threshold rules, not "
            "confirmed future losses or proof of responsiveness to an offer."
        )


def _calibration(bundle: AnalysisBundle) -> None:
    decision = bundle.churn_decision
    st.subheader("Calibration and operating threshold")
    metrics(
        (
            ("Calibration status", decision.status),
            ("Score status", decision.score_label.capitalize()),
            ("Operating threshold", f"{decision.threshold:.3f}"),
            ("Calibration validation rows", f"{decision.calibrator.sample_count:,}"),
        ),
        wrap_title="Score status",
    )
    if decision.calibrated:
        st.caption(
            "A Platt (sigmoid) calibrator was fitted on validation scores and labels only. "
            "The base estimator was frozen before calibration, so it was not refitted, and its "
            "parameters are exactly those learned on the training snapshot. Test labels were "
            "never used to fit the calibrator or choose the threshold."
        )
    else:
        st.warning(
            f"Probabilities are not calibrated. {decision.reason or 'Validation was unsuitable.'} "
            "Raw model scores are shown as uncalibrated scores, not calibrated probabilities."
        )
    st.caption(decision.threshold_policy)
    st.markdown("**Validation metrics at the selected threshold**")
    validation = decision.validation_metrics
    metrics(
        (
            ("ROC-AUC", f"{validation.roc_auc:.3f}"),
            ("PR-AUC (average precision)", f"{validation.pr_auc:.3f}"),
            ("Inactive prevalence · PR baseline", f"{validation.positive_prevalence:.1%}"),
            ("Precision · inactive class", f"{validation.precision:.3f}"),
            ("Recall · inactive class", f"{validation.recall:.3f}"),
            ("F1 · inactive class", f"{validation.f1:.3f}"),
        )
    )
    st.caption(
        "PR-AUC has no skill above the inactive prevalence shown beside it; a higher PR-AUC "
        "means better ranking than a constant-prevalence forecast. F1 is a balanced error "
        "trade-off, not a monetary cost model."
    )
    st.caption(
        "These validation metrics are in-sample: the same snapshot selected the model, fitted "
        "the calibrator and chose the threshold. They are fit diagnostics, not independent "
        "holdout results; the untouched test snapshot provides the independent retrospective "
        "evaluation."
    )


def _diagnostics(bundle: AnalysisBundle) -> None:
    decision = bundle.churn_decision
    calibrated = decision.calibrated
    labels = reliability_labels(calibrated)
    st.subheader(diagnostics_heading(calibrated))
    st.caption(
        "Validation diagnostics are in-sample: this snapshot is used for model selection, "
        "calibration fitting, and threshold selection. Treat validation Brier and reliability "
        "results as fit diagnostics, not independent evidence. The untouched test snapshot "
        "provides the independent retrospective evaluation."
    )
    validation = decision.validation_diagnostics
    test = decision.test_diagnostics
    metrics(
        (
            ("Validation Brier", f"{validation.brier_score:.4f}"),
            ("Validation prevalence baseline", f"{validation.prevalence_baseline_brier:.4f}"),
            ("Test Brier", f"{test.brier_score:.4f}"),
            ("Test prevalence baseline", f"{test.prevalence_baseline_brier:.4f}"),
        )
    )
    st.caption(
        f"Brier is the mean squared difference between score and outcome; lower is better. The "
        f"prevalence baseline is p(1−p), the Brier of always predicting the observed positive "
        f"rate. Both tables use {test.reliability_bin_count} equal-width bins. Empty bins show "
        "'Not available' rather than a divided-by-zero value. A Brier score below its baseline "
        "means the scores carry signal; it does not by itself prove calibration."
    )
    st.markdown("**Reliability · validation**")
    show_table(validation.reliability, height=220, labels=labels)
    st.markdown("**Reliability · test**")
    show_table(test.reliability, height=220, labels=labels)
    if calibrated:
        st.caption(
            "Observed positive fraction is the churn rate among customers in that bin; mean "
            "predicted probability is the average score there. Counts are preserved for every bin."
        )
    else:
        st.caption(
            "Observed positive fraction is the churn rate among customers in that bin; mean "
            "predicted score is the average uncalibrated score there. Counts are preserved for "
            "every bin."
        )


def _model_validation(bundle: AnalysisBundle) -> None:
    selection = bundle.churn_selection
    st.subheader(f"Selected churn model · {model_label(selection.selected.model_name)}")
    for reason in selection.rationale:
        st.write(reason)
    st.markdown("**Validation comparison · all three models**")
    show_table(selection.comparison, height=200)
    st.caption(
        "Model ranking uses the comparison table's 0.50 column only for the F1 tie-breaker. The "
        "operating threshold shown above is selected separately on validation and frozen before "
        "the test snapshot is scored."
    )
    test = bundle.test_metrics
    st.subheader("Final historical test performance")
    metrics(
        (
            ("ROC-AUC", f"{test.roc_auc:.3f}"),
            ("PR-AUC (average precision)", f"{test.pr_auc:.3f}"),
            ("Inactive prevalence · PR baseline", f"{test.positive_prevalence:.1%}"),
            ("Precision · inactive class", f"{test.precision:.3f}"),
            ("Recall · inactive class", f"{test.recall:.3f}"),
            ("F1 · inactive class", f"{test.f1:.3f}"),
        )
    )
    st.subheader("Confusion matrix · historical test")
    matrix = pd.DataFrame(
        test.confusion_matrix,
        index=["Actual 0 · active", "Actual 1 · inactive"],
        columns=["Predicted 0 · active", "Predicted 1 · inactive"],
    )
    st.dataframe(matrix, width="stretch")
    st.caption(
        "Rows = observed outcomes; columns = model predictions at the frozen operating "
        "threshold. Class 0 means a qualifying purchase in the prediction window; class 1 means "
        "no qualifying purchase."
    )


def feature_importance_display(importance: pd.DataFrame) -> pd.DataFrame:
    return importance.assign(
        feature=importance["feature"].map(label),
        direction=importance["direction"].map(label),
    ).rename(
        columns={
            "feature": label("feature"),
            "importance": label("importance"),
            "direction": label("direction"),
        }
    )


def _feature_importance(bundle: AnalysisBundle) -> None:
    st.subheader("Model feature importance")
    display = feature_importance_display(bundle.feature_importance)
    horizontal_bar_chart(
        display,
        label("feature"),
        label("importance"),
        color=label("direction"),
    )
    show_table(display, height=340)
    st.caption(
        "Logistic regression shows absolute standardized coefficients with an "
        "increases-inactivity-risk or decreases-inactivity-risk direction. Tree models show "
        "native unsigned importance; 'direction not available' means direction cannot be "
        "inferred. These associations are model-specific, not causal drivers or estimates of "
        "the effect of changing customer behavior."
    )


def _decision_distribution(bundle: AnalysisBundle) -> None:
    decision = bundle.churn_decision
    st.subheader("Historical test · decision categories")
    distribution = bundle.decision_distribution.set_index("decision_category")
    ranges = {
        ABOVE_THRESHOLD_CATEGORY: f"score ≥ {decision.threshold:.3f}",
        BELOW_THRESHOLD_CATEGORY: f"score < {decision.threshold:.3f}",
    }
    columns = st.columns(len(DECISION_CATEGORIES))
    for column, category in zip(columns, DECISION_CATEGORIES, strict=True):
        with column, st.container(border=True):
            st.metric(f"{category}", f"{int(distribution.loc[category, 'count']):,}")
            st.caption(
                f"{distribution.loc[category, 'share']:.1%} of test cohort · {ranges[category]}"
            )
    histogram(
        bundle.predictions["churn_probability"],
        f"Historical test · {decision.score_label}",
        probability=True,
    )
    st.caption(
        "The two categories are derived from the single validation-selected threshold that also "
        "produces the binary prediction; neither is a separate band with its own cutoff."
    )


def _historical_segments(bundle: AnalysisBundle) -> None:
    historical_caption(bundle)
    is_noise = bundle.segment_churn["cluster"].eq(NOISE_CLUSTER)
    normal = bundle.segment_churn.loc[~is_noise]
    noise = bundle.segment_churn.loc[is_noise]
    chart = normal.assign(segment_display=segment_count_labels(normal))
    bar_chart(
        chart,
        "segment_display",
        "churn_rate",
        "Historical segments · observed inactivity rate",
    )
    st.caption(
        "Rates are observed proportions plotted on an auto-scaled axis; each bar label "
        "includes its customer count (n). Observed inactivity is distinct from predicted risk."
    )
    show_table(normal, height=330)
    if not noise.empty:
        row = noise.iloc[0]
        st.info(
            f"{NOISE_SEGMENT_LABEL} (cluster {int(row['cluster'])}): "
            f"{int(row['customer_count']):,} of "
            f"{bundle.segment_churn['customer_count'].sum():,} scored customers "
            f"({row['customer_count'] / bundle.segment_churn['customer_count'].sum():.1%}). "
            "DBSCAN noise is retained in scored customer records but excluded from normal "
            "segment summaries, names and recommendations."
        )
    st.caption(
        "Normal segment rows exclude DBSCAN noise; the noise count above reconciles with the "
        f"full scored cohort. Cluster ID is the stable identity, so identically labelled "
        f"segments remain separate. Segment means use the {decision_label(bundle)} and are "
        "descriptive."
    )
    with st.expander("Historical segmentation model, benchmark and rationale"):
        st.write(
            "This segmentation is benchmarked independently using exactly the nine numerical "
            "features of the test snapshot. No post-cutoff purchasing informs membership. "
            "Country is joined from historical observations. Do not equate these labels or "
            "cluster identifiers with the full-history segmentation."
        )
        selection_details(bundle.historical.selection, key="historical_candidate_algorithms")


def decision_label(bundle: AnalysisBundle) -> str:
    return bundle.churn_decision.score_label_plural


def render(bundle: AnalysisBundle) -> None:
    st.title("Churn Analysis")
    st.write(
        "Evaluate a historical inactivity signal, its calibration, decision policy and "
        "cohort-level quality."
    )
    _temporal_design(bundle)
    _calibration(bundle)
    _diagnostics(bundle)
    _model_validation(bundle)
    _feature_importance(bundle)
    _decision_distribution(bundle)
    _historical_segments(bundle)
