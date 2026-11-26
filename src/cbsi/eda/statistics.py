from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

import numpy as np
import pandas as pd

STATISTIC_COLUMNS: Final[tuple[str, ...]] = (
    "feature",
    "count",
    "mean",
    "median",
    "std",
    "minimum",
    "p25",
    "p75",
    "maximum",
    "iqr_lower",
    "iqr_upper",
    "outlier_count",
    "outlier_share",
)
BIN_COLUMNS: Final[tuple[str, ...]] = (
    "bin_lower",
    "bin_upper",
    "bin_label",
    "count",
    "share",
)
DEFAULT_BIN_COUNT: Final[int] = 30


def iqr_fences(values: pd.Series | np.ndarray) -> tuple[float, float]:
    """Return the 1.5-IQR lower and upper fences without clipping to zero."""
    array = np.asarray(values, dtype=float)
    finite = array[np.isfinite(array)]
    if finite.size == 0:
        return math.nan, math.nan
    p25, p75 = np.percentile(finite, [25, 75])
    spread = p75 - p25
    return float(p25 - 1.5 * spread), float(p75 + 1.5 * spread)


def summarize(values: pd.Series | np.ndarray, *, feature: str) -> dict[str, object]:
    """Summarize finite values; skewed data keep median and quartiles alongside the mean."""
    array = np.asarray(values, dtype=float)
    finite = array[np.isfinite(array)]
    count = int(finite.size)
    if count == 0:
        return {
            "feature": feature,
            "count": 0,
            "mean": math.nan,
            "median": math.nan,
            "std": math.nan,
            "minimum": math.nan,
            "p25": math.nan,
            "p75": math.nan,
            "maximum": math.nan,
            "iqr_lower": math.nan,
            "iqr_upper": math.nan,
            "outlier_count": 0,
            "outlier_share": math.nan,
        }

    p25, p75 = np.percentile(finite, [25, 75])
    lower, upper = iqr_fences(finite)
    outlier_count = int(((finite < lower) | (finite > upper)).sum())
    return {
        "feature": feature,
        "count": count,
        "mean": float(finite.mean()),
        "median": float(np.median(finite)),
        "std": float(finite.std(ddof=1)) if count > 1 else math.nan,
        "minimum": float(finite.min()),
        "p25": float(p25),
        "p75": float(p75),
        "maximum": float(finite.max()),
        "iqr_lower": lower,
        "iqr_upper": upper,
        "outlier_count": outlier_count,
        "outlier_share": outlier_count / count,
    }


def descriptive_table(frame: pd.DataFrame, columns: Sequence[str]) -> pd.DataFrame:
    """Build one deterministic summary row per requested numeric column."""
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"EDA descriptive analysis is missing column(s): {missing}")
    records = [summarize(frame[column], feature=column) for column in columns]
    return pd.DataFrame(records, columns=list(STATISTIC_COLUMNS))


def binned_distribution(
    values: pd.Series | np.ndarray,
    *,
    bins: int = DEFAULT_BIN_COUNT,
) -> pd.DataFrame:
    """Count finite values in equal-width bins; outliers are retained, not removed."""
    if bins < 1:
        raise ValueError("Histogram bin count must be positive")
    array = np.asarray(values, dtype=float)
    finite = array[np.isfinite(array)]
    if finite.size == 0:
        return pd.DataFrame(columns=list(BIN_COLUMNS))

    counts, edges = np.histogram(finite, bins=bins)
    total = int(counts.sum())
    result = pd.DataFrame(
        {
            "bin_lower": edges[:-1],
            "bin_upper": edges[1:],
            "count": counts.astype(int),
        }
    )
    result["share"] = result["count"] / total if total else math.nan
    result["bin_label"] = [
        f"{_edge_text(lower)}–{_edge_text(upper)}"
        for lower, upper in zip(result["bin_lower"], result["bin_upper"], strict=True)
    ]
    return result.loc[:, list(BIN_COLUMNS)].reset_index(drop=True)


def _edge_text(value: float) -> str:
    if abs(value) >= 100 or float(value).is_integer():
        return f"{value:,.0f}"
    return f"{value:,.2f}"
