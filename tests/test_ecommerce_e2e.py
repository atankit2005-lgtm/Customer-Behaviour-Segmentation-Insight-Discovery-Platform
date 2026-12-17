"""Stage 13.6 — E-commerce end-to-end tests.

Covers the full workflow for GENERIC_ECOMMERCE_PROFILE:
  1. Source inspection
  2. Column mapping (explicit, via suggest_mappings + manual choices)
  3. Validation and import preview
  4. Canonical commerce normalisation
  5. Import confirmation (manifest + analysis run)
  6. Analysis pipeline execution
  7. Correct results and provenance

Also covers:
  - preserve_all duplicate policy behaviour
  - E-commerce-specific column synonym recognition
  - Invalid mapping and insufficient-data negative cases
  - Existing Online Retail II behaviour is unchanged
"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO

import pandas as pd
import pytest

from cbsi.app.pipeline import AnalysisConfig, analyze_transactions
from cbsi.churn.dataset import PREDICTION_WINDOW_DAYS
from cbsi.clustering.stability import StabilityConfig
from cbsi.config import (
    DEFAULT_INDUSTRY_PROFILE,
    GENERIC_ECOMMERCE_PROFILE,
    ONLINE_RETAIL_II_PROFILE,
)
from cbsi.data.import_workflow import (
    ColumnChoice,
    build_import_preview,
    inspect_source,
    source_reference,
    suggest_mappings,
    validation_entries,
)
from cbsi.data.provenance import (
    WarningAcknowledgement,
    create_analysis_run,
    create_import_manifest,
)
from cbsi.data.schema import TRANSACTION_COLUMNS

# ---------------------------------------------------------------------------
# Shared synthetic CSV fixture
#
# Uses e-commerce-style headers (order_id, product_id, user_id, created_at,
# price, region) that are in ECOMMERCE_COLUMN_RECOGNITION but NOT in the
# retail synonym set, so a passing suggest_mappings test proves the e-commerce
# profile's recognition is being used.
#
# 40 customers x multiple orders spread over ~400 days so the engine can build
# three non-overlapping 90-day churn snapshots.
# ---------------------------------------------------------------------------

# Use headers that include both shared synonyms (price, title, quantity, created_at)
# and e-commerce-only synonyms (sale_id, buyer_id, event_time, ship_country).
# sale_id / buyer_id / event_time / ship_country are NOT in the retail synonym set.
_ECOM_HEADER = (
    "sale_id,product_id,title,quantity,event_time,price,buyer_id,ship_country\n"
)

# Mapping for the e-commerce-specific headers above
_ECOM_CHOICES = (
    ColumnChoice("sale_id", "invoice_no"),
    ColumnChoice("product_id", "stock_code"),
    ColumnChoice("title", "description"),
    ColumnChoice("quantity", "quantity"),
    ColumnChoice("event_time", "invoice_date"),
    ColumnChoice("price", "unit_price"),
    ColumnChoice("buyer_id", "customer_id"),
    ColumnChoice("ship_country", "country"),
)


def _ecom_csv_bytes() -> bytes:
    """Synthetic e-commerce CSV with enough customers and date span for analysis.

    Fixture requirements:
    - 40 customers, each with purchases spread over >270 days so three 90-day
      churn windows are non-degenerate.
    - Varied quantities, prices, purchase counts and purchase spans so no
      clustering feature has zero variance across customers.
    - Mirrors the conftest app_transactions pattern which is proven to satisfy
      the engine's clustering variance requirement.
    """
    rows: list[str] = []
    base = pd.Timestamp("2021-01-01")
    for index in range(40):
        purchases = 6 + index % 5 if index >= 20 else 1 + index % 3
        days = [index % 10 + purchase * (2 + index % 4) for purchase in range(purchases)]
        if index % 3 == 0:
            days.extend((130 + index % 10, 220 + index % 10, 320 + index % 10))
        for purchase, day in enumerate(days):
            dt = base + pd.Timedelta(days=day)
            qty = (20 if index >= 20 else 1) + index % 7 + purchase
            price = 2.0 + index / 10
            rows.append(
                f"ORD-{index}-{purchase},"
                f"PROD-{index}-{purchase % (2 + index % 5)},"
                f"Synthetic product,"
                f"{qty},"
                f"{dt.strftime('%Y-%m-%d %H:%M:%S')},"
                f"{price:.2f},"
                f"USR-{index:03d},"
                f"{'France' if index % 2 else 'United Kingdom'}\n"
            )
    # One future-only customer (mirrors conftest)
    rows.append(
        "ORD-NEW,SKU-NEW,Future product,1,2021-12-31 00:00:00,3.00,USR-NEW,France\n"
    )
    return (_ECOM_HEADER + "".join(rows)).encode("utf-8")


_ECOM_CSV = _ecom_csv_bytes()




def _ecom_config() -> AnalysisConfig:
    return AnalysisConfig(
        profile=GENERIC_ECOMMERCE_PROFILE,
        prediction_window_days=PREDICTION_WINDOW_DAYS,
        k_values=(2, 3),
        dbscan_eps_values=(0.5,),
        dbscan_min_samples_values=(3,),
        silhouette_sample_size=None,
        stability=StabilityConfig(n_repetitions=3, sample_fraction=0.8, random_state=42),
    )


def _ecom_preview(csv: bytes = _ECOM_CSV):
    inspection = inspect_source(csv, "orders.csv")
    selected = ("orders.csv",)
    return build_import_preview(
        csv,
        inspection,
        selected,
        _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )


def _ecom_manifest(preview, inspection, selected):
    profile = GENERIC_ECOMMERCE_PROFILE
    return create_import_manifest(
        source=source_reference(inspection, profile=profile),
        dataset_selection=selected,
        source_columns=preview.source_columns,
        mapping=preview.mapping,
        parsing_config=preview.parsing_config,
        validation_results=validation_entries(preview),
        acknowledged_warnings=tuple(
            WarningAcknowledgement(f.rule_id, f.affected_rows, "2026-01-01T00:00:00+00:00")
            for f in preview.warnings
        ),
        cleaning_transformations=(
            "Explicit source-to-canonical column mapping",
            f"Duplicate policy: {profile.duplicate_policy.policy}",
        ),
        row_accounting=preview.row_accounting,
        row_diagnostics=preview.row_diagnostics,
        canonical_schema_version=profile.canonical_schema_version,
        industry_config_version=f"{profile.id}/{profile.version}",
    )


# ---------------------------------------------------------------------------
# 1. Profile selection
# ---------------------------------------------------------------------------


def test_generic_ecommerce_profile_is_selectable_from_import_ui() -> None:
    from cbsi.app.views.import_data import _AVAILABLE_PROFILES

    assert GENERIC_ECOMMERCE_PROFILE in _AVAILABLE_PROFILES
    assert _AVAILABLE_PROFILES[0] is ONLINE_RETAIL_II_PROFILE


def test_generic_ecommerce_profile_id_and_version() -> None:
    assert GENERIC_ECOMMERCE_PROFILE.id == "ecommerce.generic"
    assert GENERIC_ECOMMERCE_PROFILE.version == "1.0.0"
    assert GENERIC_ECOMMERCE_PROFILE.duplicate_policy.policy == "preserve_all"
    assert GENERIC_ECOMMERCE_PROFILE.target_definition.prediction_horizon_days == 90


# ---------------------------------------------------------------------------
# 2. Source inspection
# ---------------------------------------------------------------------------


def test_ecommerce_csv_inspection_detects_kind_and_columns() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")

    assert inspection.kind == "csv"
    assert inspection.filename == "orders.csv"
    assert len(inspection.tables) == 1
    table = inspection.tables[0]
    assert set(table.columns) == {
        "sale_id", "product_id", "title", "quantity",
        "event_time", "price", "buyer_id", "ship_country",
    }
    assert len(table.sample) > 0


# ---------------------------------------------------------------------------
# 3. Column mapping — e-commerce synonym recognition
# ---------------------------------------------------------------------------


def test_ecommerce_suggest_mappings_uses_ecommerce_synonyms() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    suggestions, ambiguities = suggest_mappings(
        inspection,
        selected_datasets=("orders.csv",),
        profile=GENERIC_ECOMMERCE_PROFILE,
    )

    by_source = {s.source_column: s for s in suggestions}
    # E-commerce-specific synonyms must resolve
    assert by_source["sale_id"].target_field == "invoice_no"
    assert by_source["product_id"].target_field == "stock_code"
    assert by_source["buyer_id"].target_field == "customer_id"
    assert by_source["ship_country"].target_field == "country"
    assert by_source["event_time"].target_field == "invoice_date"
    assert by_source["price"].target_field == "unit_price"
    assert by_source["title"].target_field == "description"
    assert not ambiguities


def test_ecommerce_suggest_mappings_retail_profile_misses_ecommerce_headers() -> None:
    """Retail profile does not know sale_id / buyer_id / ship_country / event_time.

    These synonyms are present in ECOMMERCE_COLUMN_RECOGNITION but absent from
    RETAIL_COLUMN_RECOGNITION, so the retail profile cannot auto-suggest them.
    """
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    suggestions, _ = suggest_mappings(
        inspection,
        selected_datasets=("orders.csv",),
        profile=DEFAULT_INDUSTRY_PROFILE,
    )
    by_source = {s.source_column: s for s in suggestions}
    # retail profile has no synonym for these e-commerce-only headers
    assert by_source["sale_id"].target_field is None
    assert by_source["buyer_id"].target_field is None
    assert by_source["ship_country"].target_field is None
    assert by_source["event_time"].target_field is None


# ---------------------------------------------------------------------------
# 4. Import preview — validation and row accounting
# ---------------------------------------------------------------------------


def test_ecommerce_preview_produces_canonical_transactions() -> None:
    preview = _ecom_preview()

    assert tuple(preview.transactions.columns) == TRANSACTION_COLUMNS
    assert preview.quality.eligible_purchase_rows > 0
    assert preview.quality.duplicate_rows == 0
    assert preview.quality.return_rows == 0
    assert preview.profile is GENERIC_ECOMMERCE_PROFILE


def test_ecommerce_preview_row_accounting_sums_to_input() -> None:
    preview = _ecom_preview()

    total = sum(count for _, count in preview.row_accounting)
    assert total == preview.quality.input_rows


def test_ecommerce_preview_profile_is_recorded() -> None:
    preview = _ecom_preview()

    assert preview.profile is GENERIC_ECOMMERCE_PROFILE
    assert dict(preview.parsing_config)["duplicate_policy"] == "preserve_all"


def test_ecommerce_preview_requires_all_canonical_fields() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    incomplete = tuple(c for c in _ECOM_CHOICES if c.target_field != "country")

    with pytest.raises(ValueError, match="unmapped"):
        build_import_preview(
            _ECOM_CSV, inspection, selected, incomplete,
            profile=GENERIC_ECOMMERCE_PROFILE,
        )


def test_ecommerce_preview_rejects_duplicate_target_mapping() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    duplicate = (*_ECOM_CHOICES, ColumnChoice("title", "invoice_no"))

    with pytest.raises(ValueError, match="assigned only once"):
        build_import_preview(
            _ECOM_CSV, inspection, selected, duplicate,
            profile=GENERIC_ECOMMERCE_PROFILE,
        )


def test_ecommerce_preview_rejects_changed_bytes() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    with pytest.raises(ValueError, match="source changed"):
        build_import_preview(
            _ECOM_CSV + b"\n",
            inspection,
            ("orders.csv",),
            _ECOM_CHOICES,
            profile=GENERIC_ECOMMERCE_PROFILE,
        )


# ---------------------------------------------------------------------------
# 5. preserve_all duplicate policy
# ---------------------------------------------------------------------------


def test_ecommerce_preserve_all_retains_identical_rows() -> None:
    """Two identical rows must both survive under preserve_all."""
    # Build a CSV with one exact duplicate row
    lines = _ECOM_CSV.decode("utf-8").splitlines()
    header = lines[0]
    first_data = lines[1]
    duplicated = "\n".join([header, first_data, first_data, *lines[2:]]) + "\n"
    csv_bytes = duplicated.encode("utf-8")

    inspection = inspect_source(csv_bytes, "dup.csv")
    preview = build_import_preview(
        csv_bytes,
        inspection,
        ("dup.csv",),
        _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )

    # preserve_all: duplicate_rows == 0, both rows are eligible
    assert preview.quality.duplicate_rows == 0
    assert preview.quality.eligible_purchase_rows == preview.quality.input_rows


def test_ecommerce_preserve_all_identical_rows_finding_is_informational() -> None:
    lines = _ECOM_CSV.decode("utf-8").splitlines()
    header = lines[0]
    first_data = lines[1]
    duplicated = "\n".join([header, first_data, first_data, *lines[2:]]) + "\n"
    csv_bytes = duplicated.encode("utf-8")

    inspection = inspect_source(csv_bytes, "dup2.csv")
    preview = build_import_preview(
        csv_bytes,
        inspection,
        ("dup2.csv",),
        _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )

    rule_ids = {f.rule_id for f in preview.findings}
    assert "identical_rows_preserved" in rule_ids
    preserved_finding = next(f for f in preview.findings if f.rule_id == "identical_rows_preserved")
    assert preserved_finding.severity == "informational"
    assert preserved_finding.affected_rows == 1


def test_ecommerce_preserve_all_vs_collapse_exact_differ() -> None:
    """Same CSV, different profiles: preserve_all keeps both rows, collapse_exact drops one."""
    lines = _ECOM_CSV.decode("utf-8").splitlines()
    header = lines[0]
    first_data = lines[1]
    duplicated = "\n".join([header, first_data, first_data, *lines[2:]]) + "\n"
    csv_bytes = duplicated.encode("utf-8")

    inspection = inspect_source(csv_bytes, "compare.csv")
    selected = ("compare.csv",)

    preserved = build_import_preview(
        csv_bytes, inspection, selected, _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    collapsed_profile = replace(
        GENERIC_ECOMMERCE_PROFILE,
        duplicate_policy=replace(
            GENERIC_ECOMMERCE_PROFILE.duplicate_policy,
            policy="collapse_exact",
            applied_at="preprocessing.split_transactions raw.drop_duplicates",
        ),
    )
    collapsed = build_import_preview(
        csv_bytes, inspection, selected, _ECOM_CHOICES,
        profile=collapsed_profile,
    )

    assert preserved.quality.duplicate_rows == 0
    assert collapsed.quality.duplicate_rows == 1
    assert (
        preserved.quality.eligible_purchase_rows
        == collapsed.quality.eligible_purchase_rows + 1
    )


# ---------------------------------------------------------------------------
# 6. Canonical commerce normalisation
# ---------------------------------------------------------------------------


def test_ecommerce_preview_produces_canonical_commerce() -> None:
    preview = _ecom_preview()

    assert preview.canonical_commerce is not None
    assert preview.line_identity is not None
    cc = preview.canonical_commerce
    assert not cc.customers.empty
    assert not cc.transactions.empty
    assert not cc.transaction_lines.empty
    assert not cc.products.empty
    assert cc.transaction_lines["line_id"].is_unique


def test_ecommerce_canonical_commerce_import_id_matches_line_identity() -> None:
    preview = _ecom_preview()

    assert preview.canonical_commerce is not None
    assert preview.line_identity is not None
    assert preview.canonical_commerce.import_id == preview.line_identity.import_id


def test_ecommerce_canonical_customer_ids_match_transactions() -> None:
    """Every customer in the transactions table must appear in the customers table."""
    preview = _ecom_preview()

    assert preview.canonical_commerce is not None
    cc = preview.canonical_commerce
    # transaction_lines links to transactions via transaction_id;
    # transactions carries customer_id (the scoped canonical ID)
    customer_ids_in_transactions = set(cc.transactions["customer_id"].dropna())
    customer_ids_in_customers = set(cc.customers["customer_id"])
    assert customer_ids_in_transactions == customer_ids_in_customers


def test_ecommerce_canonical_line_count_matches_eligible_rows() -> None:
    preview = _ecom_preview()

    assert preview.canonical_commerce is not None
    assert (
        len(preview.canonical_commerce.transaction_lines)
        == preview.quality.eligible_purchase_rows
    )


# ---------------------------------------------------------------------------
# 7. Import manifest and analysis run provenance
# ---------------------------------------------------------------------------


def test_ecommerce_manifest_records_ecommerce_profile_version() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    preview = build_import_preview(
        _ECOM_CSV, inspection, selected, _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    manifest = _ecom_manifest(preview, inspection, selected)

    assert manifest.industry_config_version == "ecommerce.generic/1.0.0"
    assert manifest.canonical_schema_version == "cbsi-canonical/1.0.0"
    assert manifest.identity_key == manifest.import_id


def test_ecommerce_manifest_identity_is_deterministic() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    preview = build_import_preview(
        _ECOM_CSV, inspection, selected, _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    first = _ecom_manifest(preview, inspection, selected)
    second = _ecom_manifest(preview, inspection, selected)

    assert first.identity_key == second.identity_key
    assert first.mapping_digest == second.mapping_digest
    assert first.import_id == second.import_id


def test_ecommerce_analysis_run_references_manifest() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    preview = build_import_preview(
        _ECOM_CSV, inspection, selected, _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    manifest = _ecom_manifest(preview, inspection, selected)
    config = _ecom_config()
    run = create_analysis_run(manifest, config, status="ok")

    assert run.import_id == manifest.import_id
    assert run.industry_config_version == "ecommerce.generic/1.0.0"
    assert run.canonical_schema_version == "cbsi-canonical/1.0.0"
    assert run.status == "ok"


def test_ecommerce_analysis_run_records_target_definition() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    preview = build_import_preview(
        _ECOM_CSV, inspection, selected, _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    manifest = _ecom_manifest(preview, inspection, selected)
    run = create_analysis_run(manifest, _ecom_config(), status="ok")

    import json
    target = json.loads(run.target_definition_json)
    assert target["prediction_horizon_days"] == 90
    assert target["target_kind"] == "inactivity"


# ---------------------------------------------------------------------------
# 8. Full analysis pipeline execution
# ---------------------------------------------------------------------------


def test_ecommerce_analyze_transactions_completes_with_ecommerce_profile() -> None:
    preview = _ecom_preview()
    config = _ecom_config()

    assert preview.line_identity is not None
    assert preview.canonical_commerce is not None

    bundle = analyze_transactions(
        preview.transactions,
        config=config,
        duplicate_source=preview.duplicate_source,
        line_identity=preview.line_identity,
        external_line_ids=preview.external_line_ids,
        canonical_commerce=preview.canonical_commerce,
    )

    assert bundle.config.profile is GENERIC_ECOMMERCE_PROFILE
    assert bundle.metadata.eligible_transaction_count > 0
    assert bundle.metadata.customer_count > 0
    assert bundle.current.selection is not None
    assert bundle.churn_selection is not None
    assert bundle.predictions is not None
    assert not bundle.predictions.empty


def test_ecommerce_bundle_config_retains_profile() -> None:
    preview = _ecom_preview()
    config = _ecom_config()

    bundle = analyze_transactions(
        preview.transactions,
        config=config,
        duplicate_source=preview.duplicate_source,
        line_identity=preview.line_identity,
        external_line_ids=preview.external_line_ids,
        canonical_commerce=preview.canonical_commerce,
    )

    assert bundle.config.profile is GENERIC_ECOMMERCE_PROFILE
    assert bundle.config.prediction_window_days == PREDICTION_WINDOW_DAYS


def test_ecommerce_churn_split_uses_90_day_horizon() -> None:
    preview = _ecom_preview()
    config = _ecom_config()

    bundle = analyze_transactions(
        preview.transactions,
        config=config,
        duplicate_source=preview.duplicate_source,
        line_identity=preview.line_identity,
        external_line_ids=preview.external_line_ids,
        canonical_commerce=preview.canonical_commerce,
    )

    for snapshot in (
        bundle.churn_split.train,
        bundle.churn_split.validation,
        bundle.churn_split.test,
    ):
        horizon = snapshot.prediction_end - snapshot.observation_end
        assert horizon == pd.Timedelta(days=90)


def test_ecommerce_canonical_line_identity_survives_pipeline() -> None:
    preview = _ecom_preview()
    config = _ecom_config()

    bundle = analyze_transactions(
        preview.transactions,
        config=config,
        duplicate_source=preview.duplicate_source,
        line_identity=preview.line_identity,
        external_line_ids=preview.external_line_ids,
        canonical_commerce=preview.canonical_commerce,
    )

    assert bundle.canonical_line_identity is not None
    assert bundle.canonical_transaction_split is not None
    assert bundle.canonical_commerce is not None


def test_ecommerce_pipeline_with_manifest_and_run() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    preview = build_import_preview(
        _ECOM_CSV, inspection, selected, _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    manifest = _ecom_manifest(preview, inspection, selected)
    config = _ecom_config()
    run = create_analysis_run(manifest, config, status="running")

    assert preview.line_identity is not None
    assert preview.canonical_commerce is not None

    bundle = analyze_transactions(
        preview.transactions,
        config=config,
        duplicate_source=preview.duplicate_source,
        line_identity=preview.line_identity,
        external_line_ids=preview.external_line_ids,
        canonical_commerce=preview.canonical_commerce,
        import_manifest=manifest,
        analysis_run=run,
    )

    assert bundle.import_manifest is manifest
    assert bundle.analysis_run is run
    assert bundle.config.profile is GENERIC_ECOMMERCE_PROFILE


def test_ecommerce_pipeline_profile_mismatch_raises() -> None:
    """analyze_transactions must reject a manifest whose profile differs from config."""
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    selected = ("orders.csv",)
    preview = build_import_preview(
        _ECOM_CSV, inspection, selected, _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    manifest = _ecom_manifest(preview, inspection, selected)
    # config uses the default retail profile — mismatches the manifest
    retail_config = AnalysisConfig(
        k_values=(2, 3),
        dbscan_eps_values=(0.5,),
        dbscan_min_samples_values=(3,),
        silhouette_sample_size=None,
        stability=StabilityConfig(n_repetitions=3, sample_fraction=0.8, random_state=42),
    )

    assert preview.line_identity is not None
    assert preview.canonical_commerce is not None

    with pytest.raises(ValueError, match="does not match the confirmed import manifest"):
        analyze_transactions(
            preview.transactions,
            config=retail_config,
            duplicate_source=preview.duplicate_source,
            line_identity=preview.line_identity,
            external_line_ids=preview.external_line_ids,
            canonical_commerce=preview.canonical_commerce,
            import_manifest=manifest,
        )


# ---------------------------------------------------------------------------
# 9. Negative tests — invalid mappings and insufficient data
# ---------------------------------------------------------------------------


def test_ecommerce_preview_rejects_entirely_unparseable_quantity() -> None:
    # Build a tiny CSV where every quantity value is non-numeric
    bad = (
        b"sale_id,product_id,title,quantity,event_time,price,buyer_id,ship_country\n"
        b"ORD-1,P1,Widget,none,2021-01-01 10:00:00,5.00,USR-001,Germany\n"
        b"ORD-2,P2,Gadget,none,2021-01-02 11:00:00,3.00,USR-002,France\n"
    )
    inspection = inspect_source(bad, "bad_qty.csv")
    with pytest.raises(ValueError, match="No non-empty values could be converted"):
        build_import_preview(
            bad, inspection, ("bad_qty.csv",), _ECOM_CHOICES,
            profile=GENERIC_ECOMMERCE_PROFILE,
        )


def test_ecommerce_preview_rejects_missing_required_field_mapping() -> None:
    inspection = inspect_source(_ECOM_CSV, "orders.csv")
    no_customer = tuple(c for c in _ECOM_CHOICES if c.target_field != "customer_id")
    with pytest.raises(ValueError, match="unmapped"):
        build_import_preview(
            _ECOM_CSV, inspection, ("orders.csv",), no_customer,
            profile=GENERIC_ECOMMERCE_PROFILE,
        )


def test_ecommerce_insufficient_data_raises_on_analysis() -> None:
    """A CSV with only 2 rows cannot build three churn snapshots."""
    tiny = (
        b"sale_id,product_id,title,quantity,event_time,price,buyer_id,ship_country\n"
        b"ORD-1,P1,Widget,1,2021-01-01 10:00:00,5.00,USR-001,Germany\n"
        b"ORD-2,P2,Gadget,2,2021-01-02 11:00:00,3.00,USR-002,France\n"
    )
    inspection = inspect_source(tiny, "tiny.csv")
    preview = build_import_preview(
        tiny, inspection, ("tiny.csv",), _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    config = _ecom_config()

    with pytest.raises((ValueError, Exception)):
        analyze_transactions(
            preview.transactions,
            config=config,
            duplicate_source=preview.duplicate_source,
            line_identity=preview.line_identity,
            external_line_ids=preview.external_line_ids,
            canonical_commerce=preview.canonical_commerce,
        )


# ---------------------------------------------------------------------------
# 10. XLSX source with e-commerce headers
# ---------------------------------------------------------------------------


def test_ecommerce_xlsx_inspection_and_preview() -> None:
    workbook = BytesIO()
    rows: list[dict] = []
    base = pd.Timestamp("2021-01-01")
    for cust in range(40):
        for p in range(5 + cust % 4):
            day = cust % 10 + p * (7 + cust % 6)
            for extra in [0, 130 + cust % 15, 220 + cust % 15]:
                d = day + extra
                dt = base + pd.Timedelta(days=d)
                rows.append({
                    "sale_id": f"ORD-{cust}-{p}-{d}",
                    "product_id": f"PROD-{cust % 5}",
                    "title": f"Product {cust % 5}",
                    "quantity": 1 + (cust + p) % 5,
                    "event_time": dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "price": 2.50 + cust * 0.25 + p * 0.10,
                    "buyer_id": f"USR-{cust:03d}",
                    "ship_country": "Germany" if cust % 2 == 0 else "France",
                })
    frame = pd.DataFrame(rows)
    with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Orders", index=False)
    xlsx_bytes = workbook.getvalue()

    inspection = inspect_source(xlsx_bytes, "ecom_orders.xlsx")
    assert inspection.kind == "excel"
    assert tuple(t.name for t in inspection.tables) == ("Orders",)

    preview = build_import_preview(
        xlsx_bytes,
        inspection,
        ("Orders",),
        _ECOM_CHOICES,
        profile=GENERIC_ECOMMERCE_PROFILE,
    )
    assert tuple(preview.transactions.columns) == TRANSACTION_COLUMNS
    assert preview.quality.eligible_purchase_rows > 0
    assert preview.canonical_commerce is not None


# ---------------------------------------------------------------------------
# 11. Existing Online Retail II behaviour is unchanged
# ---------------------------------------------------------------------------


def test_online_retail_ii_profile_unchanged_after_ecommerce_addition() -> None:
    from cbsi.config import DEFAULT_INDUSTRY_PROFILE

    assert DEFAULT_INDUSTRY_PROFILE is ONLINE_RETAIL_II_PROFILE
    assert ONLINE_RETAIL_II_PROFILE.duplicate_policy.policy == "collapse_exact"
    assert ONLINE_RETAIL_II_PROFILE.target_definition.prediction_horizon_days == 90
    assert len(ONLINE_RETAIL_II_PROFILE.source_adapters) == 1
    assert ONLINE_RETAIL_II_PROFILE.source_adapters[0].kind == "excel"


def test_online_retail_ii_csv_preview_unaffected() -> None:
    """The existing retail CSV workflow must still work identically."""
    csv_content = (
        b"Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        b"001,A1,Product A,2,2021-01-01 10:00:00,1.50,0007,United Kingdom\n"
        b"002,A2,Product B,1,2021-01-02 11:00:00,3.00,0008,France\n"
    )
    inspection = inspect_source(csv_content, "retail.csv")
    suggestions, _ = suggest_mappings(
        inspection,
        selected_datasets=("retail.csv",),
        profile=DEFAULT_INDUSTRY_PROFILE,
    )
    choices = tuple(
        ColumnChoice(s.source_column, s.target_field)
        for s in suggestions
        if s.target_field is not None
    )
    preview = build_import_preview(
        csv_content, inspection, ("retail.csv",), choices,
        profile=DEFAULT_INDUSTRY_PROFILE,
    )

    assert preview.profile is DEFAULT_INDUSTRY_PROFILE
    assert preview.quality.eligible_purchase_rows == 2
    assert preview.quality.duplicate_rows == 0
    assert dict(preview.parsing_config)["duplicate_policy"] == "collapse_exact"
