from cbsi.eda.customers import (
    EDA_CUSTOMER_STAT_COLUMNS,
    descriptive_features,
    lifecycle_breakdown,
    repeat_breakdown,
    return_status_breakdown,
)
from cbsi.eda.geography import COUNTRY_COLUMNS, country_summary, top_countries
from cbsi.eda.observations import OBSERVATION_COLUMNS, build_observations
from cbsi.eda.overview import DatasetOverview, build_column_summary, build_overview
from cbsi.eda.products import (
    FORMAT_COLUMNS,
    PRODUCT_COLUMNS,
    product_concentration,
    product_summary,
    stock_code_formats,
    top_products,
)
from cbsi.eda.quality import quality_breakdown, quality_checks
from cbsi.eda.report import HISTOGRAM_KEYS, EdaBundle, build_eda_bundle
from cbsi.eda.statistics import (
    BIN_COLUMNS,
    STATISTIC_COLUMNS,
    binned_distribution,
    descriptive_table,
    iqr_fences,
    summarize,
)
from cbsi.eda.transactions import (
    MONTHLY_COLUMNS,
    PURCHASE_RETURN_COLUMNS,
    monthly_activity,
    purchase_return_summary,
    purchase_value_bins,
)

__all__ = (
    "BIN_COLUMNS",
    "COUNTRY_COLUMNS",
    "EDA_CUSTOMER_STAT_COLUMNS",
    "FORMAT_COLUMNS",
    "HISTOGRAM_KEYS",
    "MONTHLY_COLUMNS",
    "OBSERVATION_COLUMNS",
    "PRODUCT_COLUMNS",
    "PURCHASE_RETURN_COLUMNS",
    "STATISTIC_COLUMNS",
    "DatasetOverview",
    "EdaBundle",
    "binned_distribution",
    "build_column_summary",
    "build_eda_bundle",
    "build_observations",
    "build_overview",
    "country_summary",
    "descriptive_features",
    "descriptive_table",
    "iqr_fences",
    "lifecycle_breakdown",
    "monthly_activity",
    "product_concentration",
    "product_summary",
    "purchase_return_summary",
    "purchase_value_bins",
    "quality_breakdown",
    "quality_checks",
    "repeat_breakdown",
    "return_status_breakdown",
    "stock_code_formats",
    "summarize",
    "top_countries",
    "top_products",
)
