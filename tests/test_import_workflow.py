from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from cbsi.app.pipeline import DEFAULT_ANALYSIS_CONFIG, AnalysisConfig, analyze_transactions
from cbsi.config import DEFAULT_INDUSTRY_PROFILE
from cbsi.data.import_workflow import (
    EXTERNAL_LINE_ID_FIELD,
    ColumnChoice,
    ImportValidationError,
    build_import_preview,
    inspect_source,
    source_reference,
    suggest_mappings,
    validation_entries,
)
from cbsi.data.ingestion import SOURCE_TO_CANONICAL, load_workbook
from cbsi.data.line_identity import build_canonical_line_identity_sidecar
from cbsi.data.provenance import (
    MappingEntry,
    WarningAcknowledgement,
    canonical_json,
    create_analysis_run,
    create_import_manifest,
)
from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.preprocessing.transactions import split_transactions

CSV_CONTENT = (
    b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
    b"001,A1,Product A,2,2021-01-01 10:00:00,1.50,0007,United Kingdom\n"
    b"002,A2,Product B,1,2021-01-02 11:00:00,3.00,0008,France\n"
)


def _choices(inspection, selected: tuple[str, ...] | None = None) -> tuple[ColumnChoice, ...]:
    suggestions, _ = suggest_mappings(inspection, selected_datasets=selected)
    return tuple(
        ColumnChoice(item.source_column, item.target_field)
        for item in suggestions
        if item.target_field is not None
    )


def _preview():
    inspection = inspect_source(CSV_CONTENT, "orders.csv")
    selected = ("orders.csv",)
    preview = build_import_preview(
        CSV_CONTENT,
        inspection,
        selected,
        _choices(inspection, selected),
    )
    return inspection, selected, preview


def test_csv_inspection_and_preview_preserve_identifier_strings() -> None:
    inspection, _, preview = _preview()

    assert inspection.kind == "csv"
    assert inspection.encoding == "utf-8-sig"
    assert inspection.delimiter == ","
    assert len(inspection.tables[0].sample) == 2
    assert preview.transactions["invoice_no"].tolist() == ["001", "002"]
    assert preview.transactions["customer_id"].tolist() == ["0007", "0008"]
    assert preview.quality.input_rows == 2
    assert preview.quality.eligible_purchase_rows == 2
    assert ("eligible_purchase_rows", 2) in preview.row_accounting
    assert any(finding.rule_id == "currency_unknown" for finding in preview.findings)


def test_import_preview_requires_all_required_fields_and_unique_targets() -> None:
    inspection = inspect_source(CSV_CONTENT, "orders.csv")
    selected = ("orders.csv",)
    choices = _choices(inspection, selected)

    with pytest.raises(ValueError, match="unmapped"):
        build_import_preview(
            CSV_CONTENT,
            inspection,
            selected,
            tuple(choice for choice in choices if choice.target_field != "country"),
        )

    duplicate = (*choices, ColumnChoice("Description", "invoice_no"))
    with pytest.raises(ValueError, match="assigned only once"):
        build_import_preview(CSV_CONTENT, inspection, selected, duplicate)


def test_inspection_fingerprint_prevents_importing_changed_bytes() -> None:
    inspection = inspect_source(CSV_CONTENT, "orders.csv")

    with pytest.raises(ValueError, match="source changed"):
        build_import_preview(
            CSV_CONTENT + b"\n",
            inspection,
            ("orders.csv",),
            _choices(inspection, ("orders.csv",)),
        )


def test_mapping_suggestions_flag_competing_source_columns() -> None:
    content = (
        b"Invoice,InvoiceNo,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b"1,1,A1,Product,2,2021-01-01,1.5,7,UK\n"
    )
    inspection = inspect_source(content, "competing.csv")
    suggestions, ambiguities = suggest_mappings(
        inspection, selected_datasets=("competing.csv",)
    )

    assert any("Multiple source columns suggest 'invoice_no'" in item for item in ambiguities)
    assert len([item for item in suggestions if item.target_field == "invoice_no"]) == 2


def test_user_supplied_country_constant_is_explicit_and_recordable() -> None:
    content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID\n"
        b"001,A1,Product A,2,2021-01-01,1.50,0007\n"
    )
    inspection = inspect_source(content, "single_country.csv")
    selected = ("single_country.csv",)
    choices = (
        *_choices(inspection, selected),
        ColumnChoice("", "country", constant_value="United Kingdom"),
    )

    preview = build_import_preview(content, inspection, selected, choices)

    assert preview.transactions["country"].tolist() == ["United Kingdom"]
    country_mapping = next(item for item in preview.mapping if item.target_field == "country")
    assert country_mapping.origin == "constant"
    assert country_mapping.constant_value == "United Kingdom"


