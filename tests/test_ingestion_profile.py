from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.app.pipeline import DEFAULT_ANALYSIS_CONFIG, AnalysisConfig, run_analysis
from cbsi.config import (
    DEFAULT_INDUSTRY_PROFILE,
    ONLINE_RETAIL_II_PROFILE,
    RETAIL_BASE_PROFILE,
    ColumnRename,
    IndustryProfile,
    SourceAdapterSpec,
)
from cbsi.data.ingestion import SOURCE_TO_CANONICAL, load_transactions, load_workbook
from cbsi.data.schema import TRANSACTION_COLUMNS

# Canonical column -> deliberately different source header, so a passing test can only be
# explained by the loader consuming the profile adapter's mapping rather than the defaults.
CUSTOM_SOURCE_COLUMNS: dict[str, str] = {
    "invoice_no": "Src Invoice",
    "stock_code": "Src StockCode",
    "description": "Src Description",
    "quantity": "Src Quantity",
    "invoice_date": "Src InvoiceDate",
    "unit_price": "Src Price",
    "customer_id": "Src Customer ID",
    "country": "Src Country",
}

CUSTOM_SHEETS: tuple[str, str] = ("Sheet One", "Sheet Two")

FIRST_ROWS: list[list[object]] = [
    [1, "A1", "Product A", 2, "2020-01-01 10:00:00", 1.5, 100, "United Kingdom"],
    [2, "B2", "Product B", 3, "2020-01-02 11:00:00", 2.0, 101, "France"],
]
SECOND_ROWS: list[list[object]] = [
    [3, "C3", "Product C", 4, "2020-02-01 09:00:00", 2.5, 102, "Germany"],
]


