from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
import streamlit as st

from cbsi.app.views.shared import ACCENT, label, metrics, show_table
from cbsi.eda import HISTOGRAM_KEYS, top_countries, top_products

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisBundle

HISTOGRAM_TITLES = {
    "recency_days": "Recency (days)",
    "frequency": "Orders per customer",
    "monetary": "Monetary value per customer",
    "tenure_days": "Tenure (days)",
    "return_rate": "Return rate (0–1)",
    "purchase_value": "Purchase line value (workbook units)",
}


def _date_text(value: pd.Timestamp) -> str:
    return value.strftime("%d %b %Y") if pd.notna(value) else "not available"


def _chart(
    frame: pd.DataFrame,
    *,
    x: str,
    y: str,
    title: str,
    caption: str,
    horizontal: bool = False,
    x_label: str | None = None,
    y_label: str | None = None,
) -> None:
    st.subheader(title)
    if frame.empty:
        st.info("No observations are available for this chart.")
        return
    x_axis = x_label or x
    y_axis = y_label or y
    chart = frame
    if x_axis != x or y_axis != y:
        chart = frame.rename(columns={x: x_axis, y: y_axis})
    st.bar_chart(chart, x=x_axis, y=y_axis, color=ACCENT, horizontal=horizontal)
    st.caption(caption)


def return_rate_summary(
    return_breakdown: pd.DataFrame,
    purchase_return: pd.DataFrame,
) -> dict[str, float]:
    """Report the customer-equal mean and the quantity-weighted portfolio ratio separately."""
    counts = return_breakdown["customer_count"].astype(float)
    rates = return_breakdown["return_rate_mean"].astype(float)
    total_customers = float(counts.sum())
    mean_customer = (
        float((rates * counts).sum(skipna=True) / total_customers)
        if total_customers > 0
        else 0.0
    )
    units = purchase_return.set_index("scope")["units"].astype(float)
    purchased_units = float(units.get("Eligible purchases", 0.0))
    returned_units = float(units.get("Usable returns", 0.0))
    portfolio = returned_units / purchased_units if purchased_units > 0 else 0.0
    return {
        "mean_customer_return_rate": mean_customer,
        "portfolio_return_rate": portfolio,
    }


def _dataset_overview(bundle: AnalysisBundle) -> None:
    overview = bundle.eda.overview
    st.subheader("Dataset scope")
    metrics(
        (
            ("Raw transaction rows", f"{overview.row_count:,}"),
            ("Canonical columns", str(overview.column_count)),
            ("Identified customers", f"{overview.customer_count:,}"),
            ("Distinct invoices", f"{overview.invoice_count:,}"),
            ("Distinct stock codes", f"{overview.stock_code_count:,}"),
            ("Countries", f"{overview.country_count:,}"),
        )
    )
    st.caption(
        f"Invoice dates in the raw input span {_date_text(overview.first_invoice_date)} to "
        f"{_date_text(overview.last_invoice_date)}. "
        f"{overview.anonymous_row_count:,} rows do not carry a customer identifier."
    )
    st.markdown("**Sheet coverage**")
    show_table(overview.sheet_summary, height=140)
    st.markdown("**Column missingness**")
    show_table(overview.column_summary, height=330)
    st.caption(
        "Counts describe the unmodified input rows and include returns, cancellations and "
        "anonymous rows. Later sections use the eligible-purchase scope, whose row count is "
        "lower; raw and eligible counts are not interchangeable."
    )


def _data_quality(bundle: AnalysisBundle) -> None:
    quality = bundle.metadata.quality
    st.subheader("Row-level eligibility")
    metrics(
        (
            ("Input rows", f"{quality.input_rows:,}"),
            ("Eligible purchase rows", f"{quality.eligible_purchase_rows:,}"),
            ("Excluded rows", f"{quality.excluded_rows:,}"),
            ("Duplicate rows", f"{quality.duplicate_rows:,}"),
            ("Missing customer IDs", f"{quality.missing_customer_rows:,}"),
            ("Classified return rows", f"{quality.return_rows:,}"),
        )
    )
    show_table(bundle.eda.quality_breakdown, height=340)
    st.caption(
        "Top-level categories are mutually exclusive and sum to the input rows using the "
        "precedence: duplicate, missing customer, return/cancellation, invalid date, invalid "
        "quantity, invalid price, eligible purchase. Counts follow that hierarchy after exact-"
        "duplicate removal, so a raw missing-customer count can exceed the classified value. "
        "Usable and unusable return records are nested sub-counts of classified returns, not "
        "additional excluded-row categories."
    )
    st.markdown("**Supplementary checks**")
    show_table(bundle.eda.quality_checks, height=280)
    st.caption(
        "Exploration reports the source data as-is. It does not delete, impute, deduplicate "
        "or otherwise rewrite the raw workbook."
    )


