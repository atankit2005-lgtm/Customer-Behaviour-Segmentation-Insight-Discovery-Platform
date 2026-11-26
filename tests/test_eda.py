from __future__ import annotations

import pickle
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.app.pipeline import AnalysisBundle, AnalysisConfig, distinct_invoice_count, run_analysis
from cbsi.app.views.eda import return_rate_summary
from cbsi.data.ingestion import (
    EXPECTED_SHEETS,
    SOURCE_TO_CANONICAL,
    load_transactions,
    load_workbook,
)
from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.eda import (
    HISTOGRAM_KEYS,
    binned_distribution,
    build_column_summary,
    build_eda_bundle,
    build_observations,
    country_summary,
    descriptive_table,
    iqr_fences,
    monthly_activity,
    product_concentration,
    product_summary,
    purchase_return_summary,
    quality_breakdown,
    quality_checks,
    stock_code_formats,
    summarize,
    top_countries,
    top_products,
)
from cbsi.eda.overview import build_overview
from cbsi.features.customer import CUSTOMER_FEATURE_COLUMNS, build_customer_features
from cbsi.preprocessing.transactions import DataQualityReport, split_transactions


@pytest.fixture
def eda_transactions() -> pd.DataFrame:
    records = [
        ("I-1", "85123A", "Item A", 2, "2021-01-02", 2.5, "U-1", "United Kingdom"),
        ("I-2", "85123A", "Item A", 1, "2021-02-02", 2.5, "U-1", "United Kingdom"),
        ("I-3", "71053", "Item B", 1, "2021-03-01", 4.0, "U-1", "United Kingdom"),
        ("I-4", "POST", "Postage", 5, "2021-01-10", 1.0, "U-2", "United Kingdom"),
        ("I-5", "DOT", "Dot item", 2, "2021-02-12", 3.0, "U-2", "United Kingdom"),
        ("I-6", "12345", None, 4, "2021-03-05", 1.5, "U-3", "France"),
        ("I-7", "99999", "Anonymous item", 1, "2021-01-15", 1.0, None, "United Kingdom"),
        ("I-8", "85123A", "Item A", 1, "2021-01-20", 0.0, "U-1", "United Kingdom"),
        ("C-1", "85123A", "Item A", -1, "2021-02-20", 2.5, "U-1", "United Kingdom"),
    ]
    records.append(records[0])
    frame = pd.DataFrame(
        records, columns=TRANSACTION_COLUMNS
    )
    frame["invoice_date"] = pd.to_datetime(frame["invoice_date"])
    return frame


@pytest.fixture
def eda_split(eda_transactions: pd.DataFrame):
    return split_transactions(eda_transactions)


@pytest.fixture
def eda_features(eda_split):
    return build_customer_features(eda_split.purchases, returns=eda_split.returns)


@pytest.fixture
def eda_bundle(eda_transactions, eda_split, eda_features):
    return build_eda_bundle(eda_transactions, eda_split, eda_features)


def test_iqr_fences_and_summary_report_outliers_without_deleting_values() -> None:
    values = pd.Series([1.0, 2.0, 3.0, 4.0, 100.0])
    lower, upper = iqr_fences(values)
    assert lower < 1.0
    assert upper < 100.0

    record = summarize(values, feature="amount")
    assert record["count"] == 5
    assert record["median"] == 3.0
    assert record["maximum"] == 100.0
    assert record["iqr_lower"] == lower
    assert record["iqr_upper"] == upper
    assert record["outlier_count"] == 1
    assert record["outlier_share"] == pytest.approx(0.2)
    assert summarize(pd.Series([], dtype=float), feature="empty")["count"] == 0


def test_descriptive_table_requires_requested_columns() -> None:
    frame = pd.DataFrame({"value": [1.0, 2.0]})
    with pytest.raises(ValueError, match="missing column"):
        descriptive_table(frame, ["value", "absent"])
    table = descriptive_table(frame, ["value"])
    assert table["feature"].tolist() == ["value"]


def test_binned_distribution_retains_every_finite_value() -> None:
    values = pd.Series([0.0, 1.0, 2.0, 2.5, np.nan, np.inf])
    bins = binned_distribution(values, bins=5)
    assert int(bins["count"].sum()) == 4
    assert bins["bin_label"].is_unique
    assert "bin_label" in bins.columns
    assert binned_distribution(pd.Series([], dtype=float)).empty