def test_user_constants_cannot_fabricate_customer_identity() -> None:
    content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Country\n"
        b"001,A1,Product A,2,2021-01-01,1.50,United Kingdom\n"
    )
    inspection = inspect_source(content, "missing_customer.csv")
    selected = ("missing_customer.csv",)
    choices = (
        *_choices(inspection, selected),
        ColumnChoice("", "customer_id", constant_value="one-customer"),
    )

    with pytest.raises(ValueError, match="cannot replace source values"):
        build_import_preview(content, inspection, selected, choices)


def test_entirely_unparseable_required_numeric_field_blocks_preview() -> None:
    content = CSV_CONTENT.replace(b",2,2021", b",many,2021").replace(
        b",1,2021", b",several,2021"
    )
    inspection = inspect_source(content, "bad_quantity.csv")
    selected = ("bad_quantity.csv",)

    with pytest.raises(ValueError, match="No non-empty values could be converted"):
        build_import_preview(
            content,
            inspection,
            selected,
            _choices(inspection, selected),
        )


def test_all_empty_required_numeric_field_blocks_preview_with_counts() -> None:
    content = CSV_CONTENT.replace(b",2,2021", b",,2021").replace(
        b",1,2021", b",,2021"
    )
    inspection = inspect_source(content, "empty_quantity.csv")
    selected = ("empty_quantity.csv",)

    with pytest.raises(
        ValueError,
        match=r"quantity \(converted=0, failed=0, empty=2\)",
    ):
        build_import_preview(
            content,
            inspection,
            selected,
            _choices(inspection, selected),
        )


def test_duplicate_identity_is_checked_before_type_conversion() -> None:
    content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b"001,A1,Product A,2,2021-01-01,1.50,0007,United Kingdom\n"
        b"001,A1,Product A,2.0,2021-01-01,1.5,0007,United Kingdom\n"
    )
    inspection = inspect_source(content, "equivalent_values.csv")
    selected = ("equivalent_values.csv",)
    preview = build_import_preview(
        content,
        inspection,
        selected,
        _choices(inspection, selected),
    )

    assert preview.transactions.duplicated().sum() == 1
    assert preview.duplicate_source.duplicated().sum() == 0
    assert preview.quality.duplicate_rows == 0
    assert preview.quality.eligible_purchase_rows == 2


def test_excel_inspection_lists_sheets_and_requires_selection() -> None:
    workbook = BytesIO()
    frame = pd.DataFrame(
        {
            "Invoice": ["001"],
            "StockCode": ["A1"],
            "Description": ["Product"],
            "Quantity": [1],
            "InvoiceDate": ["2021-01-01"],
            "Price": [1.5],
            "Customer ID": ["0001"],
            "Country": ["UK"],
        }
    )
    with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Orders", index=False)
    inspection = inspect_source(workbook.getvalue(), "orders.xlsx")

    assert inspection.kind == "excel"
    assert tuple(table.name for table in inspection.tables) == ("Orders",)
    with pytest.raises(ValueError, match="Select at least one worksheet"):
        suggest_mappings(inspection)
    preview = build_import_preview(
        workbook.getvalue(),
        inspection,
        ("Orders",),
        _choices(inspection, ("Orders",)),
    )
    assert preview.quality.input_rows == 1


def test_online_retail_excel_preview_matches_existing_adapter(tmp_path) -> None:
    rows = [
        ["I-1", "A1", "Product A", 2, "2021-01-01 10:00:00", 1.5, 7, "UK"],
        ["I-1", "A1", "Product A", 2, "2021-01-01 10:00:00", 1.5, 7, "UK"],
        ["C-2", "A2", "Product B", -1, "2021-01-02 11:00:00", 3.0, 8, "UK"],
    ]
    source = pd.DataFrame(
        rows,
        columns=[column for column in SOURCE_TO_CANONICAL],
    )
    workbook_path = tmp_path / "retail.xlsx"
    second_sheet = source.iloc[2:].copy()
    second_sheet.loc[:, "Invoice"] = "C-3"
    with pd.ExcelWriter(workbook_path, engine="openpyxl") as writer:
        source.to_excel(writer, sheet_name="Year 2009-2010", index=False)
        second_sheet.to_excel(writer, sheet_name="Year 2010-2011", index=False)
    content = workbook_path.read_bytes()
    inspection = inspect_source(content, workbook_path.name)
    selected = DEFAULT_INDUSTRY_PROFILE.source_adapters[0].expected_sheets
    preview = build_import_preview(
        content,
        inspection,
        selected,
        _choices(inspection, selected),
    )

    expected = load_workbook(workbook_path).transactions
    from pandas.testing import assert_frame_equal

    assert_frame_equal(preview.transactions, expected)
    assert preview.quality.duplicate_rows == 1


