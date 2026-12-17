from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
import streamlit as st

from cbsi.app.pipeline import filter_scored_customers
from cbsi.app.views.shared import (
    behavioral_metrics,
    customer_id_text,
    historical_caption,
    insight_details,
    metrics,
    segment_name,
    show_table,
)
from cbsi.churn.analysis import DECISION_CATEGORIES
from cbsi.features.customer import NUMERIC_FEATURE_COLUMNS
from cbsi.profiling import NOISE_CLUSTER, NOISE_SEGMENT_LABEL

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisBundle

DISPLAY_COLUMNS = (
    "customer_id",
    "cluster",
    "segment_label",
    "country",
    "decision_category",
    "churn_probability",
    "actual_churn",
    "churn_prediction",
    *NUMERIC_FEATURE_COLUMNS,
    "tenure_days",
    "return_rate",
    "lifecycle_stage",
)


def _filters(bundle: AnalysisBundle) -> pd.DataFrame:
    customers = bundle.scored_customers
    with st.container(border=True):
        st.subheader("Narrow the historical cohort")
        left, middle, right = st.columns(3)
        with left:
            identities = (
                customers.loc[:, ["cluster", "segment_label"]]
                .drop_duplicates()
                .sort_values(["segment_label", "cluster"], kind="stable")
            )
            identity_clusters = {
                segment_name(row.segment_label, row.cluster): int(row.cluster)
                for row in identities.itertuples()
            }
            segment_options = list(identity_clusters)
            segments = st.multiselect(
                "Historical segments",
                segment_options,
                default=segment_options,
                key="explorer_segments",
            )
        with middle:
            country_options = sorted(customers["country"].dropna().unique().tolist())
            countries = st.multiselect(
                "Countries", country_options, default=country_options, key="explorer_countries"
            )
        with right:
            decisions = st.multiselect(
                "Decision categories",
                DECISION_CATEGORIES,
                default=list(DECISION_CATEGORIES),
                key="explorer_decision_categories",
            )
        probability = st.slider(
            "Predicted inactivity score range",
            min_value=0.0,
            max_value=1.0,
            value=(0.0, 1.0),
            step=0.01,
            format="%.2f",
            key="explorer_probability",
        )
        search = st.text_input(
            "Customer ID contains", key="explorer_search", help="Literal substring, not a regex."
        )
        st.caption(
            "Empty segment, country or category selections match no customers. "
            f"At-or-above threshold uses score ≥ {bundle.churn_decision.threshold:.3f}; "
            f"below uses score < {bundle.churn_decision.threshold:.3f}, on the "
            f"{bundle.churn_decision.score_label}. "
            f"{NOISE_SEGMENT_LABEL} is DBSCAN noise, not a business segment."
        )
    return filter_scored_customers(
        customers,
        clusters=tuple(identity_clusters[option] for option in segments),
        countries=tuple(countries),
        decision_categories=tuple(decisions),
        probability_range=(float(probability[0]), float(probability[1])),
        customer_id=search,
    )


def _customer_detail(bundle: AnalysisBundle, customer: pd.Series) -> None:
    is_noise = int(customer["cluster"]) == NOISE_CLUSTER
    st.subheader(f"Customer {customer_id_text(customer['customer_id'])}")
    st.write(
        "**Historical segment:** "
        f"{segment_name(customer['segment_label'], customer['cluster'])}"
    )
    st.caption(
        f"Country: {customer['country']} · technical historical cluster ID: "
        f"{customer['cluster']}{' (noise)' if is_noise else ''}"
    )
    metrics(
        (
            (
                f"Historical {bundle.churn_decision.score_label}",
                f"{customer['churn_probability']:.1%}",
            ),
            ("Decision category", str(customer["decision_category"])),
            ("Observed test outcome", "Inactive" if customer["actual_churn"] == 1 else "Active"),
        ),
        wrap_title="Decision category",
    )
    st.caption(
        f"Model classification: {'Inactive' if customer['churn_prediction'] == 1 else 'Active'}. "
        "Outcomes describe the historical prediction window, not today's customer status."
    )
    st.markdown("**Behavior as of the test observation cutoff**")
    behavioral_metrics(customer)
    st.caption(
        "Recency is measured relative to the observation cutoff + one day. Order counts are "
        "distinct customer–invoice pairs. All numeric features are reused from the test snapshot."
    )
    if is_noise:
        st.info(
            f"{NOISE_SEGMENT_LABEL}: DBSCAN did not place this historical test customer in a "
            "genuine segment. The customer remains in scoring and this explorer, but no "
            "segment-level profile, strategy or recommendation is inferred."
        )
        return
    profile = bundle.historical.profiles.summary.set_index("cluster").loc[customer["cluster"]]
    insight = bundle.historical.insights.set_index("cluster", drop=False).loc[customer["cluster"]]
    with st.container(border=True):
        st.subheader("Historical segment · strategy and evidence")
        insight_details(insight, profile)
        st.caption(
            "This strategy is based on historical segment behavior, not an individualized "
            "treatment effect. Actions should be tested; no causal benefit is implied."
        )


def render(bundle: AnalysisBundle) -> None:
    st.title("Customer Explorer")
    st.write("Inspect scored customers without mixing historical features with later purchases.")
    historical_caption(bundle)
    st.info(
        "Historical test customers only. Segment membership, country and behavior use the "
        "test observation cutoff. Full-history profiles include later purchases and may assign "
        "the same customer differently; their labels are not interchangeable."
    )
    filtered = _filters(bundle)
    st.subheader(f"{len(filtered):,} matching customers")
    st.caption(f"From {bundle.churn_split.test.customer_count:,} historical test customers.")
    if filtered.empty:
        st.session_state.pop("selected_customer", None)
        st.info(
            "No customers match these filters. Widen the probability range or adjust selections."
        )
        return
    bounded = filtered.sort_values("churn_probability", ascending=False, kind="stable").head(100)
    show_table(bounded.loc[:, list(DISPLAY_COLUMNS)], height=420, limit=100)
    st.caption(
        f"Showing {len(bounded):,} of {len(filtered):,} matches, highest score first. "
        "Customer selection is limited to these 100 rows; narrow the filters or search to "
        "inspect another customer. Actual/predicted churn: 0 = active, 1 = inactive."
    )
    display_ids = bounded["customer_id"].map(customer_id_text)
    choices = display_ids.tolist()
    if st.session_state.get("selected_customer") not in choices:
        st.session_state.pop("selected_customer", None)
    selected = st.selectbox("Inspect customer", choices, key="selected_customer")
    customer = bounded.loc[display_ids.eq(selected)].iloc[0]
    _customer_detail(bundle, customer)
