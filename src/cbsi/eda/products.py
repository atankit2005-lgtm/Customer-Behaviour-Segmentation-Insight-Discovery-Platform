from __future__ import annotations

from typing import Final

import numpy as np
import pandas as pd

PRODUCT_COLUMNS: Final[tuple[str, ...]] = (
    "stock_code",
    "description",
    "purchase_rows",
    "invoices",
    "customers",
    "units",
    "revenue",
    "revenue_share",
    "rank_by_revenue",
    "rank_by_units",
)
CONCENTRATION_COLUMNS: Final[tuple[str, ...]] = ("metric", "value")
FORMAT_COLUMNS: Final[tuple[str, ...]] = (
    "format",
    "products",
    "purchase_rows",
    "units",
    "revenue",
    "revenue_share",
)
FORMAT_LABELS: Final[tuple[str, ...]] = (
    "Missing stock code",
    "Contains whitespace",
    "Contains punctuation",
    "Alphanumeric mix",
    "Numeric only",
    "Alphabetic only",
)


def product_summary(purchases: pd.DataFrame) -> pd.DataFrame:
    """Aggregate stock codes with deterministic description and rank tie-breaks."""
    if purchases.empty:
        return pd.DataFrame(columns=list(PRODUCT_COLUMNS))

    working = purchases.loc[
        :, ["stock_code", "description", "invoice_no", "customer_id", "quantity", "unit_price"]
    ].assign(line_value=lambda frame: frame["quantity"] * frame["unit_price"])
    summary = (
        working.groupby("stock_code", sort=True)
        .agg(
            purchase_rows=("invoice_no", "size"),
            invoices=("invoice_no", "nunique"),
            customers=("customer_id", "nunique"),
            units=("quantity", "sum"),
            revenue=("line_value", "sum"),
        )
        .reset_index()
    )
    summary["description"] = summary["stock_code"].map(_canonical_descriptions(working))
    total_revenue = float(summary["revenue"].sum())
    summary["revenue_share"] = (
        summary["revenue"] / total_revenue if total_revenue > 0 else np.nan
    )

    by_revenue = summary.sort_values(
        ["revenue", "stock_code"], ascending=[False, True], kind="stable"
    ).reset_index(drop=True)
    by_revenue["rank_by_revenue"] = np.arange(1, len(by_revenue) + 1)
    by_units = summary.sort_values(
        ["units", "stock_code"], ascending=[False, True], kind="stable"
    ).reset_index(drop=True)
    by_units["rank_by_units"] = np.arange(1, len(by_units) + 1)

    summary = summary.merge(
        by_revenue.loc[:, ["stock_code", "rank_by_revenue"]],
        on="stock_code",
        how="left",
        validate="one_to_one",
        sort=False,
    ).merge(
        by_units.loc[:, ["stock_code", "rank_by_units"]],
        on="stock_code",
        how="left",
        validate="one_to_one",
        sort=False,
    )
    summary = summary.sort_values("rank_by_revenue", kind="stable").reset_index(drop=True)
    summary["rank_by_revenue"] = summary["rank_by_revenue"].astype(int)
    summary["rank_by_units"] = summary["rank_by_units"].astype(int)
    return summary.loc[:, list(PRODUCT_COLUMNS)]


def top_products(summary: pd.DataFrame, *, limit: int = 10) -> pd.DataFrame:
    """Return the highest-revenue products in deterministic rank order."""
    if limit < 1:
        raise ValueError("Product limit must be positive")
    return summary.loc[summary["rank_by_revenue"].le(limit)].reset_index(drop=True)