def test_manifest_identity_is_deterministic_and_tracks_mapping_and_parsing() -> None:
    inspection, selected, preview = _preview()
    source = source_reference(inspection)
    acknowledgements = tuple(
        WarningAcknowledgement(item.rule_id, item.affected_rows, "2026-01-01T00:00:00+00:00")
        for item in preview.warnings
    )
    manifest_args = {
        "source": source,
        "dataset_selection": selected,
        "source_columns": preview.source_columns,
        "mapping": preview.mapping,
        "parsing_config": preview.parsing_config,
        "validation_results": validation_entries(preview),
        "acknowledged_warnings": acknowledgements,
        "cleaning_transformations": ("profile duplicate policy", "canonical type conversion"),
        "row_accounting": preview.row_accounting,
        "row_diagnostics": preview.row_diagnostics,
        "canonical_schema_version": "cbsi-canonical/1.0.0",
        "industry_config_version": "retail.online_retail_ii/1.0.0",
    }

    first = create_import_manifest(**manifest_args, imported_at="2026-01-01T00:00:00+00:00")
    second = create_import_manifest(**manifest_args, imported_at="2026-01-02T00:00:00+00:00")
    changed = create_import_manifest(
        **{
            **manifest_args,
            "parsing_config": (*preview.parsing_config, ("trim_text", "true")),
        }
    )

    assert first.identity_key == second.identity_key
    assert first.mapping_digest == second.mapping_digest
    assert first.parsing_digest != changed.parsing_digest
    assert first.identity_key != changed.identity_key
    assert first.imported_at != second.imported_at
    with pytest.raises(FrozenInstanceError):
        first.import_id = "changed"
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_mapping_digest_tracks_confirmed_mapping_not_suggestion_metadata() -> None:
    inspection, selected, preview = _preview()
    manifest_args = {
        "source": source_reference(inspection),
        "dataset_selection": selected,
        "source_columns": preview.source_columns,
        "mapping": preview.mapping,
        "parsing_config": preview.parsing_config,
        "validation_results": validation_entries(preview),
        "acknowledged_warnings": (),
        "cleaning_transformations": (),
        "row_accounting": preview.row_accounting,
        "row_diagnostics": preview.row_diagnostics,
        "canonical_schema_version": "cbsi-canonical/1.0.0",
        "industry_config_version": "retail.online_retail_ii/1.0.0",
    }

    def manifest_with_mapping(mapping: tuple[MappingEntry, ...]):
        return create_import_manifest(**{**manifest_args, "mapping": mapping})

    original = manifest_with_mapping(preview.mapping)
    first = preview.mapping[0]
    changed_suggestion = replace(
        first,
        confidence=0.25,
        suggested_field="country",
        evidence=("Different recognition evidence.",),
    )
    metadata_only = manifest_with_mapping((changed_suggestion, *preview.mapping[1:]))

    assert metadata_only.mapping[0] == changed_suggestion
    assert metadata_only.mapping_digest == original.mapping_digest
    assert metadata_only.identity_key == original.identity_key

    for changed_entry in (
        replace(first, target_field="country"),
        replace(first, origin="manual"),
    ):
        changed = manifest_with_mapping((changed_entry, *preview.mapping[1:]))
        assert changed.mapping_digest != original.mapping_digest
        assert changed.identity_key != original.identity_key

    country_index = next(
        index for index, entry in enumerate(preview.mapping) if entry.target_field == "country"
    )
    constant = MappingEntry(
        source_column=None,
        target_field="country",
        origin="constant",
        confidence=None,
        suggested_field=None,
        evidence=("User-supplied country constant.",),
        constant_value="United Kingdom",
    )
    constant_mapping = (
        *preview.mapping[:country_index],
        constant,
        *preview.mapping[country_index + 1 :],
    )
    changed_constant = replace(constant, constant_value="France")
    changed_constant_mapping = (
        *constant_mapping[:country_index],
        changed_constant,
        *constant_mapping[country_index + 1 :],
    )
    original_constant = manifest_with_mapping(constant_mapping)
    changed_constant_manifest = manifest_with_mapping(changed_constant_mapping)
    assert changed_constant_manifest.mapping_digest != original_constant.mapping_digest
    assert changed_constant_manifest.identity_key != original_constant.identity_key


def _line_identity_transactions() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "invoice_no": ["I-1", "I-1", "I-1", "I-2"],
            "stock_code": ["A-1", "A-1", "B-1", "A-1"],
            "description": ["Repeated line", "Repeated line", "Other line", "Repeated line"],
            "quantity": [2, 2, 1, 2],
            "invoice_date": pd.to_datetime(
                ["2021-01-01", "2021-01-01", "2021-01-01", "2021-01-02"]
            ),
            "unit_price": [1.5, 1.50, 2.0, 1.5],
            "customer_id": ["C-1", "C-1", "C-1", "C-1"],
            "country": ["UK", "UK", "UK", "UK"],
        }
    )


