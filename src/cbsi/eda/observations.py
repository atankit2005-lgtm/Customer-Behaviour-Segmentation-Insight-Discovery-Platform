from __future__ import annotations

import math
from typing import Final

import numpy as np
import pandas as pd

from cbsi.eda.overview import DatasetOverview
from cbsi.preprocessing.transactions import DataQualityReport

OBSERVATION_COLUMNS: Final[tuple[str, ...]] = ("area", "metric", "value", "observation")


def build_observations(
    *,
    overview: DatasetOverview,
    report: DataQualityReport,
    features: pd.DataFrame,
    repeat: pd.DataFrame,
    lifecycle: pd.DataFrame,
    country_summary: pd.DataFrame,
    product_summary: pd.DataFrame,
    return_breakdown: pd.DataFrame,
) -> pd.DataFrame:
    """Assemble a short, deterministic list of measured observations, never causal claims."""
    records: list[dict[str, object]] = []

    def add(area: str, metric: str, value: str, observation: str) -> None:
        records.append(
            {"area": area, "metric": metric, "value": value, "observation": observation}
        )

    first, last = overview.first_invoice_date, overview.last_invoice_date
    if overview.row_count > 0 and pd.notna(first) and pd.notna(last):
        add(
            "Coverage",
            "Transaction rows",
            f"{overview.row_count:,}",
            f"{_plural(overview.row_count, 'transaction row')} across "
            f"{_plural(len(overview.sheet_summary), 'sheet')} span "
            f"{first.strftime('%d %b %Y')} to {last.strftime('%d %b %Y')}.",
        )
    if overview.row_count > 0:
        anonymous_share = overview.anonymous_row_count / overview.row_count
        add(
            "Coverage",
            "Anonymous row share",
            f"{anonymous_share:.1%}",
            f"{_plural(overview.anonymous_row_count, 'row')} ({anonymous_share:.1%}) have no "
            "customer identifier and therefore cannot enter customer-level analysis.",
        )
    if report.input_rows > 0:
        return_share = report.return_rows / report.input_rows
        add(
            "Data quality",
            "Classified return rows",
            f"{report.return_rows:,}",
            f"{_plural(report.return_rows, 'row')} ({return_share:.1%} of input) are classified "
            "as returns or cancellations under the documented precedence."
            if report.return_rows != 1
            else f"1 row ({return_share:.1%} of input) is classified as a return or "
            "cancellation under the documented precedence.",
        )
        excluded_share = report.excluded_rows / report.input_rows
        add(
            "Data quality",
            "Excluded row share",
            f"{excluded_share:.1%}",
            f"{_plural(report.excluded_rows, 'row')} ({excluded_share:.1%}) are excluded from "
            "eligible purchase and customer-level analysis."
            if report.excluded_rows != 1
            else f"1 row ({excluded_share:.1%}) is excluded from eligible purchase and "
            "customer-level analysis.",
        )

    customers = len(features)
    if customers > 0:
        repeat_row = repeat.loc[repeat["customer_type"].eq("Repeat customers")]
        if not repeat_row.empty:
            repeat_count = int(repeat_row["customer_count"].iloc[0])
            repeat_share = repeat_count / customers
            add(
                "Customers",
                "Repeat customer share",
                f"{repeat_share:.1%}",
                f"{repeat_count:,} of {customers:,} eligible customers ({repeat_share:.1%}) "
                "purchased on more than one distinct invoice.",
            )
        lifecycle_row = lifecycle.loc[lifecycle["customer_count"].idxmax()]
        if int(lifecycle_row["customer_count"]) > 0:
            stage = str(lifecycle_row["lifecycle_stage"])
            stage_share = int(lifecycle_row["customer_count"]) / customers
            add(
                "Customers",
                "Largest lifecycle stage",
                stage,
                f"{_plural(int(lifecycle_row['customer_count']), 'customer')} "
                f"({stage_share:.1%}) are in the {stage} lifecycle stage defined by tenure and "
                "recency thresholds.",
            )
        monetary = np.sort(features["monetary"].to_numpy(dtype=float))[::-1]
        total_monetary = float(monetary.sum())
        if total_monetary > 0:
            top_count = max(1, math.ceil(0.1 * customers))
            top_share = float(monetary[:top_count].sum() / total_monetary)
            add(
                "Customers",
                "Top-decile monetary share",
                f"{top_share:.1%}",
                f"The top 10% of eligible customers by monetary value ({top_count:,} "
                f"customer{'s' if top_count != 1 else ''}) account for {top_share:.1%} of total "
                "customer monetary value.",
            )
        returned_row = return_breakdown.loc[
            return_breakdown["return_status"].eq("Returned units > 0")
        ]
        if not returned_row.empty and customers > 0:
            returned_count = int(returned_row["customer_count"].iloc[0])
            returned_share = returned_count / customers
            add(
                "Customers",
                "Customers with returned units",
                f"{returned_share:.1%}",
                f"{_plural(returned_count, 'eligible customer')} ({returned_share:.1%}) have "
                "returned units recorded before the analysis cutoff.",
            )

    total_revenue = float(features["monetary"].sum()) if customers > 0 else 0.0
    if not country_summary.empty and total_revenue > 0:
        top_country = country_summary.iloc[0]
        add(
            "Geography",
            "Top country revenue share",
            f"{top_country['revenue_share']:.1%}",
            f"{top_country['country']} contributes {top_country['revenue_share']:.1%} of "
            f"eligible purchase revenue across {len(country_summary):,} recorded countries.",
        )

    if not product_summary.empty:
        top_ten = product_summary.loc[product_summary["rank_by_revenue"].le(10)]
        top_share = float(top_ten["revenue"].sum() / product_summary["revenue"].sum())
        add(
            "Products",
            "Top-10 product revenue share",
            f"{top_share:.1%}",
            f"The 10 highest-revenue stock codes account for {top_share:.1%} of eligible "
            f"purchase revenue across {len(product_summary):,} distinct products.",
        )

    return pd.DataFrame(records, columns=list(OBSERVATION_COLUMNS))


def _plural(count: int, singular: str) -> str:
    return f"{count:,} {singular}" if count == 1 else f"{count:,} {singular}s"