def product_concentration(summary: pd.DataFrame) -> pd.DataFrame:
    """Describe revenue and unit concentration without implying causal importance."""
    if summary.empty:
        return pd.DataFrame(columns=list(CONCENTRATION_COLUMNS))

    revenue_sorted = summary.sort_values(
        ["revenue", "stock_code"], ascending=[False, True], kind="stable"
    )["revenue"].to_numpy(dtype=float)
    units_sorted = summary.sort_values(
        ["units", "stock_code"], ascending=[False, True], kind="stable"
    )["units"].to_numpy(dtype=float)
    count = len(summary)
    records = [("Distinct products", f"{count:,}")]
    for limit in (1, 5, 10):
        records.append(
            (f"Top {limit} products · revenue share", f"{_top_share(revenue_sorted, limit):.1%}")
        )
    for limit in (1, 10):
        records.append(
            (f"Top {limit} products · unit share", f"{_top_share(units_sorted, limit):.1%}")
        )
    pareto = _pareto_count(revenue_sorted, 0.8)
    records.append(("Products required for 80% of revenue", f"{pareto:,}"))
    records.append(
        (
            "Share of products required for 80% of revenue",
            f"{pareto / count:.1%}" if count else "Not available",
        )
    )
    return pd.DataFrame(records, columns=list(CONCENTRATION_COLUMNS))


def stock_code_formats(purchases: pd.DataFrame) -> pd.DataFrame:
    """Bucket stock codes by character composition; these are formats, not categories."""
    if purchases.empty:
        return pd.DataFrame(columns=list(FORMAT_COLUMNS))

    working = purchases.loc[
        :, ["stock_code", "invoice_no", "quantity", "unit_price"]
    ].assign(
        line_value=lambda frame: frame["quantity"] * frame["unit_price"],
        format=stock_code_format_labels(purchases["stock_code"]),
        product_key=lambda frame: frame["stock_code"].astype("string").fillna("__missing__"),
    )
    summary = (
        working.groupby("format", sort=True)
        .agg(
            products=("product_key", "nunique"),
            purchase_rows=("invoice_no", "size"),
            units=("quantity", "sum"),
            revenue=("line_value", "sum"),
        )
        .reset_index()
    )
    total_revenue = float(summary["revenue"].sum())
    summary["revenue_share"] = (
        summary["revenue"] / total_revenue if total_revenue > 0 else np.nan
    )
    summary = summary.sort_values(
        ["revenue", "format"], ascending=[False, True], kind="stable"
    ).reset_index(drop=True)
    return summary.loc[:, list(FORMAT_COLUMNS)]


def stock_code_format_labels(codes: pd.Series) -> pd.Series:
    """Classify codes by structure only, never by inferred merchandise category."""
    values = codes.astype("string")
    missing = values.isna()
    has_space = values.str.contains(r"\s", regex=True, na=False)
    has_punctuation = values.str.contains(r"[^0-9A-Za-z\s]", regex=True, na=False)
    has_digit = values.str.contains(r"\d", regex=True, na=False)
    has_letter = values.str.contains(r"[A-Za-z]", regex=True, na=False)
    labels = np.select(
        [
            missing,
            has_space,
            has_punctuation,
            has_digit & has_letter,
            has_digit,
            has_letter,
        ],
        list(FORMAT_LABELS),
        default="Other",
    )
    return pd.Series(labels, index=codes.index)


def _canonical_descriptions(purchases: pd.DataFrame) -> pd.Series:
    labelled = purchases.loc[purchases["description"].notna(), ["stock_code", "description"]]
    if labelled.empty:
        return pd.Series(dtype=object)
    counts = labelled.groupby(["stock_code", "description"], sort=False).size()
    ranked = (
        counts.rename("rows")
        .reset_index()
        .sort_values(
            ["stock_code", "rows", "description"],
            ascending=[True, False, True],
            kind="stable",
        )
    )
    return ranked.drop_duplicates("stock_code").set_index("stock_code")["description"]


def _top_share(values: np.ndarray, limit: int) -> float:
    total = float(values.sum())
    if total <= 0 or values.size == 0:
        return np.nan
    return float(values[:limit].sum() / total)


def _pareto_count(values: np.ndarray, threshold: float) -> int:
    total = float(values.sum())
    if total <= 0 or values.size == 0:
        return 0
    cumulative = np.cumsum(values) / total
    return int(np.searchsorted(cumulative, threshold, side="left") + 1)