def test_overview_and_missingness_measure_the_unmodified_input(
    eda_transactions: pd.DataFrame,
) -> None:
    before = eda_transactions.copy(deep=True)
    overview = build_overview(eda_transactions)
    assert overview.row_count == 10
    assert overview.customer_count == 3
    assert overview.anonymous_row_count == 1
    assert overview.invoice_count == eda_transactions["invoice_no"].nunique()
    assert overview.first_invoice_date == pd.Timestamp("2021-01-02")
    assert overview.last_invoice_date == pd.Timestamp("2021-03-05")
    assert overview.sheet_summary["rows"].tolist() == [10]

    summary = build_column_summary(eda_transactions)
    missing = summary.set_index("column")["missing_rows"]
    assert missing["description"] == 1
    assert missing["customer_id"] == 1
    assert_frame_equal(eda_transactions, before)


def test_sheet_summary_must_reconcile_with_input_rows(eda_transactions: pd.DataFrame) -> None:
    summary = pd.DataFrame(
        {
            "sheet": ["A", "B"],
            "rows": [4, 5],
            "first_invoice_date": [pd.Timestamp("2021-01-02")] * 2,
            "last_invoice_date": [pd.Timestamp("2021-03-05")] * 2,
        }
    )
    with pytest.raises(ValueError, match="sum to the transaction row count"):
        build_overview(eda_transactions, sheet_summary=summary)


def test_load_workbook_retains_sheet_provenance(tmp_path: Path) -> None:
    source = pd.DataFrame(
        {
            "Invoice": [1, 2, 3],
            "StockCode": ["A", "B", "C"],
            "Description": ["One", "Two", "Three"],
            "Quantity": [1, 2, 3],
            "InvoiceDate": ["2020-01-01", "2020-02-01", "2020-03-01"],
            "Price": [1.0, 2.0, 3.0],
            "Customer ID": ["U-1", "U-2", "U-3"],
            "Country": ["UK", "UK", "France"],
        }
    )
    workbook = tmp_path / "retail.xlsx"
    with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
        source.iloc[:2].to_excel(writer, sheet_name="Year 2009-2010", index=False)
        source.iloc[2:].to_excel(writer, sheet_name="Year 2010-2011", index=False)

    loaded = load_workbook(workbook)
    assert loaded.sheet_summary["sheet"].tolist() == ["Year 2009-2010", "Year 2010-2011"]
    assert loaded.sheet_summary["rows"].tolist() == [2, 1]
    assert loaded.sheet_summary["first_invoice_date"].iloc[0] == pd.Timestamp("2020-01-01")
    assert loaded.sheet_summary["last_invoice_date"].iloc[1] == pd.Timestamp("2020-03-01")
    assert_frame_equal(loaded.transactions, load_transactions(workbook))


def test_purchase_and_return_flows_stay_separate(eda_split) -> None:
    flows = purchase_return_summary(eda_split.purchases, eda_split.returns)
    assert flows["scope"].tolist() == ["Eligible purchases", "Usable returns"]
    purchases = flows.iloc[0]
    returns = flows.iloc[1]
    assert int(purchases["rows"]) == len(eda_split.purchases) == 6
    assert purchases["units"] == pytest.approx(eda_split.purchases["quantity"].sum())
    assert returns["units"] == 1.0
    assert returns["rows"] == 1
    assert "total" not in flows["scope"].str.lower().tolist()


def test_monthly_activity_aggregates_purchases_and_returns(eda_split) -> None:
    monthly = monthly_activity(eda_split.purchases, eda_split.returns)
    assert monthly["month"].tolist() == ["2021-01", "2021-02", "2021-03"]
    assert monthly["month"].is_monotonic_increasing
    assert monthly["revenue"].sum() == pytest.approx(
        (eda_split.purchases["quantity"] * eda_split.purchases["unit_price"]).sum()
    )
    assert monthly["return_rows"].sum() == 1
    assert monthly["returned_units"].sum() == 1
    assert monthly["orders"].sum() == len(
        eda_split.purchases.loc[:, ["invoice_no", "invoice_date"]]
        .assign(month=lambda frame: frame["invoice_date"].dt.strftime("%Y-%m"))
        .drop_duplicates()
    )
    assert monthly_activity(
        eda_split.purchases.iloc[:0], eda_split.returns.iloc[:0]
    ).empty