def test_line_identity_is_deterministic_and_distinguishes_repeated_lines() -> None:
    transactions = _line_identity_transactions()

    original = transactions.copy(deep=True)
    first = build_canonical_line_identity_sidecar("a" * 64, transactions)
    second = build_canonical_line_identity_sidecar("a" * 64, transactions.copy())

    assert first == second
    assert len(first.line_ids) == len(transactions)
    assert first.line_ids[0] != first.line_ids[1]
    assert first.line_id_sources[0] == "generated_business_key"
    assert first.occurrence_indices[:2] == (0, 1)
    assert len(set(first.line_ids)) == len(transactions)
    pd.testing.assert_frame_equal(transactions, original)


def test_line_identity_multiset_is_stable_when_source_rows_reorder() -> None:
    transactions = _line_identity_transactions()
    reordered = transactions.iloc[[3, 2, 1, 0]].reset_index(drop=True)

    def line_ids_by_business_key(frame: pd.DataFrame) -> dict[tuple[object, ...], list[str]]:
        sidecar = build_canonical_line_identity_sidecar("b" * 64, frame)
        grouped: dict[tuple[object, ...], list[str]] = {}
        for row, identity in zip(
            frame.itertuples(index=False),
            sidecar.iter_rows(),
            strict=True,
        ):
            key = (row.invoice_no, row.stock_code, row.description, row.quantity, row.unit_price)
            grouped.setdefault(key, []).append(identity.line_id)
        return {key: sorted(line_ids) for key, line_ids in grouped.items()}

    assert line_ids_by_business_key(transactions) == line_ids_by_business_key(reordered)


def test_line_identity_is_scoped_to_import_and_transaction() -> None:
    transactions = _line_identity_transactions()

    first_scope = build_canonical_line_identity_sidecar("c" * 64, transactions)
    another_scope = build_canonical_line_identity_sidecar("d" * 64, transactions)

    assert set(first_scope.line_ids).isdisjoint(another_scope.line_ids)
    assert first_scope.line_ids[0] != first_scope.line_ids[3]


def test_source_line_ids_are_namespaced_and_duplicates_within_transaction_block() -> None:
    transactions = _line_identity_transactions()
    identities = build_canonical_line_identity_sidecar(
        "e" * 64,
        transactions,
        external_line_ids=("1", "2", "3", "1"),
    )

    assert set(identities.line_id_sources) == {"source_namespaced"}
    assert identities.external_line_ids[0] == identities.external_line_ids[3] == "1"
    assert identities.line_ids[0] != identities.line_ids[3]
    reordered_subset = transactions.iloc[[3, 0]].reset_index(drop=True)
    resolved_subset = identities.identities_for(
        reordered_subset,
        external_line_ids=("1", "1"),
    )
    assert tuple(identity.line_id for identity in resolved_subset) == (
        identities.line_ids[3],
        identities.line_ids[0],
    )

    with pytest.raises(ValueError, match="Duplicate source line ID within transaction"):
        build_canonical_line_identity_sidecar(
            "e" * 64,
            transactions,
            external_line_ids=("duplicate", "duplicate", "3", "4"),
        )


def test_import_mapping_retains_optional_source_line_ids_and_rejects_collisions() -> None:
    content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country,Line ID\n"
        b"I-1,A1,Product A,2,2021-01-01,1.50,0007,UK,1\n"
        b"I-2,A2,Product B,1,2021-01-02,3.00,0008,France,1\n"
    )
    inspection = inspect_source(content, "line_ids.csv")
    selected = ("line_ids.csv",)
    choices = (
        *_choices(inspection, selected),
        ColumnChoice("Line ID", EXTERNAL_LINE_ID_FIELD),
    )

    preview = build_import_preview(content, inspection, selected, choices)

    assert preview.external_line_ids == ("1", "1")
    assert preview.transactions.columns.tolist() == list(TRANSACTION_COLUMNS)
    mapping = next(item for item in preview.mapping if item.target_field == EXTERNAL_LINE_ID_FIELD)
    assert mapping.source_column == "Line ID"

    duplicate_content = content.replace(
        b"I-2,A2,Product B,1,2021-01-02,3.00,0008,France,1",
        b"I-1,A2,Product B,1,2021-01-02,3.00,0008,France,1",
    )
    duplicate_inspection = inspect_source(duplicate_content, "duplicate_line_ids.csv")
    duplicate_selected = ("duplicate_line_ids.csv",)
    duplicate_choices = (
        *_choices(duplicate_inspection, duplicate_selected),
        ColumnChoice("Line ID", EXTERNAL_LINE_ID_FIELD),
    )
    with pytest.raises(ValueError, match="Duplicate source line ID within transaction"):
        build_import_preview(
            duplicate_content,
            duplicate_inspection,
            duplicate_selected,
            duplicate_choices,
        )


