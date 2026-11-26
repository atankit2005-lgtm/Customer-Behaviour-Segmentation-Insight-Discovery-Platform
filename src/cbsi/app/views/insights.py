from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from cbsi.app.views.shared import (
    full_history_caption,
    insight_details,
    label,
    priority_order,
    segment_name,
    show_table,
)
from cbsi.profiling import kpi_frame

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisBundle


def render(bundle: AnalysisBundle) -> None:
    st.title("Business Insights")
    st.write("Translate measured customer behavior into testable, proportionate actions.")
    full_history_caption(bundle)
    st.info(
        "These full-history strategies are descriptive recommendations, not causal findings. "
        "They do not estimate uplift, profitability or guaranteed retention outcomes."
    )
    st.caption(
        "Segments are non-noise clusters. The cluster ID is the stable identity because two "
        "clusters can share an identical descriptive label. Customer shares use assigned, "
        "non-noise customers as the denominator; DBSCAN noise is excluded and reported "
        "separately."
    )
    insights = priority_order(bundle.current.insights)
    show_table(
        insights.loc[
            :,
            [
                "cluster",
                "segment_label",
                "customer_count",
                "customer_share",
                "strategy_category",
                "priority",
                "primary_objective",
            ],
        ],
        height=280,
    )
    profiles = bundle.current.profiles.summary.set_index("cluster")
    for _, insight in insights.iterrows():
        with st.container(border=True):
            st.subheader(segment_name(insight["segment_label"], insight["cluster"]))
            st.caption(
                f"Full-history segment · {label(insight['strategy_category'])} · "
                f"{insight['priority']} priority"
            )
            insight_details(insight, profiles.loc[insight["cluster"]])
    used_kpis = tuple(
        key for values in insights["recommended_kpis"] for key in values
    )
    with st.expander("KPI definitions and measurement status"):
        st.caption(
            "Formula, numerator, denominator, window and measurement status come from the KPI "
            "registry. Future measurements are not computed in this retrospective analysis."
        )
        show_table(kpi_frame(used_kpis), height=320, limit=50)
    st.caption(
        "Recommendations, priorities, rationale and KPIs come from the existing insight engine. "
        "Historical test recommendations appear separately in Customer Explorer."
    )