def test_customer_breakdowns_cover_every_customer(eda_features, eda_bundle) -> None:
    repeat = eda_bundle.repeat_breakdown
    assert repeat["customer_count"].sum() == len(eda_features)
    assert repeat["share"].sum() == pytest.approx(1.0)
    assert repeat.set_index("customer_type").loc["Repeat customers", "customer_count"] == 2

    lifecycle = eda_bundle.lifecycle_breakdown
    assert lifecycle["lifecycle_stage"].tolist() == ["New", "Active", "Lapsing", "Dormant"]
    assert lifecycle["customer_count"].sum() == len(eda_features)

    status = eda_bundle.return_breakdown
    assert status["customer_count"].sum() == len(eda_features)
    assert status.set_index("return_status").loc["Returned units > 0", "customer_count"] == 1


def test_country_summary_ranks_revenue_without_mutating_purchases(eda_split) -> None:
    purchases = eda_split.purchases
    before = purchases.copy(deep=True)
    summary = country_summary(purchases)
    assert summary["revenue"].is_monotonic_decreasing
    assert summary["revenue_rank"].tolist() == list(range(1, len(summary) + 1))
    assert summary["revenue_share"].sum() == pytest.approx(1.0)
    assert summary.iloc[0]["country"] == "United Kingdom"
    assert len(top_countries(summary, limit=1)) == 1
    assert_frame_equal(purchases, before)


def test_country_summary_preserves_rows_without_a_country(eda_split) -> None:
    purchases = eda_split.purchases.copy(deep=True)
    purchases.loc[purchases.index[0], "country"] = None
    before = purchases.copy(deep=True)

    summary = country_summary(purchases)

    unknown = summary.set_index("country").loc["Unknown country"]
    expected = (
        purchases.loc[purchases.index[0], "quantity"]
        * purchases.loc[purchases.index[0], "unit_price"]
    )
    assert unknown["revenue"] == pytest.approx(expected)
    assert summary["revenue"].sum() == pytest.approx(
        (purchases["quantity"] * purchases["unit_price"]).sum()
    )
    assert_frame_equal(purchases, before)


def test_return_rate_summary_separates_customer_mean_from_portfolio_ratio() -> None:
    breakdown = pd.DataFrame(
        {
            "return_status": ["No returned units", "Returned units > 0"],
            "customer_count": [3, 1],
            "return_rate_mean": [0.0, 0.4],
        }
    )
    purchase_return = pd.DataFrame(
        {"scope": ["Eligible purchases", "Usable returns"], "units": [100.0, 30.0]}
    )

    rates = return_rate_summary(breakdown, purchase_return)

    assert rates["mean_customer_return_rate"] == pytest.approx(0.1)
    assert rates["portfolio_return_rate"] == pytest.approx(0.3)
    empty = return_rate_summary(breakdown.iloc[:0], purchase_return)
    assert empty["mean_customer_return_rate"] == 0.0
    assert empty["portfolio_return_rate"] == pytest.approx(0.3)
    zero_units = purchase_return.assign(units=[0.0, 0.0])
    assert return_rate_summary(breakdown, zero_units)["portfolio_return_rate"] == 0.0


def test_distinct_invoice_count_requires_one_customer_per_invoice() -> None:
    features = pd.DataFrame({"frequency": [1, 1]})
    shared = pd.DataFrame({"invoice_no": ["A", "A"], "customer_id": ["U-1", "U-2"]})
    with pytest.raises(ValueError, match="more than one customer"):
        distinct_invoice_count(shared, features)
    unique = pd.DataFrame({"invoice_no": ["A", "B"], "customer_id": ["U-1", "U-2"]})
    assert distinct_invoice_count(unique, features) == 2


def test_product_summary_and_ranks_are_deterministic(eda_split) -> None:
    summary = product_summary(eda_split.purchases)
    assert summary["stock_code"].is_unique
    assert summary["rank_by_revenue"].tolist() == list(range(1, len(summary) + 1))
    assert summary["revenue_share"].sum() == pytest.approx(1.0)
    assert summary["revenue"].is_monotonic_decreasing
    assert len(top_products(summary, limit=2)) == 2
    assert_frame_equal(summary, product_summary(eda_split.purchases))

    concentration = product_concentration(summary)
    top_ten = summary.loc[summary["rank_by_revenue"].le(10), "revenue"].sum()
    assert f"{top_ten / summary['revenue'].sum():.1%}" in concentration["value"].tolist()


