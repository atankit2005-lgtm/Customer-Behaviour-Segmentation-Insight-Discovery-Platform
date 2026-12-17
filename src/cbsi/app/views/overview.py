from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from cbsi.app.views.shared import (
    bar_chart,
    full_history_caption,
    historical_caption,
    industry_profile_caption,
    label,
    metrics,
    priority_order,
    scatter_chart,
    segment_name,
    segment_names,
    show_table,
)
from cbsi.churn.analysis import ABOVE_THRESHOLD_CATEGORY
from cbsi.profiling import NOISE_CLUSTER, NOISE_SEGMENT_LABEL

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisBundle


def _headline_metrics(bundle: AnalysisBundle) -> None:
    metadata = bundle.metadata
    above_threshold = bundle.decision_distribution.set_index("decision_category").loc[
        ABOVE_THRESHOLD_CATEGORY, "count"
    ]
    metrics(
        (
            ("Full history · customers", f"{metadata.customer_count:,}"),
            ("Full history · monetary value", f"{metadata.monetary_total:,.2f}"),
            ("Full history · orders", f"{metadata.invoice_count:,}"),
            (
                "Full history · non-noise segments",
                str(bundle.current.selection.selected.n_clusters),
            ),
            ("Historical test · inactivity rate", f"{bundle.churn_split.test.prevalence:.1%}"),
            (
                "Historical test · at-or-above threshold",
                f"{int(above_threshold):,}",
            ),
        )
    )
    st.caption(
        "Orders count distinct customer–invoice pairs. Inactivity is an observed historical "
        "target; the at-or-above count is a threshold rule on "
        f"{bundle.churn_decision.score_label_plural}, not a confirmed future loss."
    )


def _eligibility(bundle: AnalysisBundle) -> None:
    metadata = bundle.metadata
    quality = metadata.quality
    with st.expander("Purchase eligibility and order economics"):
        metrics(
            (
                ("Raw transaction rows", f"{metadata.raw_transaction_count:,}"),
                ("Eligible transaction rows", f"{metadata.eligible_transaction_count:,}"),
                ("Excluded transaction rows", f"{metadata.excluded_transaction_count:,}"),
                ("Raw identified customers", f"{metadata.raw_customer_count:,}"),
                ("Eligible customers", f"{metadata.customer_count:,}"),
                ("Portfolio average order value", f"{metadata.average_order_value:,.2f}"),
            )
        )
        metrics(
            (
                ("Duplicate rows", f"{quality.duplicate_rows:,}"),
                ("Missing customer IDs", f"{quality.missing_customer_rows:,}"),
                (
                    "Classified return/cancellation rows",
                    f"{quality.return_rows:,}",
                ),
                ("Usable return records", f"{quality.usable_return_rows:,}"),
                (
                    "Unusable return records",
                    f"{quality.unusable_return_rows:,}",
                ),
                ("Invalid-date rows", f"{quality.invalid_date_rows:,}"),
                ("Invalid-quantity rows", f"{quality.invalid_quantity_rows:,}"),
                ("Invalid-price rows", f"{quality.invalid_price_rows:,}"),
            )
        )
        st.caption(
            f"Total eligible quantity: {metadata.total_quantity:,.2f}. Eligibility removes "
            "duplicates, returns and cancellations, invalid purchases and missing customer "
            "identifiers. Every input row is counted once using the precedence: duplicate, "
            "missing customer, return, invalid date, invalid quantity, invalid price. "
            "Unusable return records are classified returns with an invalid date or a "
            "non-finite quantity; they are a sub-count of classified returns, not an extra "
            "excluded-row category, and are excluded from return-rate aggregation. Returns "
            "with a missing customer ID are counted under missing customer IDs instead."
        )
        st.caption(
            "Portfolio average order value = full-history monetary total ÷ distinct "
            "customer–invoice pairs. The KPI registry's average order value (per customer) "
            "is the unweighted mean of each customer's monetary ÷ order count; the two are "
            "not interchangeable."
        )