def _transaction_trends(bundle: AnalysisBundle) -> None:
    flows = bundle.eda.purchase_return
    purchases = flows.loc[flows["scope"].eq("Eligible purchases")].iloc[0]
    returns = flows.loc[flows["scope"].eq("Usable returns")].iloc[0]
    st.subheader("Purchase and return flows")
    metrics(
        (
            ("Eligible purchase value", f"{purchases['value']:,.2f}"),
            ("Eligible purchase rows", f"{int(purchases['rows']):,}"),
            ("Distinct purchase invoices", f"{int(purchases['invoices']):,}"),
            ("Portfolio average order value", f"{bundle.metadata.average_order_value:,.2f}"),
            ("Usable return rows", f"{int(returns['rows']):,}"),
            ("Returned units", f"{returns['units']:,.2f}"),
        )
    )
    show_table(flows, height=150)
    st.caption(
        "Purchases and returns are separate scopes. Returned units and returned value are "
        "reported as merchandise quantities at workbook price, not as negative revenue. "
        "Portfolio average order value divides eligible purchase value by distinct purchase "
        "invoices; the KPI registry reports a different per-customer mean. Monetary values "
        "are in workbook price units with no currency conversion."
    )

    monthly = bundle.eda.monthly_activity
    st.subheader("Monthly activity")
    show_table(monthly, height=280)
    _chart(
        monthly,
        x="month",
        y="revenue",
        title="Monthly eligible purchase revenue",
        caption="Workbook price units. Months are calendar months from invoice dates.",
        x_label="Invoice month",
        y_label="Revenue (workbook units)",
    )
    _chart(
        monthly,
        x="month",
        y="orders",
        title="Monthly distinct purchase invoices",
        caption="Each invoice counts once per month; returns are not included as orders.",
        x_label="Invoice month",
        y_label="Order count",
    )
    _chart(
        bundle.eda.histograms["purchase_value"],
        x="bin_label",
        y="count",
        title="Purchase line value distribution",
        caption=(
            "Equal-width bins over eligible purchase rows (quantity × unit price). "
            "All finite rows are retained."
        ),
        x_label="Purchase line value range",
        y_label="Purchase line count",
    )


def _customer_behaviour(bundle: AnalysisBundle) -> None:
    repeat = bundle.eda.repeat_breakdown
    one_time = int(
        repeat.loc[repeat["customer_type"].eq("One-time customers"), "customer_count"].sum()
    )
    repeat_count = int(
        repeat.loc[repeat["customer_type"].eq("Repeat customers"), "customer_count"].sum()
    )
    lifecycle = bundle.eda.lifecycle_breakdown
    largest = lifecycle.loc[lifecycle["customer_count"].idxmax()]
    return_status = bundle.eda.return_breakdown
    returned_customers = int(
        return_status.loc[
            return_status["return_status"].eq("Returned units > 0"), "customer_count"
        ].sum()
    )
    rates = return_rate_summary(return_status, bundle.eda.purchase_return)
    st.subheader("Repeat purchasing and lifecycle")
    metrics(
        (
            ("Eligible customers", f"{bundle.metadata.customer_count:,}"),
            ("One-time customers", f"{one_time:,}"),
            ("Repeat customers", f"{repeat_count:,}"),
            ("Largest lifecycle stage", str(largest["lifecycle_stage"])),
            ("Customers with returned units", f"{returned_customers:,}"),
            ("Mean customer return rate", f"{rates['mean_customer_return_rate']:.2%}"),
            ("Portfolio return rate", f"{rates['portfolio_return_rate']:.2%}"),
        )
    )
    st.markdown("**Repeat status**")
    show_table(repeat, height=140)
    st.caption(
        "One-time means exactly one distinct eligible customer–invoice pair; repeat means more "
        "than one. Anonymous raw rows are excluded before customer-level analysis."
    )
    st.markdown("**Lifecycle mix**")
    show_table(lifecycle, height=200)
    _chart(
        lifecycle,
        x="lifecycle_stage",
        y="customer_count",
        title="Customers by lifecycle stage",
        caption=(
            "New: tenure ≤ 90 days. Otherwise Active: recency ≤ 90 days; Lapsing: recency ≤ 180 "
            "days; Dormant: later. Recency and tenure are calendar-day counts from full-history "
            "purchases."
        ),
        x_label="Lifecycle stage",
        y_label="Customer count",
    )
    st.markdown("**Return-rate status**")
    show_table(bundle.eda.return_breakdown, height=140)
    st.caption(
        "Mean customer return rate is the arithmetic mean of each eligible customer's return "
        "rate, so every customer contributes equally. Portfolio return rate is total returned "
        "units ÷ total purchased units across the same eligible purchases; it is "
        "quantity-weighted and is not the same statistic. The per-customer rate is returned "
        "units divided by purchased units, capped at 1.0, and only usable return records with a "
        "customer ID, valid date and finite quantity count."
    )