def test_import_preview_surfaces_canonical_entity_warnings_before_confirmation() -> None:
    content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b"I-1,A1,Product A,2,2021-01-01 10:00,1.50,0007,UK\n"
        b"I-1,A1,Product A revised,1,2021-01-01 09:00,2.00,0007,UK\n"
    )
    inspection = inspect_source(content, "canonical_warnings.csv")
    selected = ("canonical_warnings.csv",)
    preview = build_import_preview(
        content,
        inspection,
        selected,
        _choices(inspection, selected),
    )

    canonical = preview.canonical_commerce
    identity = preview.line_identity
    assert canonical is not None
    assert identity is not None
    assert canonical.import_id == identity.import_id
    assert {finding.rule_id for finding in preview.warnings} >= {
        "transaction_timestamp_conflict",
        "product_description_conflict",
    }
    assert canonical.transactions["transaction_timestamp"].tolist() == [
        pd.Timestamp("2021-01-01 09:00")
    ]
    assert canonical.products["name"].isna().all()


def test_line_identity_supports_empty_imports() -> None:
    empty = pd.DataFrame(columns=TRANSACTION_COLUMNS)

    sidecar = build_canonical_line_identity_sidecar("empty-import", empty)
    resolved = sidecar.identities_for(empty)
    split = split_transactions(empty, line_identity=sidecar, external_line_ids=())

    assert sidecar.line_ids == ()
    assert resolved == ()
    assert split.line_identity is not None
    assert split.line_identity.purchases.line_ids == ()
    assert split.line_identity.returns.line_ids == ()


def test_imported_line_identity_survives_analysis_filter_and_return_split(
    app_transactions: pd.DataFrame,
    app_config: AnalysisConfig,
) -> None:
    source = app_transactions.copy(deep=True)
    source["Source line ID"] = [str(index % 2) for index in range(len(source))]

    repeated = source.iloc[[0]].copy()
    repeated["quantity"] = f"{repeated.iloc[0]['quantity']}.0"
    repeated["Source line ID"] = ""
    invalid_price = source.iloc[[1]].copy()
    invalid_price["invoice_no"] = "INVALID-PRICE"
    invalid_price["unit_price"] = 0
    invalid_price["Source line ID"] = "invalid-price-line"
    missing_customer = source.iloc[[2]].copy()
    missing_customer["invoice_no"] = "MISSING-CUSTOMER"
    missing_customer["customer_id"] = pd.NA
    missing_customer["Source line ID"] = "missing-customer-line"
    returned = source.iloc[[3]].copy()
    returned["invoice_no"] = "C-RETURN"
    returned["quantity"] = -2
    returned["Source line ID"] = "1"
    source = pd.concat(
        [source, repeated, invalid_price, missing_customer, returned],
        ignore_index=True,
    )
    content = source.to_csv(index=False).encode("utf-8")
    inspection = inspect_source(content, "analysis.csv")
    selected = ("analysis.csv",)
    choices = (
        *_choices(inspection, selected),
        ColumnChoice("Source line ID", EXTERNAL_LINE_ID_FIELD),
    )
    preview = build_import_preview(content, inspection, selected, choices)
    manifest = create_import_manifest(
        source=source_reference(inspection),
        dataset_selection=selected,
        source_columns=preview.source_columns,
        mapping=preview.mapping,
        parsing_config=preview.parsing_config,
        validation_results=validation_entries(preview),
        acknowledged_warnings=(),
        cleaning_transformations=("Explicit mapping", "Canonical type conversion"),
        row_accounting=preview.row_accounting,
        row_diagnostics=preview.row_diagnostics,
        canonical_schema_version=DEFAULT_INDUSTRY_PROFILE.canonical_schema_version,
        industry_config_version=(
            f"{DEFAULT_INDUSTRY_PROFILE.id}/{DEFAULT_INDUSTRY_PROFILE.version}"
        ),
    )
    line_identity = preview.line_identity
    canonical_commerce = preview.canonical_commerce
    assert line_identity is not None
    assert canonical_commerce is not None
    assert line_identity.import_id == manifest.identity_key

    bundle = analyze_transactions(
        preview.transactions,
        config=app_config,
        duplicate_source=preview.duplicate_source,
        line_identity=line_identity,
        external_line_ids=preview.external_line_ids,
        canonical_commerce=canonical_commerce,
        import_manifest=manifest,
    )

    canonical_split = bundle.canonical_transaction_split
    lineage = bundle.canonical_line_identity
    canonical_commerce = bundle.canonical_commerce
    assert canonical_split is not None
    assert lineage is not None
    assert canonical_commerce is not None
    assert bundle.import_manifest is manifest
    assert canonical_split.purchases.columns.tolist() == list(TRANSACTION_COLUMNS)
    assert canonical_split.returns.columns.tolist() == list(TRANSACTION_COLUMNS)
    assert canonical_commerce.engine_projection.columns.tolist() == list(TRANSACTION_COLUMNS)
    pd.testing.assert_frame_equal(
        canonical_commerce.engine_projection,
        preview.transactions.loc[:, list(TRANSACTION_COLUMNS)],
    )
    assert len(canonical_commerce.transaction_lines) == len(preview.transactions) - 1
    assert len(canonical_commerce.excluded_lines) == 1
    assert canonical_commerce.excluded_lines["reasons"].tolist() == [
        ("non_positive_unit_price",)
    ]
    assert len(canonical_commerce.transactions) == preview.transactions["invoice_no"].nunique() - 1
    assert canonical_commerce.transaction_lines["line_id"].is_unique
    represented_line_ids = set(canonical_commerce.transaction_lines["line_id"]).union(
        canonical_commerce.excluded_lines["line_id"]
    )
    assert represented_line_ids == set(lineage.imported.line_ids)
    assert set(lineage.purchases.line_ids).issubset(
        set(canonical_commerce.transaction_lines["line_id"])
    )
    assert set(lineage.returns.line_ids).issubset(
        set(canonical_commerce.transaction_lines["line_id"])
    )
    assert canonical_split.report.invalid_price_rows == 1
    assert canonical_split.report.missing_customer_rows == 1
    assert canonical_split.report.return_rows == 1
    assert len(lineage.imported.line_ids) == len(preview.transactions)
    assert len(lineage.purchases.line_ids) == len(canonical_split.purchases)
    assert len(lineage.returns.line_ids) == len(canonical_split.returns) == 1
    assert canonical_split.returns["quantity"].tolist() == [2]
    assert "invalid-price-line" in lineage.imported.external_line_ids
    assert "missing-customer-line" in lineage.imported.external_line_ids
    retained_external_ids = (
        *lineage.purchases.external_line_ids,
        *lineage.returns.external_line_ids,
    )
    assert "invalid-price-line" not in retained_external_ids
    assert "missing-customer-line" not in retained_external_ids
    assert lineage.returns.external_line_ids == ("1",)

    duplicate_fingerprint = next(
        identity.row_fingerprint
        for identity in lineage.imported.iter_rows()
        if identity.external_line_id == "0"
    )
    repeated_ids = {
        identity.line_id
        for identity in lineage.imported.iter_rows()
        if identity.row_fingerprint == duplicate_fingerprint
    }
    assert len(repeated_ids) == 2
    assert {
        identity.line_id_source
        for identity in lineage.imported.iter_rows()
        if identity.row_fingerprint == duplicate_fingerprint
    } == {"source_namespaced", "generated_business_key"}

    purchase_indices = tuple(reversed(range(len(canonical_split.purchases))))
    reordered_purchases = canonical_split.purchases.iloc[list(purchase_indices)]
    reordered_source_ids = tuple(
        lineage.purchases.external_line_ids[index] for index in purchase_indices
    )
    resolved = lineage.purchases.identities_for(
        reordered_purchases,
        external_line_ids=reordered_source_ids,
    )
    assert tuple(identity.line_id for identity in resolved) == tuple(
        lineage.purchases.line_ids[index] for index in purchase_indices
    )


