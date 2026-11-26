"""Opt-in integration test against the canonical full Online Retail II workbook.

The normal suite must never depend on a local workbook. Run this module explicitly:
    $env:CBSI_REAL_WORKBOOK = (Resolve-Path "data\\raw\\online_retail_II.xlsx")
    python -m pytest tests/test_real_workbook.py -q
Without the environment variable every test below is skipped.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from cbsi.app.pipeline import AnalysisBundle, run_analysis
from cbsi.churn.analysis import ABOVE_THRESHOLD_CATEGORY, BELOW_THRESHOLD_CATEGORY
from cbsi.profiling.insights import PRIORITIES, STRATEGY_CATEGORIES
from cbsi.profiling.kpis import KPI_REGISTRY, kpi_frame
from cbsi.profiling.segments import NOISE_CLUSTER

WORKBOOK_ENV = "CBSI_REAL_WORKBOOK"
EXPECTED_SHA256 = "bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980"

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        not os.environ.get(WORKBOOK_ENV),
        reason=f"set {WORKBOOK_ENV} to the canonical workbook to run this test",
    ),
]


def _workbook_path() -> Path:
    return Path(os.environ[WORKBOOK_ENV])


@pytest.fixture(scope="module")
def bundle() -> AnalysisBundle:
    path = _workbook_path()
    assert path.is_file(), f"{WORKBOOK_ENV} does not point to a file: {path}"
    return run_analysis(path)


def test_workbook_hash_is_canonical() -> None:
    digest = hashlib.sha256()
    with _workbook_path().open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    assert digest.hexdigest() == EXPECTED_SHA256


def test_ingestion_counts_reconcile(bundle: AnalysisBundle) -> None:
    metadata = bundle.metadata
    quality = metadata.quality

    assert metadata.raw_transaction_count == 1_067_371
    assert metadata.eligible_transaction_count == 779_425
    assert metadata.raw_customer_count == 5_942
    assert metadata.customer_count == 5_878
    assert metadata.invoice_count == 36_969
    assert metadata.monetary_total == pytest.approx(17_374_804.268, rel=1e-6)
    assert metadata.total_quantity == pytest.approx(10_513_952.0, rel=1e-9)
    assert metadata.average_order_value == pytest.approx(469.9830741432, rel=1e-6)

    assert quality.input_rows == metadata.raw_transaction_count
    assert quality.eligible_purchase_rows == metadata.eligible_transaction_count
    assert quality.duplicate_rows == 34_335
    assert quality.missing_customer_rows == 235_151
    assert quality.return_rows == 18_390
    assert quality.invalid_price_rows == 70
    assert quality.unusable_return_rows <= quality.return_rows

    top_level = (
        quality.duplicate_rows
        + quality.missing_customer_rows
        + quality.return_rows
        + quality.invalid_date_rows
        + quality.invalid_quantity_rows
        + quality.invalid_price_rows
        + quality.eligible_purchase_rows
    )
    assert top_level == quality.input_rows
    assert metadata.excluded_transaction_count == quality.excluded_rows
    assert quality.excluded_rows + quality.eligible_purchase_rows == quality.input_rows


def test_segmentation_assignment_coverage(bundle: AnalysisBundle) -> None:
    current = bundle.current
    selected = current.selection.selected
    profiles = current.profiles

    assert selected.model == "kmeans"
    assert selected.n_clusters == 2
    assert selected.total_customers == bundle.metadata.customer_count
    assert selected.assigned_customers == bundle.metadata.customer_count
    assert selected.noise_points == 0

    assert profiles.total_customers == bundle.metadata.customer_count
    assert profiles.assigned_customers == bundle.metadata.customer_count
    assert profiles.noise_count == 0
    assert int(profiles.summary["customer_count"].sum()) == profiles.total_customers
    assert sorted(int(cluster) for cluster in profiles.summary["cluster"]) == [0, 1]
    assert float(profiles.summary["customer_share"].sum()) == pytest.approx(1.0)

    insights = current.insights
    assert list(insights["cluster"]) == [int(cluster) for cluster in profiles.summary["cluster"]]
    assert set(insights["strategy_category"]).issubset(STRATEGY_CATEGORIES)
    assert set(insights["priority"]).issubset(PRIORITIES)
    recommended_kpis = {key for keys in insights["recommended_kpis"] for key in keys}
    assert recommended_kpis.issubset(KPI_REGISTRY)


def test_historical_and_churn_reconcile(bundle: AnalysisBundle) -> None:
    test_cohort = bundle.churn_split.test.customer_count
    historical = bundle.historical

    assert historical.profiles.total_customers == test_cohort
    assert historical.selection.selected.assigned_customers + historical.profiles.noise_count == (
        test_cohort
    )
    assert int(bundle.segment_churn["customer_count"].sum()) == test_cohort
    assert bundle.segment_churn["cluster"].is_unique

    decision = bundle.churn_decision
    assert decision.calibrated is True
    assert 0.0 < decision.threshold < 1.0
    assert bundle.churn_selection.selected.model_name == "gradient_boosting"

    predictions = bundle.predictions
    assert len(predictions) == test_cohort
    assert predictions["churn_probability"].between(0.0, 1.0, inclusive="both").all()
    matrix = bundle.test_metrics.confusion_matrix
    assert sum(sum(row) for row in matrix) == test_cohort

    distribution = bundle.decision_distribution.set_index("decision_category")
    assert set(distribution.index) == {ABOVE_THRESHOLD_CATEGORY, BELOW_THRESHOLD_CATEGORY}
    assert int(distribution["count"].sum()) == test_cohort

    assert len(bundle.temporal_summary) == 3
    assert len(bundle.customer_overlap) == 3


def test_kpi_registry_structure() -> None:
    frame = kpi_frame()
    assert len(KPI_REGISTRY) == 17
    assert len(frame) == 17
    assert frame["display_name"].str.len().gt(0).all()
    assert frame["formula"].str.len().gt(0).all()
    assert frame["limitations"].str.len().gt(0).all()
    assert set(frame["status"]) == {"computed from workbook", "future measurement"}


def test_noise_reconciliation(bundle: AnalysisBundle) -> None:
    noise_rows = bundle.segment_churn.loc[bundle.segment_churn["cluster"].eq(NOISE_CLUSTER)]
    if bundle.current.profiles.noise_count:
        assert len(noise_rows) == 1
        assert int(noise_rows["customer_count"].iloc[0]) == bundle.current.profiles.noise_count
    else:
        assert noise_rows.empty
