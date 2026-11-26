from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

import pandas as pd

from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.eda.customers import (
    descriptive_features,
    lifecycle_breakdown,
    repeat_breakdown,
    return_status_breakdown,
)
from cbsi.eda.geography import country_summary
from cbsi.eda.observations import build_observations
from cbsi.eda.overview import DatasetOverview, build_overview
from cbsi.eda.products import (
    product_concentration,
    product_summary,
    stock_code_formats,
)
from cbsi.eda.quality import quality_breakdown, quality_checks
from cbsi.eda.statistics import binned_distribution
from cbsi.eda.transactions import (
    monthly_activity,
    purchase_return_summary,
    purchase_value_bins,
)
from cbsi.features.customer import CUSTOMER_FEATURE_COLUMNS
from cbsi.preprocessing.transactions import TransactionSplit

HISTOGRAM_KEYS: Final[tuple[str, ...]] = (
    "recency_days",
    "frequency",
    "monetary",
    "tenure_days",
    "return_rate",
    "purchase_value",
)


@dataclass(frozen=True)
class EdaBundle:
    """Compact, pre-aggregated exploratory results shared by the dashboard page."""

    overview: DatasetOverview
    purchase_return: pd.DataFrame = field(repr=False, compare=False)
    monthly_activity: pd.DataFrame = field(repr=False, compare=False)
    customer_stats: pd.DataFrame = field(repr=False, compare=False)
    repeat_breakdown: pd.DataFrame = field(repr=False, compare=False)
    lifecycle_breakdown: pd.DataFrame = field(repr=False, compare=False)
    return_breakdown: pd.DataFrame = field(repr=False, compare=False)
    country_summary: pd.DataFrame = field(repr=False, compare=False)
    product_summary: pd.DataFrame = field(repr=False, compare=False)
    product_concentration: pd.DataFrame = field(repr=False, compare=False)
    stock_code_formats: pd.DataFrame = field(repr=False, compare=False)
    quality_breakdown: pd.DataFrame = field(repr=False, compare=False)
    quality_checks: pd.DataFrame = field(repr=False, compare=False)
    histograms: dict[str, pd.DataFrame] = field(repr=False, compare=False)
    observations: pd.DataFrame = field(repr=False, compare=False)


def build_eda_bundle(
    transactions: pd.DataFrame,
    split: TransactionSplit,
    features: pd.DataFrame,
    *,
    source_sheet_summary: pd.DataFrame | None = None,
) -> EdaBundle:
    """Compute every exploratory aggregate once from unmodified inputs.

    The returned bundle holds only compact summaries; the eligible purchase frame is not
    retained. No function in this module mutates the transactions, split or customer features.
    """
    _validate_inputs(transactions, split, features)
    purchases = split.purchases
    returns = split.returns

    overview = build_overview(transactions, sheet_summary=source_sheet_summary)
    purchase_return = purchase_return_summary(purchases, returns)
    monthly = monthly_activity(purchases, returns)
    customers = descriptive_features(features)
    repeat = repeat_breakdown(features)
    lifecycle = lifecycle_breakdown(features)
    return_breakdown = return_status_breakdown(features)
    countries = country_summary(purchases)
    products = product_summary(purchases)
    concentration = product_concentration(products)
    formats = stock_code_formats(purchases)
    breakdown = quality_breakdown(split.report)
    checks = quality_checks(transactions, purchases, returns, split.report)

    histograms = {
        "recency_days": binned_distribution(features["recency_days"]),
        "frequency": binned_distribution(features["frequency"]),
        "monetary": binned_distribution(features["monetary"]),
        "tenure_days": binned_distribution(features["tenure_days"]),
        "return_rate": binned_distribution(features["return_rate"]),
        "purchase_value": purchase_value_bins(purchases),
    }
    observations = build_observations(
        overview=overview,
        report=split.report,
        features=features,
        repeat=repeat,
        lifecycle=lifecycle,
        country_summary=countries,
        product_summary=products,
        return_breakdown=return_breakdown,
    )
    return EdaBundle(
        overview=overview,
        purchase_return=purchase_return,
        monthly_activity=monthly,
        customer_stats=customers,
        repeat_breakdown=repeat,
        lifecycle_breakdown=lifecycle,
        return_breakdown=return_breakdown,
        country_summary=countries,
        product_summary=products,
        product_concentration=concentration,
        stock_code_formats=formats,
        quality_breakdown=breakdown,
        quality_checks=checks,
        histograms=histograms,
        observations=observations,
    )


def _validate_inputs(
    transactions: pd.DataFrame,
    split: TransactionSplit,
    features: pd.DataFrame,
) -> None:
    missing = [column for column in TRANSACTION_COLUMNS if column not in transactions.columns]
    if missing:
        raise ValueError(f"EDA input is missing required transaction column(s): {missing}")
    missing_features = [
        column for column in CUSTOMER_FEATURE_COLUMNS if column not in features.columns
    ]
    if missing_features:
        raise ValueError(
            f"EDA input is missing required customer feature column(s): {missing_features}"
        )
    if split.report.input_rows != len(transactions):
        raise ValueError("EDA input rows must match the transaction quality report")
    if split.report.eligible_purchase_rows != len(split.purchases):
        raise ValueError("EDA eligible row count must match the split purchase records")