def test_analysis_run_is_separate_and_references_manifest() -> None:
    _, _, preview = _preview()
    manifest = create_import_manifest(
        source=source_reference(preview.inspection),
        dataset_selection=preview.dataset_selection,
        source_columns=preview.source_columns,
        mapping=preview.mapping,
        parsing_config=preview.parsing_config,
        validation_results=validation_entries(preview),
        acknowledged_warnings=(),
        cleaning_transformations=(),
        row_accounting=preview.row_accounting,
        row_diagnostics=preview.row_diagnostics,
        canonical_schema_version="cbsi-canonical/1.0.0",
        industry_config_version="retail.online_retail_ii/1.0.0",
    )
    first = create_analysis_run(manifest, DEFAULT_ANALYSIS_CONFIG, status="ok")
    second = create_analysis_run(manifest, DEFAULT_ANALYSIS_CONFIG, status="ok")

    assert first.import_id == manifest.import_id
    assert second.import_id == manifest.import_id
    assert first.analysis_run_id != second.analysis_run_id
    assert first.status == "ok"


def test_high_precision_csv_and_excel_decimals_survive_canonical_normalization(
    app_transactions: pd.DataFrame,
    app_config: AnalysisConfig,
    tmp_path: Path,
) -> None:
    precise_price = "12345678901234.5678"
    precise_qty = "1.0001"
    assert str(float(precise_price)) != precise_price

    source = app_transactions.copy(deep=True)
    source["unit_price"] = source["unit_price"].astype(object)
    source["quantity"] = source["quantity"].astype(object)
    source.loc[0, "invoice_no"] = "I-PRECISE"
    source.loc[0, "unit_price"] = precise_price
    source.loc[0, "quantity"] = precise_qty

    csv_bytes = source.to_csv(index=False).encode("utf-8")
    csv_inspection = inspect_source(csv_bytes, "precise.csv")
    csv_preview = build_import_preview(
        csv_bytes,
        csv_inspection,
        ("precise.csv",),
        _choices(csv_inspection, ("precise.csv",)),
    )
    assert csv_preview.canonical_commerce is not None
    assert csv_preview.line_identity is not None
    csv_lines = csv_preview.canonical_commerce.transaction_lines
    assert csv_lines.loc[0, "unit_price"] == Decimal("12345678901234.5678")
    assert csv_lines.loc[0, "quantity"] == Decimal("1.0001")
    assert csv_lines.loc[0, "line_revenue"] == Decimal("12346913469124.6913")
    csv_bundle = analyze_transactions(
        csv_preview.transactions,
        config=app_config,
        duplicate_source=csv_preview.duplicate_source,
        line_identity=csv_preview.line_identity,
        external_line_ids=csv_preview.external_line_ids,
        canonical_commerce=csv_preview.canonical_commerce,
    )
    assert csv_bundle.canonical_line_identity is not None
    assert csv_lines.loc[0, "line_id"] in set(
        csv_bundle.canonical_line_identity.purchases.line_ids
    )

    xlsx_path = tmp_path / "precise.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        source.to_excel(writer, sheet_name="Orders", index=False)
    xlsx_bytes = xlsx_path.read_bytes()
    xlsx_inspection = inspect_source(xlsx_bytes, "precise.xlsx")
    xlsx_preview = build_import_preview(
        xlsx_bytes,
        xlsx_inspection,
        ("Orders",),
        _choices(xlsx_inspection, ("Orders",)),
    )
    assert xlsx_preview.canonical_commerce is not None
    xlsx_lines = xlsx_preview.canonical_commerce.transaction_lines
    assert xlsx_lines.loc[0, "unit_price"] == Decimal("12345678901234.5678")
    assert xlsx_lines.loc[0, "quantity"] == Decimal("1.0001")
    assert xlsx_lines.loc[0, "line_revenue"] == Decimal("12346913469124.6913")