def _geographic_analysis(bundle: AnalysisBundle) -> None:
    st.subheader("Countries by eligible purchase revenue")
    summary = bundle.eda.country_summary
    if summary.empty:
        st.info("No country values are available for eligible purchases.")
        return
    top = top_countries(summary)
    show_table(
        top.loc[
            :,
            [
                "country",
                "customers",
                "orders",
                "units",
                "revenue",
                "revenue_share",
                "average_order_value",
                "revenue_rank",
            ],
        ],
        height=330,
    )
    chart = top.loc[:, ["country", "revenue"]].rename(
        columns={"country": "Country", "revenue": "Revenue (workbook units)"}
    )
    st.subheader("Top countries · revenue")
    st.bar_chart(
        chart,
        x="Country",
        y="Revenue (workbook units)",
        color=ACCENT,
        horizontal=True,
    )
    st.caption(
        "Ranking uses transaction-level country values from eligible purchases. Revenue is in "
        "workbook price units; countries are not currency-adjusted or reallocated. Customer "
        "counts are distinct within each country and can overlap across countries, so do not "
        "add them into a single total."
    )


def _product_analysis(bundle: AnalysisBundle) -> None:
    st.subheader("Top stock codes by revenue")
    summary = bundle.eda.product_summary
    if summary.empty:
        st.info("No product values are available for eligible purchases.")
        return
    by_revenue = top_products(summary, limit=10)
    show_table(
        by_revenue.loc[
            :,
            [
                "stock_code",
                "description",
                "customers",
                "units",
                "revenue",
                "revenue_share",
                "rank_by_revenue",
            ],
        ],
        height=280,
    )
    chart = by_revenue.loc[:, ["stock_code", "revenue"]].rename(
        columns={"stock_code": "Stock code", "revenue": "Revenue (workbook units)"}
    )
    # Stock codes mix integers and strings such as "85123A"; stringify the category so
    # Arrow serializes cleanly instead of retrying a failed conversion on every render.
    chart["Stock code"] = chart["Stock code"].map(
        lambda value: value if isinstance(value, str) or pd.isna(value) else str(value)
    )
    st.bar_chart(
        chart,
        x="Stock code",
        y="Revenue (workbook units)",
        color=ACCENT,
        horizontal=True,
    )
    st.caption(
        "Revenue is quantity × workbook unit price for eligible purchases. Descriptions use the "
        "most frequent non-missing description per stock code. The ranking includes every "
        "eligible purchase stock code, including non-merchandise/service codes where present "
        "(for example M/Manual, POST/POSTAGE, DOT and BANK CHARGES); rows are not removed or "
        "reclassified. Product counts here use the eligible-purchase scope, so they can differ "
        "from raw distinct stock codes."
    )

    st.subheader("Top products by units")
    by_units = summary.loc[summary["rank_by_units"].le(10)].sort_values(
        "rank_by_units", kind="stable"
    )
    show_table(
        by_units.loc[
            :,
            ["stock_code", "description", "units", "revenue", "rank_by_units"],
        ],
        height=280,
    )
    st.caption("Units sum eligible purchased quantities; return units are reported separately.")

    st.subheader("Concentration")
    show_table(bundle.eda.product_concentration, height=330)
    st.caption(
        "Concentration restates ranked revenue and unit shares. It does not imply product "
        "quality, profitability or causal demand."
    )

    st.subheader("Stock-code formats")
    show_table(bundle.eda.stock_code_formats, height=250)
    st.caption(
        "Formats are structural character classes (digits, letters, punctuation, whitespace), "
        "not merchandise categories. No product taxonomy is inferred from stock codes."
    )


def _statistical_distributions(bundle: AnalysisBundle) -> None:
    st.subheader("Descriptive statistics · customer behavior")
    stats = bundle.eda.customer_stats.assign(
        feature=lambda frame: frame["feature"].map(label)
    )
    show_table(stats, height=440)
    st.caption(
        "Count, mean, median, standard deviation, quartiles and 1.5-IQR fences. Skewed features "
        "are described with median and quartiles; outlier counts are reported, never removed."
    )
    st.subheader("Distributions")
    for key in HISTOGRAM_KEYS:
        frame = bundle.eda.histograms[key]
        purchase_lines = key == "purchase_value"
        _chart(
            frame,
            x="bin_label",
            y="count",
            title=HISTOGRAM_TITLES[key],
            caption="Equal-width bins over finite customer-level or purchase-level values.",
            x_label=(
                "Purchase line value range" if purchase_lines else "Customer feature range"
            ),
            y_label=("Purchase line count" if purchase_lines else "Customer count"),
        )


def _key_observations(bundle: AnalysisBundle) -> None:
    st.subheader("Deterministic observations from this dataset")
    show_table(bundle.eda.observations, height=460)
    st.caption(
        "Each observation restates a measured value from the current dataset; values do not "
        "imply causality or expected outcomes. Results are specific to this workbook."
    )


def render(bundle: AnalysisBundle) -> None:
    st.title("Exploratory Data Analysis")
    st.write(
        "Inspect dataset structure, quality, behavior, geography, products and distributions "
        "before interpreting segments or retention risk."
    )
    st.caption(
        "All aggregates are computed once from the same cached dataset as the other pages. "
        "EDA reports the source data; it does not modify or replace it."
    )
    _dataset_overview(bundle)
    _data_quality(bundle)
    _transaction_trends(bundle)
    _customer_behaviour(bundle)
    _geographic_analysis(bundle)
    _product_analysis(bundle)
    _statistical_distributions(bundle)
    _key_observations(bundle)