def _canonical_frame(rows: list[list[object]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=list(TRANSACTION_COLUMNS))


def _default_source_frame(frame: pd.DataFrame) -> pd.DataFrame:
    canonical_to_source = {canonical: source for source, canonical in SOURCE_TO_CANONICAL.items()}
    return frame.rename(columns=canonical_to_source)


def _custom_source_frame(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rename(columns=CUSTOM_SOURCE_COLUMNS)


def _write_workbook(path: Path, sheets: dict[str, pd.DataFrame]) -> Path:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for sheet_name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=sheet_name, index=False)
    return path


def _custom_adapter() -> SourceAdapterSpec:
    return SourceAdapterSpec(
        kind="excel",
        expected_sheets=CUSTOM_SHEETS,
        column_mapping=tuple(
            ColumnRename(source_name=source, canonical_name=canonical)
            for canonical, source in CUSTOM_SOURCE_COLUMNS.items()
        ),
        description="Custom test adapter with renamed sheets and source headers.",
    )


def _custom_profile() -> IndustryProfile:
    return replace(ONLINE_RETAIL_II_PROFILE, source_adapters=(_custom_adapter(),))


@pytest.fixture
def custom_workbook(tmp_path: Path) -> Path:
    return _write_workbook(
        tmp_path / "custom.xlsx",
        {
            CUSTOM_SHEETS[0]: _custom_source_frame(_canonical_frame(FIRST_ROWS)),
            CUSTOM_SHEETS[1]: _custom_source_frame(_canonical_frame(SECOND_ROWS)),
        },
    )


@pytest.fixture
def default_workbook(tmp_path: Path) -> Path:
    return _write_workbook(
        tmp_path / "default.xlsx",
        {
            "Year 2009-2010": _default_source_frame(_canonical_frame(FIRST_ROWS)),
            "Year 2010-2011": _default_source_frame(_canonical_frame(SECOND_ROWS)),
        },
    )


def test_analysis_config_defaults_to_default_profile() -> None:
    assert DEFAULT_ANALYSIS_CONFIG.profile is DEFAULT_INDUSTRY_PROFILE
    assert AnalysisConfig().profile is DEFAULT_INDUSTRY_PROFILE


def test_analysis_config_retains_explicit_profile() -> None:
    config = AnalysisConfig(profile=ONLINE_RETAIL_II_PROFILE)
    assert config.profile is ONLINE_RETAIL_II_PROFILE


def test_profile_reaches_the_ingestion_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    import cbsi.app.pipeline as pipeline

    captured: dict[str, object] = {}

    class _Stop(Exception):
        pass

    def spy(path: object, *, profile: object = None) -> object:
        captured["profile"] = profile
        raise _Stop

    monkeypatch.setattr(pipeline, "load_workbook", spy)

    with pytest.raises(_Stop):
        pipeline.run_analysis("ignored.xlsx")
    assert captured["profile"] is DEFAULT_INDUSTRY_PROFILE

    with pytest.raises(_Stop):
        pipeline.run_analysis(
            "ignored.xlsx", config=AnalysisConfig(profile=ONLINE_RETAIL_II_PROFILE)
        )
    assert captured["profile"] is ONLINE_RETAIL_II_PROFILE


def test_custom_profile_drives_sheets_mapping_and_order(custom_workbook: Path) -> None:
    transactions = load_transactions(custom_workbook, profile=_custom_profile())

    assert tuple(transactions.columns) == TRANSACTION_COLUMNS
    assert transactions["invoice_no"].tolist() == [1, 2, 3]
    assert transactions["customer_id"].tolist() == [100, 101, 102]


def test_sheet_summary_uses_configured_sheet_names(custom_workbook: Path) -> None:
    loaded = load_workbook(custom_workbook, profile=_custom_profile())

    assert loaded.sheet_summary["sheet"].tolist() == list(CUSTOM_SHEETS)
    assert loaded.sheet_summary["rows"].tolist() == [len(FIRST_ROWS), len(SECOND_ROWS)]


def test_custom_profile_rejects_workbook_with_wrong_sheets(default_workbook: Path) -> None:
    with pytest.raises(ValueError, match="missing expected sheet"):
        load_workbook(default_workbook, profile=_custom_profile())


def test_custom_mapping_rejects_missing_source_column(tmp_path: Path) -> None:
    first = _custom_source_frame(_canonical_frame(FIRST_ROWS)).drop(columns=["Src Price"])
    second = _custom_source_frame(_canonical_frame(SECOND_ROWS))
    workbook = _write_workbook(
        tmp_path / "missing_column.xlsx",
        {CUSTOM_SHEETS[0]: first, CUSTOM_SHEETS[1]: second},
    )

    with pytest.raises(ValueError, match="missing expected column"):
        load_workbook(workbook, profile=_custom_profile())


def test_profile_without_excel_adapter_fails_clearly(default_workbook: Path) -> None:
    with pytest.raises(ValueError, match="exactly one 'excel'"):
        load_workbook(default_workbook, profile=RETAIL_BASE_PROFILE)


def test_profile_with_non_excel_adapter_fails_clearly(default_workbook: Path) -> None:
    csv_adapter = SourceAdapterSpec(
        kind="csv",
        expected_sheets=("Year 2009-2010", "Year 2010-2011"),
        column_mapping=tuple(
            ColumnRename(source_name=source, canonical_name=canonical)
            for source, canonical in SOURCE_TO_CANONICAL.items()
        ),
        description="Unsupported non-Excel adapter for the workbook loader.",
    )
    profile = replace(ONLINE_RETAIL_II_PROFILE, source_adapters=(csv_adapter,))

    with pytest.raises(ValueError, match="exactly one 'excel'"):
        load_workbook(default_workbook, profile=profile)


def test_required_fields_mismatch_fails_clearly(default_workbook: Path) -> None:
    incompatible = replace(ONLINE_RETAIL_II_PROFILE, required_fields=TRANSACTION_COLUMNS[:-1])

    with pytest.raises(ValueError, match="required_fields"):
        load_workbook(default_workbook, profile=incompatible)


def test_required_fields_order_must_match_canonical_schema(default_workbook: Path) -> None:
    incompatible = replace(
        ONLINE_RETAIL_II_PROFILE,
        required_fields=tuple(reversed(TRANSACTION_COLUMNS)),
    )

    with pytest.raises(ValueError, match="required_fields"):
        load_workbook(default_workbook, profile=incompatible)


def test_default_ingestion_matches_explicit_default_profile(default_workbook: Path) -> None:
    implicit = load_workbook(default_workbook).transactions
    explicit = load_workbook(default_workbook, profile=DEFAULT_INDUSTRY_PROFILE).transactions
    online = load_workbook(default_workbook, profile=ONLINE_RETAIL_II_PROFILE).transactions

    assert tuple(implicit.columns) == TRANSACTION_COLUMNS
    assert_frame_equal(implicit, explicit)
    assert_frame_equal(implicit, online)


def test_default_profile_preserves_missing_sheet_error(tmp_path: Path) -> None:
    workbook = _write_workbook(
        tmp_path / "one_sheet.xlsx",
        {"Year 2009-2010": _default_source_frame(_canonical_frame(FIRST_ROWS))},
    )

    with pytest.raises(ValueError, match="missing expected sheet"):
        load_workbook(workbook)


def test_default_profile_preserves_missing_column_error(tmp_path: Path) -> None:
    incomplete = _canonical_frame(FIRST_ROWS).drop(columns=["unit_price"])
    incomplete = _default_source_frame(incomplete)
    workbook = _write_workbook(
        tmp_path / "missing_source_column.xlsx",
        {
            "Year 2009-2010": incomplete,
            "Year 2010-2011": _default_source_frame(_canonical_frame(SECOND_ROWS)),
        },
    )

    with pytest.raises(ValueError, match="missing expected column"):
        load_workbook(workbook)


def test_run_analysis_uses_profile_adapter_end_to_end(
    app_transactions: pd.DataFrame, app_config: AnalysisConfig, tmp_path: Path
) -> None:
    frame = _custom_source_frame(app_transactions)
    midpoint = len(frame) // 2
    workbook = _write_workbook(
        tmp_path / "app_custom.xlsx",
        {CUSTOM_SHEETS[0]: frame.iloc[:midpoint], CUSTOM_SHEETS[1]: frame.iloc[midpoint:]},
    )
    config = replace(app_config, profile=_custom_profile())

    bundle = run_analysis(workbook, config=config)

    assert bundle.config.profile is config.profile
    assert bundle.metadata.raw_transaction_count == len(app_transactions)
    assert bundle.metadata.eligible_transaction_count == len(app_transactions)