def test_collapse_exact_and_preserve_all_reconcile_end_to_end(
    app_transactions: pd.DataFrame,
    app_config: AnalysisConfig,
) -> None:
    duplicated = pd.concat([app_transactions, app_transactions.iloc[[0]]], ignore_index=True)
    csv_bytes = duplicated.to_csv(index=False).encode("utf-8")
    inspection = inspect_source(csv_bytes, "duplicates.csv")
    selected = ("duplicates.csv",)
    choices = _choices(inspection, selected)

    collapsed_preview = build_import_preview(
        csv_bytes,
        inspection,
        selected,
        choices,
        profile=DEFAULT_INDUSTRY_PROFILE,
    )
    assert collapsed_preview.canonical_commerce is not None
    assert collapsed_preview.line_identity is not None
    assert collapsed_preview.quality.duplicate_rows == 1
    assert len(collapsed_preview.canonical_commerce.transaction_lines) == len(app_transactions)
    assert len(collapsed_preview.canonical_commerce.excluded_lines) == 1
    assert (
        collapsed_preview.canonical_commerce.excluded_lines["disposition"].tolist()
        == ["duplicate"]
    )
    assert (
        collapsed_preview.canonical_commerce.duplicate_dispositions["disposition"].tolist()
        == ["collapsed_duplicate"]
    )
    assert (
        collapsed_preview.canonical_commerce.duplicate_dispositions["reference_line_id"].tolist()
        == [collapsed_preview.line_identity.line_ids[0]]
    )
    collapsed_bundle = analyze_transactions(
        collapsed_preview.transactions,
        config=app_config,
        duplicate_source=collapsed_preview.duplicate_source,
        line_identity=collapsed_preview.line_identity,
        external_line_ids=collapsed_preview.external_line_ids,
        canonical_commerce=collapsed_preview.canonical_commerce,
    )
    assert collapsed_bundle.metadata.eligible_transaction_count == len(app_transactions)
    assert collapsed_bundle.canonical_transaction_split is not None
    assert collapsed_bundle.canonical_transaction_split.report.duplicate_rows == 1

    preserve_profile = replace(
        DEFAULT_INDUSTRY_PROFILE,
        duplicate_policy=replace(
            DEFAULT_INDUSTRY_PROFILE.duplicate_policy,
            policy="preserve_all",
            applied_at="preprocessing.split_transactions",
        ),
    )
    preserved_preview = build_import_preview(
        csv_bytes,
        inspection,
        selected,
        choices,
        profile=preserve_profile,
    )
    assert preserved_preview.canonical_commerce is not None
    assert preserved_preview.line_identity is not None
    assert preserved_preview.quality.duplicate_rows == 0
    assert len(preserved_preview.canonical_commerce.transaction_lines) == len(duplicated)
    assert preserved_preview.canonical_commerce.excluded_lines.empty
    assert (
        preserved_preview.canonical_commerce.duplicate_dispositions["disposition"].tolist()
        == ["preserved_identical"]
    )
    preserved_bundle = analyze_transactions(
        preserved_preview.transactions,
        config=replace(app_config, profile=preserve_profile),
        duplicate_source=preserved_preview.duplicate_source,
        line_identity=preserved_preview.line_identity,
        external_line_ids=preserved_preview.external_line_ids,
        canonical_commerce=preserved_preview.canonical_commerce,
    )
    assert preserved_bundle.metadata.eligible_transaction_count == len(duplicated)