def _segment_charts(bundle: AnalysisBundle) -> None:
    summary = bundle.current.profiles.summary
    chart_summary = summary.assign(segment_display=segment_names(summary))
    left, right = st.columns(2)
    with left:
        bar_chart(chart_summary, "segment_display", "customer_count", "Full history · segment size")
    with right:
        bar_chart(
            chart_summary,
            "segment_display",
            "monetary_total",
            "Full history · monetary contribution",
        )
    st.subheader("Full history · customer share and monetary contribution")
    scatter = summary.assign(segment_display=segment_names(summary)).rename(
        columns={
            "customer_share": label("customer_share"),
            "monetary_total": label("monetary_total"),
            "customer_count": label("customer_count"),
            "segment_display": label("segment_display"),
        }
    )
    scatter_chart(
        scatter,
        x=label("customer_share"),
        y=label("monetary_total"),
        size=label("customer_count"),
        color=label("segment_display"),
    )
    profiles = bundle.current.profiles
    st.caption(
        "X: share of assigned, non-noise customers (0–1) · Y: total monetary value · bubble "
        "size: customers. The cluster ID distinguishes identically labelled segments. Labels "
        "are behavior-derived; similarly worded labels can describe separate clusters."
    )
    if profiles.noise_count:
        st.caption(
            f"{NOISE_SEGMENT_LABEL}: {profiles.noise_count:,} full-history customers "
            f"({profiles.noise_fraction:.1%}) are DBSCAN noise and excluded from these segment "
            "charts and from the segment-share denominator."
        )
    historical_caption(bundle)
    is_noise = bundle.segment_churn["cluster"].eq(NOISE_CLUSTER)
    historical = bundle.segment_churn.loc[~is_noise].assign(
        segment_display=segment_names(bundle.segment_churn.loc[~is_noise])
    )
    bar_chart(
        historical,
        "segment_display",
        "average_churn_probability",
        f"Historical test · mean {bundle.churn_decision.score_label} by historical segment",
    )
    st.caption(
        f"Chart values are mean {bundle.churn_decision.score_label_plural} over the historical "
        "cohort, not full-history membership. DBSCAN noise is excluded from normal segment bars."
    )


def _focus_panels(bundle: AnalysisBundle) -> None:
    summary = bundle.current.profiles.summary
    largest = summary.loc[summary["customer_count"].idxmax()]
    valuable = summary.loc[summary["monetary_mean"].idxmax()]
    normal_churn = bundle.segment_churn.loc[
        ~bundle.segment_churn["cluster"].eq(NOISE_CLUSTER)
    ]
    risk = normal_churn.loc[normal_churn["average_churn_probability"].idxmax()]
    left, middle, right = st.columns(3)
    with left, st.container(border=True):
        st.subheader("Largest · full history")
        st.write(segment_name(largest["segment_label"], largest["cluster"]))
        st.caption(
            f"{int(largest['customer_count']):,} customers · {largest['customer_share']:.1%} "
            "of assigned, non-noise customers"
        )
    with middle, st.container(border=True):
        st.subheader("Highest value · full history")
        st.write(segment_name(valuable["segment_label"], valuable["cluster"]))
        st.caption(f"Mean monetary value per customer: {valuable['monetary_mean']:,.2f}")
    with right, st.container(border=True):
        st.subheader("Highest predicted inactivity · historical test")
        st.write(segment_name(risk["segment_label"], risk["cluster"]))
        st.caption(
            f"Mean {bundle.churn_decision.score_label}: "
            f"{risk['average_churn_probability']:.1%}"
        )
    st.subheader("Full history · opportunities to prioritize")
    top = priority_order(bundle.current.insights).head(3)
    show_table(
        top.loc[
            :,
            [
                "cluster",
                "segment_label",
                "priority",
                "primary_objective",
                "key_opportunities",
                "recommended_actions",
                "rationale",
            ],
        ],
        height=230,
    )
    st.caption(
        "Priority is supplied by the descriptive insight engine, not an estimated treatment "
        "effect or ROI. Validate actions with measured tests before scaling."
    )


def render(bundle: AnalysisBundle) -> None:
    st.title("Executive Overview")
    st.write("Understand the customer base, value concentration and historical retention signals.")
    full_history_caption(bundle)
    industry_profile_caption(bundle)
    _headline_metrics(bundle)
    _eligibility(bundle)
    _segment_charts(bundle)
    _focus_panels(bundle)
