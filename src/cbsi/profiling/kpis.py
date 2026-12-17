from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import pandas as pd

KPI_COMPUTED: Final[str] = "computed"
KPI_FUTURE: Final[str] = "future_measurement"
KPI_STATUSES: Final[tuple[str, ...]] = (KPI_COMPUTED, KPI_FUTURE)
KPI_METRIC_TYPES: Final[tuple[str, ...]] = ("descriptive", "future")


@dataclass(frozen=True)
class KpiDefinition:
    """One measurable customer or segment indicator with an explicit measurement status."""

    key: str
    display_name: str
    formula: str
    numerator: str
    denominator: str
    window: str
    unit: str
    status: str
    metric_type: str
    limitations: str

    @property
    def status_label(self) -> str:
        return (
            "computed from workbook"
            if self.status == KPI_COMPUTED
            else "future measurement"
        )

    @property
    def is_computed(self) -> bool:
        return self.status == KPI_COMPUTED


def _definition(
    key: str,
    display_name: str,
    formula: str,
    numerator: str,
    denominator: str,
    window: str,
    unit: str,
    *,
    status: str,
    metric_type: str,
    limitations: str,
) -> KpiDefinition:
    if status not in KPI_STATUSES:
        raise ValueError(f"Unsupported KPI status: {status}")
    if metric_type not in KPI_METRIC_TYPES:
        raise ValueError(f"Unsupported KPI metric type: {metric_type}")
    if status == KPI_FUTURE and metric_type != "future":
        raise ValueError("Future KPIs must use the future metric type")
    if status == KPI_COMPUTED and metric_type != "descriptive":
        raise ValueError("Computed KPIs must be descriptive observed metrics")
    for value in (key, display_name, formula, numerator, denominator, window, unit, limitations):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("KPI definitions require non-empty text fields")
    return KpiDefinition(
        key=key,
        display_name=display_name,
        formula=formula,
        numerator=numerator,
        denominator=denominator,
        window=window,
        unit=unit,
        status=status,
        metric_type=metric_type,
        limitations=limitations,
    )