def test_malformed_and_ragged_csv_beyond_preview_sample_are_detected() -> None:
    header = "Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
    good_rows = [
        f"I-{idx},A1,Product,1,2021-01-01 10:00:00,1.50,0007,UK\n"
        for idx in range(110)
    ]
    short_ragged = (header + "".join(good_rows) + "I-SHORT,A1,Product,1,2021-01-01\n").encode(
        "utf-8"
    )
    short_inspection = inspect_source(short_ragged, "short_ragged.csv")
    short_preview = build_import_preview(
        short_ragged,
        short_inspection,
        ("short_ragged.csv",),
        _choices(short_inspection, ("short_ragged.csv",)),
    )
    ragged_finding = next(
        finding for finding in short_preview.findings if finding.rule_id == "ragged_csv_rows"
    )
    assert ragged_finding.severity == "warning"
    assert ragged_finding.affected_rows == 1
    assert ragged_finding.example_rows == (111,)

    long_ragged = (
        header + "".join(good_rows) + "I-LONG,A1,Product,1,2021-01-01,1.50,7,UK,EXTRA\n"
    ).encode("utf-8")
    long_inspection = inspect_source(long_ragged, "long_ragged.csv")
    with pytest.raises(ImportValidationError, match="more fields") as exc:
        build_import_preview(
            long_ragged,
            long_inspection,
            ("long_ragged.csv",),
            _choices(long_inspection, ("long_ragged.csv",)),
        )
    assert exc.value.findings[0].severity == "blocking"
    assert exc.value.findings[0].example_rows == (111,)

    many_rows = [
        f"I-{idx},A1,Product,1,2021-01-01 10:00:00,1.50,0007,UK\n"
        for idx in range(1400)
    ]
    bad_utf8_bytes = (
        header.encode("utf-8")
        + "".join(many_rows).encode("utf-8")
        + b"I-BAD,A1,Bad\xff,1,2021-01-01,1.50,7,UK\n"
    )
    utf8_inspection = inspect_source(bad_utf8_bytes, "bad_utf8.csv", encoding="utf-8")
    with pytest.raises(ImportValidationError, match="CSV decoding failed"):
        build_import_preview(
            bad_utf8_bytes,
            utf8_inspection,
            ("bad_utf8.csv",),
            _choices(utf8_inspection, ("bad_utf8.csv",)),
        )


def test_text_trimming_opt_in_and_blocking_transaction_conflicts() -> None:
    spaced = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b" I-1 , A1 , Product A ,2,2021-01-01 10:00:00,1.50, 0007 , UK \n"
    )
    inspection = inspect_source(spaced, "spaced.csv")
    selected = ("spaced.csv",)
    choices = _choices(inspection, selected)
    verbatim = build_import_preview(spaced, inspection, selected, choices, trim_text=False)
    trimmed = build_import_preview(spaced, inspection, selected, choices, trim_text=True)

    assert verbatim.transactions["country"].tolist() == [" UK "]
    assert trimmed.transactions["country"].tolist() == ["UK"]
    assert trimmed.canonical_commerce is not None
    assert trimmed.canonical_commerce.customers["external_customer_id"].tolist() == ["0007"]
    assert dict(verbatim.parsing_config)["trim_text"] == "false"
    assert dict(trimmed.parsing_config)["trim_text"] == "true"
    assert verbatim.line_identity is not None and trimmed.line_identity is not None
    assert verbatim.line_identity.import_id != trimmed.line_identity.import_id

    conflicting = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b"I-1,A1,Product A,2,2021-01-01 10:00:00,1.50,0007,UK\n"
        b"I-1,A2,Product B,1,2021-01-01 10:00:00,2.50,0008,UK\n"
    )
    conflict_inspection = inspect_source(conflicting, "conflict.csv")
    with pytest.raises(ImportValidationError, match="multiple customer identities") as exc:
        build_import_preview(
            conflicting,
            conflict_inspection,
            ("conflict.csv",),
            _choices(conflict_inspection, ("conflict.csv",)),
        )
    assert exc.value.findings[0].severity == "blocking"
    assert exc.value.findings[0].example_rows == (2,)