def test_duplicate_product_descriptions_resolve_by_frequency_then_alphabetical() -> None:
    purchases = pd.DataFrame(
        {
            "stock_code": ["A", "A", "A", "B", "B"],
            "description": ["Beta", "Beta", "Alpha", "Zeta", "Zeta"],
            "invoice_no": ["I-1", "I-2", "I-3", "I-4", "I-5"],
            "customer_id": ["U-1", "U-2", "U-3", "U-1", "U-2"],
            "quantity": [1, 1, 1, 1, 1],
            "unit_price": [1.0, 1.0, 1.0, 1.0, 1.0],
        }
    )
    summary = product_summary(purchases).set_index("stock_code")
    assert summary.loc["A", "description"] == "Beta"
    assert summary.loc["B", "description"] == "Zeta"


def test_stock_code_formats_are_structural_only() -> None:
    purchases = pd.DataFrame(
        {
            "stock_code": ["12345", "ABC", "A1B2", "A B", "A-B", None],
            "description": ["a", "b", "c", "d", "e", "f"],
            "invoice_no": list("123456"),
            "customer_id": ["U"] * 6,
            "quantity": [1.0] * 6,
            "unit_price": [1.0] * 6,
        }
    )
    formats = stock_code_formats(purchases).set_index("format")
    assert formats.loc["Numeric only", "products"] == 1
    assert formats.loc["Alphabetic only", "products"] == 1
    assert formats.loc["Alphanumeric mix", "products"] == 1
    assert formats.loc["Contains whitespace", "products"] == 1
    assert formats.loc["Contains punctuation", "products"] == 1
    assert formats.loc["Missing stock code", "products"] == 1


def test_quality_breakdown_sums_and_nests_return_subcounts(eda_split) -> None:
    report = eda_split.report
    breakdown = quality_breakdown(report)
    top_level = breakdown.loc[breakdown["level"].eq("Top-level")]
    nested = breakdown.loc[breakdown["level"].str.startswith("Nested")]
    assert int(top_level["rows"].sum()) == report.input_rows
    assert int(nested["rows"].sum()) == report.return_rows
    assert report.duplicate_rows == 1
    assert report.missing_customer_rows == 1
    assert report.return_rows == 1
    assert report.invalid_price_rows == 1
    assert report.eligible_purchase_rows == 6


def test_quality_checks_hold_the_split_invariants(eda_transactions, eda_split) -> None:
    checks = quality_checks(
        eda_transactions, eda_split.purchases, eda_split.returns, eda_split.report
    ).set_index("check")
    assert checks.loc["Eligible purchase rows with quantity ≤ 0", "rows"] == 0
    assert checks.loc["Eligible purchase rows with unit price ≤ 0", "rows"] == 0
    assert checks.loc["Eligible purchase rows with a missing customer ID", "rows"] == 0
    assert checks.loc["Exact duplicate rows within eligible purchases", "rows"] == 0
    assert checks.loc["Input rows with a missing description", "rows"] == 1


def test_quality_breakdown_rejects_inconsistent_reports() -> None:
    report = DataQualityReport(
        input_rows=10,
        duplicate_rows=0,
        missing_customer_rows=0,
        return_rows=2,
        invalid_date_rows=0,
        invalid_quantity_rows=0,
        invalid_price_rows=0,
        eligible_purchase_rows=8,
        unusable_return_rows=1,
    )
    with pytest.raises(ValueError, match="sum to the input row count"):
        quality_breakdown(
            replace(report, eligible_purchase_rows=7, unusable_return_rows=0)
        )


def test_observations_are_measured_and_deterministic(
    eda_transactions, eda_split, eda_features, eda_bundle
) -> None:
    observations = eda_bundle.observations
    assert list(observations.columns) == ["area", "metric", "value", "observation"]
    assert observations["metric"].is_unique
    assert observations["value"].str.len().gt(0).all()
    coverage = observations.set_index("metric").loc["Transaction rows", "value"]
    assert coverage == "10"
    rebuilt = build_eda_bundle(eda_transactions, eda_split, eda_features)
    assert_frame_equal(observations, rebuilt.observations)
    assert not observations["observation"].str.contains("because of|caused by").any()