_DEFINITIONS: Final[tuple[KpiDefinition, ...]] = (
    _definition(
            "customer_count",
            "Customers",
            "Count of distinct customers assigned to the segment cluster",
            "Customers with a non-noise cluster assignment",
            "Not applicable: the count itself is the metric",
            "Full-history snapshot through the latest eligible purchase",
            "customers",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations="DBSCAN noise is reported separately and is not part of any segment.",
        ),
        _definition(
            "customer_share",
            "Share of assigned customers",
            "Segment customers divided by assigned, non-noise customers",
            "Customers assigned to the segment cluster",
            "All customers assigned to a non-noise cluster",
            "Full-history snapshot through the latest eligible purchase",
            "proportion (0-1)",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "The denominator excludes DBSCAN noise, so shares do not use the total "
                "customer population when noise exists."
            ),
        ),
        _definition(
            "frequency",
            "Orders per customer",
            "Mean distinct customer-invoice pairs per segment customer",
            "Distinct invoice numbers per customer",
            "Customers in the segment",
            "Full-history snapshot through the latest eligible purchase",
            "orders per customer",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Invoice count is not basket size: one invoice can contain several lines, "
                "and invoices shared across customers are rejected upstream."
            ),
        ),
        _definition(
            "monetary",
            "Monetary value per customer",
            "Mean gross line value per segment customer",
            "Sum of quantity multiplied by unit price for eligible purchase lines",
            "Customers in the segment",
            "Full-history snapshot through the latest eligible purchase",
            "workbook price units",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Gross revenue proxy in workbook price units, not profit or lifetime value."
            ),
        ),
        _definition(
            "avg_order_value",
            "Average order value (per customer)",
            "Mean per-customer monetary value divided by that customer's order count",
            "Customer monetary value",
            "Customer distinct invoice count",
            "Full-history snapshot through the latest eligible purchase",
            "workbook price units per order",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations="Gross order value; returns and costs are not netted from this figure.",
        ),
        _definition(
            "recency_days",
            "Recency (days)",
            "Mean whole calendar days since each customer's latest eligible purchase",
            "Cutoff date minus latest eligible purchase date",
            "Customers in the segment",
            "Full-history snapshot with an exclusive cutoff one day after the latest "
            "eligible purchase or usable return",
            "days",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Whole-day counts use an exclusive cutoff; earlier purchases on the cutoff "
                "calendar day have zero-day recency. A usable return later than the latest "
                "purchase moves the cutoff but not the measured purchase date."
            ),
        ),
        _definition(
            "active_days",
            "Active purchase days",
            "Mean distinct calendar dates with at least one eligible purchase",
            "Distinct normalized purchase dates per customer",
            "Customers in the segment",
            "Full-history snapshot through the latest eligible purchase",
            "days",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations="Several purchases on one calendar day count once.",
        ),
        _definition(
            "unique_products",
            "Product breadth",
            "Mean distinct stock codes purchased by a segment customer",
            "Distinct stock codes per customer",
            "Customers in the segment",
            "Full-history snapshot through the latest eligible purchase",
            "stock codes",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Stock-code breadth is not product-category breadth and includes any coded "
                "adjustments."
            ),
        ),
        _definition(
            "avg_items_per_invoice",
            "Items per order",
            "Mean purchased units divided by distinct invoices per customer",
            "Customer total purchased quantity",
            "Customer distinct invoice count",
            "Full-history snapshot through the latest eligible purchase",
            "units per order",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Units are workbook quantity units; product size or weight is not normalized."
            ),
        ),
        _definition(
            "return_rate",
            "Return rate",
            "Returned units divided by purchased units, capped at 1.0",
            "Returned units with a usable date and finite quantity before the cutoff",
            "Purchased units for the same customer",
            "Full-history snapshot through the latest eligible purchase and return cutoff",
            "proportion (0-1)",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Returns are not matched to their original purchase, and unusable return rows "
                "are excluded. The metric is a unit share, not net revenue."
            ),
        ),
        _definition(
            "tenure_days",
            "Tenure (days)",
            "Mean whole calendar days between first eligible purchase and the cutoff",
            "Cutoff date minus first eligible purchase date",
            "Customers in the segment",
            "Full-history snapshot with an exclusive cutoff one day after the latest "
            "eligible purchase or usable return",
            "days",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Tenure depends on workbook coverage and does not prove acquisition timing."
            ),
        ),
        _definition(
            "historical_inactivity_prevalence",
            "Historical 90-day inactivity prevalence",
            "Share of the historical test cohort with no qualifying purchase in the label window",
            "Test customers with no eligible purchase in "
            "(observation cutoff, observation cutoff + 90 days]",
            "Historical test cohort customers",
            "Historical test snapshot; 90-day forward label window",
            "proportion (0-1)",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations=(
                "Observed historical inactivity is not a calibrated future churn probability, "
                "and it is not proof that a customer permanently left."
            ),
        ),
        _definition(
            "above_threshold_share",
            "Share at-or-above threshold",
            "Historical test customers scored at or above the frozen threshold divided by "
            "segment customers",
            "Test customers with score greater than or equal to the validation-selected threshold",
            "Scored customers in the segment",
            "Historical test snapshot with the frozen operating threshold",
            "proportion (0-1)",
            status=KPI_COMPUTED,
            metric_type="descriptive",
            limitations="A threshold category is a decision rule, not a confirmed future loss.",
        ),
        _definition(
            "repeat_purchase_rate",
            "Repeat purchase rate",
            "Share of a defined cohort with at least two qualifying purchases in a forward window",
            "Cohort members with two or more eligible purchases in the forward window",
            "Cohort members eligible for follow-up",
            "Forward window starting at a defined follow-up cutoff (for example 180 days)",
            "proportion (0-1)",
            status=KPI_FUTURE,
            metric_type="future",
            limitations=(
                "Not computed in the current retrospective analysis. Requires a prospective "
                "follow-up window and tracking of the same cohort after the cutoff."
            ),
        ),
        _definition(
            "campaign_response_rate",
            "Campaign response rate",
            "Responders divided by contacted customers in a defined campaign",
            "Contacted cohort members with the defined response action",
            "Contacted customers in the campaign",
            "Campaign window after the contact date",
            "proportion (0-1)",
            status=KPI_FUTURE,
            metric_type="future",
            limitations=(
                "Not computed in the current retrospective analysis. Requires campaign "
                "contact logs and a response definition. No campaign data exists in the "
                "workbook, so no response rate is claimed."
            ),
        ),
        _definition(
            "retention_rate_after_intervention",
            "Retention rate after intervention",
            "Treated customers still active in the follow-up window divided by treated customers",
            "Treated cohort members with a qualifying purchase in the follow-up window",
            "Treated cohort members",
            "Follow-up window after the intervention date",
            "proportion (0-1)",
            status=KPI_FUTURE,
            metric_type="future",
            limitations=(
                "Not computed in the current retrospective analysis. Requires an intervention "
                "record and a comparison design. A retention change cannot be attributed to "
                "an action without a control group."
            ),
        ),
        _definition(
            "incremental_revenue",
            "Incremental revenue",
            "Treated revenue minus the counterfactual comparison revenue",
            "Revenue observed for the treated cohort in the measurement window",
            "Comparison or control cohort revenue adjusted for cohort size",
            "Post-intervention measurement window",
            "workbook price units",
            status=KPI_FUTURE,
            metric_type="future",
            limitations=(
                "Not computed in the current retrospective analysis. Uplift requires an "
                "experiment or credible comparison. The workbook contains no control group, "
                "cost data or causal identification."
            ),
        ),
)

if len({definition.key for definition in _DEFINITIONS}) != len(_DEFINITIONS):
    raise ValueError("KPI registry keys must be unique")

KPI_REGISTRY: Final[dict[str, KpiDefinition]] = {
    definition.key: definition for definition in _DEFINITIONS
}


def kpi_definition(key: str) -> KpiDefinition:
    try:
        return KPI_REGISTRY[key]
    except KeyError as error:
        raise ValueError(f"Unknown KPI key: {key}") from error


def kpi_status_label(key: str) -> str:
    return kpi_definition(key).status_label


def kpi_display_name(key: str) -> str:
    return kpi_definition(key).display_name


def kpi_frame(keys: tuple[str, ...] | None = None) -> pd.DataFrame:
    """Return a presentation frame for the requested keys in registry order."""
    selected = (
        list(KPI_REGISTRY)
        if keys is None
        else [key for key in KPI_REGISTRY if key in set(keys)]
    )
    records = []
    for key in selected:
        definition = KPI_REGISTRY[key]
        records.append(
            {
                "key": definition.key,
                "display_name": definition.display_name,
                "formula": definition.formula,
                "numerator": definition.numerator,
                "denominator": definition.denominator,
                "window": definition.window,
                "unit": definition.unit,
                "status": definition.status_label,
                "limitations": definition.limitations,
            }
        )
    return pd.DataFrame(
        records,
        columns=(
            "key",
            "display_name",
            "formula",
            "numerator",
            "denominator",
            "window",
            "unit",
            "status",
            "limitations",
        ),
    )