def test_eda_bundle_handles_empty_inputs() -> None:
    transactions = pd.DataFrame(columns=TRANSACTION_COLUMNS)
    split = split_transactions(transactions)
    features = pd.DataFrame(columns=CUSTOMER_FEATURE_COLUMNS)
    before = (transactions.copy(deep=True), features.copy(deep=True))
    bundle = build_eda_bundle(transactions, split, features)

    assert bundle.overview.row_count == 0
    assert bundle.purchase_return["rows"].sum() == 0
    assert bundle.monthly_activity.empty
    assert bundle.country_summary.empty
    assert bundle.product_summary.empty
    assert bundle.observations.empty
    assert set(bundle.histograms) == set(HISTOGRAM_KEYS)
    assert all(frame.empty for frame in bundle.histograms.values())
    assert_frame_equal(transactions, before[0])
    assert_frame_equal(features, before[1])


def test_eda_bundle_rejects_incomplete_customer_features(
    eda_transactions, eda_split, eda_features
) -> None:
    with pytest.raises(ValueError, match="customer feature column"):
        build_eda_bundle(eda_transactions, eda_split, eda_features.drop(columns="return_rate"))


def test_eda_bundle_does_not_mutate_inputs(eda_transactions, eda_split, eda_features) -> None:
    transactions = eda_transactions.copy(deep=True)
    purchases = eda_split.purchases.copy(deep=True)
    returns = eda_split.returns.copy(deep=True)
    features = eda_features.copy(deep=True)
    build_eda_bundle(eda_transactions, eda_split, eda_features)
    assert_frame_equal(eda_transactions, transactions)
    assert_frame_equal(eda_split.purchases, purchases)
    assert_frame_equal(eda_split.returns, returns)
    assert_frame_equal(eda_features, features)


def test_pipeline_bundle_exposes_consistent_eda(analysis_bundle: AnalysisBundle) -> None:
    eda = analysis_bundle.eda
    assert eda.overview.row_count == analysis_bundle.metadata.raw_transaction_count
    purchases = eda.purchase_return.set_index("scope").loc["Eligible purchases", "rows"]
    assert int(purchases) == analysis_bundle.metadata.eligible_transaction_count
    assert eda.monthly_activity["revenue"].sum() == pytest.approx(
        analysis_bundle.metadata.monetary_total
    )
    assert int(eda.repeat_breakdown["customer_count"].sum()) == (
        analysis_bundle.metadata.customer_count
    )
    assert int(eda.histograms["recency_days"]["count"].sum()) == (
        analysis_bundle.metadata.customer_count
    )
    assert not eda.observations.empty


def test_production_pipeline_propagates_two_sheet_provenance(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig, tmp_path: Path
) -> None:
    source = app_transactions.rename(
        columns={canonical: original for original, canonical in SOURCE_TO_CANONICAL.items()}
    )
    workbook = tmp_path / "online_retail_II.xlsx"
    split_at = len(source) // 2
    with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
        source.iloc[:split_at].to_excel(writer, sheet_name=EXPECTED_SHEETS[0], index=False)
        source.iloc[split_at:].to_excel(writer, sheet_name=EXPECTED_SHEETS[1], index=False)

    bundle = run_analysis(workbook, config=app_config)

    sheets = bundle.eda.overview.sheet_summary
    assert sheets["sheet"].tolist() == list(EXPECTED_SHEETS)
    assert int(sheets["rows"].sum()) == len(app_transactions)
    coverage = bundle.eda.observations.set_index("metric").loc["Transaction rows"]
    assert "2 sheets" in coverage["observation"]


def test_analysis_bundle_round_trips_for_caching(analysis_bundle: AnalysisBundle) -> None:
    restored = pickle.loads(pickle.dumps(analysis_bundle))
    assert_frame_equal(restored.eda.monthly_activity, analysis_bundle.eda.monthly_activity)
    assert_frame_equal(restored.eda.product_summary, analysis_bundle.eda.product_summary)
    assert restored.eda.observations["value"].tolist() == (
        analysis_bundle.eda.observations["value"].tolist()
    )


def test_build_observations_requires_measured_frames(eda_bundle) -> None:
    rebuilt = build_observations(
        overview=eda_bundle.overview,
        report=split_transactions(
            pd.DataFrame(columns=TRANSACTION_COLUMNS)
        ).report,
        features=pd.DataFrame(columns=CUSTOMER_FEATURE_COLUMNS),
        repeat=eda_bundle.repeat_breakdown.iloc[:0],
        lifecycle=eda_bundle.lifecycle_breakdown.iloc[:0],
        country_summary=eda_bundle.country_summary.iloc[:0],
        product_summary=eda_bundle.product_summary.iloc[:0],
        return_breakdown=eda_bundle.return_breakdown.iloc[:0],
    )
    assert rebuilt["area"].tolist() == ["Coverage", "Coverage"]
