from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import pandas as pd
import streamlit as st

from cbsi.app.pipeline import DEFAULT_ANALYSIS_CONFIG, AnalysisConfig
from cbsi.config import (
    DEFAULT_INDUSTRY_PROFILE,
    GENERIC_ECOMMERCE_PROFILE,
    ONLINE_RETAIL_II_PROFILE,
    RETAIL_BASE_PROFILE,
    IndustryProfile,
)
from cbsi.data.canonical_commerce import CanonicalCommerceData
from cbsi.data.import_workflow import (
    EXTERNAL_LINE_ID_FIELD,
    ColumnChoice,
    ImportFinding,
    ImportPreview,
    ImportValidationError,
    SourceInspection,
    TableInspection,
    build_import_preview,
    inspect_source,
    source_reference,
    suggest_mappings,
    validation_entries,
)
from cbsi.data.line_identity import CanonicalLineIdentitySidecar
from cbsi.data.provenance import (
    ImportAttempt,
    ImportManifest,
    WarningAcknowledgement,
    create_analysis_run,
    create_import_manifest,
)
from cbsi.data.schema import TRANSACTION_COLUMNS

_IMPORT_ERRORS = (OSError, ValueError, ImportError, BadZipFile, ParseError, EOFError)
_ANALYSIS_ERRORS = (*_IMPORT_ERRORS, RuntimeError)
_AVAILABLE_PROFILES: tuple[IndustryProfile, ...] = (
    ONLINE_RETAIL_II_PROFILE,
    GENERIC_ECOMMERCE_PROFILE,
    RETAIL_BASE_PROFILE,
)


def render() -> None:
    st.title("Import and preview")
    st.write(
        "Inspect a CSV or Excel source, explicitly map its columns, review validation findings, "
        "then confirm before analysis. Nothing is persisted outside this app session."
    )
    uploaded = st.file_uploader(
        "Choose a CSV or .xlsx file",
        type=["csv", "xlsx"],
        key="stage12_import_file",
    )
    if uploaded is None:
        st.info("Select a CSV or Excel workbook to begin the read-only preview flow.")
        _render_history()
        return

    content = uploaded.getvalue()
    fingerprint = sha256(content).hexdigest()
    source_key = f"{uploaded.name}:{fingerprint}"
    if st.session_state.get("stage12_import_source") != source_key:
        st.session_state["stage12_import_source"] = source_key
        st.session_state["stage12_import_inspection"] = None
        st.session_state["stage12_import_preview"] = None
        st.session_state["stage12_import_selected_datasets"] = ()
        st.session_state["stage12_import_confirmed_id"] = None

    selected_profile = _select_profile()

    is_csv = uploaded.name.lower().endswith(".csv")
    with st.form("stage12_import_inspection_form"):
        encoding_choice = st.selectbox(
            "CSV encoding",
            ("Auto-detect", "UTF-8", "Windows-1252"),
            disabled=not is_csv,
            key="stage12_csv_encoding",
        )
        delimiter_choice = st.selectbox(
            "CSV delimiter",
            ("Auto-detect", "Comma", "Semicolon", "Tab", "Pipe"),
            disabled=not is_csv,
            key="stage12_csv_delimiter",
        )
        has_header = st.checkbox(
            "First row contains column headers",
            value=True,
            disabled=not is_csv,
            key="stage12_csv_has_header",
        )
        inspect_submitted = st.form_submit_button(
            "Inspect source",
            type="primary",
        )
    if inspect_submitted:
        try:
            inspection = inspect_source(
                content,
                uploaded.name,
                encoding=_encoding_value(encoding_choice),
                delimiter=_delimiter_value(delimiter_choice),
                has_header=has_header if is_csv else True,
            )
        except _IMPORT_ERRORS as error:
            _record_attempt(uploaded.name, fingerprint, outcome="inspection_failed")
            st.error(f"Source inspection failed: {error}")
            _render_history()
            return
        st.session_state["stage12_import_inspection"] = inspection
        st.session_state["stage12_import_preview"] = None
        st.session_state["stage12_import_selected_datasets"] = (
            (uploaded.name,) if inspection.kind == "csv" else ()
        )

    raw_inspection: object = st.session_state.get("stage12_import_inspection")
    if not isinstance(raw_inspection, SourceInspection):
        _render_history()
        return
    inspection = raw_inspection
    st.caption(
        f"{inspection.filename} · {inspection.byte_size:,} bytes · "
        f"SHA-256 `{inspection.content_hash[:16]}…` · "
        f"profile `{selected_profile.id}/{selected_profile.version}`"
    )
    if inspection.kind == "excel":
        selected = tuple(
            st.multiselect(
                "Worksheets to include",
                options=[table.name for table in inspection.tables],
                key="stage12_import_selected_datasets",
                help="Select one or more worksheets with compatible source columns.",
            )
        )
    else:
        selected = (inspection.filename,)
    if not selected:
        st.info("Select at least one worksheet to continue.")
        return

    try:
        suggestions, ambiguities = suggest_mappings(
            inspection,
            selected_datasets=selected,
            profile=selected_profile,
        )
    except ValueError as error:
        st.error(str(error))
        return
    selected_tables = tuple(
        next(table for table in inspection.tables if table.name == name) for name in selected
    )
    first_columns = selected_tables[0].columns
    if any(set(table.columns) != set(first_columns) for table in selected_tables[1:]):
        st.error(
            "Selected worksheets have incompatible headers. Choose worksheets with the same "
            "source columns before mapping."
        )
        return

    _render_schema_inspection(selected_tables)
    if ambiguities:
        st.warning(
            "Ambiguous suggestions need an explicit resolution. No mapping is committed "
            "automatically."
        )
        for ambiguity in ambiguities:
            st.caption(ambiguity)
    st.subheader("Review column mapping")
    st.caption(
        "Suggestions are advisory. Required fields must be explicitly assigned; no source "
        "values or constants are invented."
    )
    suggestion_by_column = {item.source_column: item for item in suggestions}
    country_source_present = any(
        item.target_field == "country" or "country" in item.candidates
        for item in suggestions
    )
    suggestion_counts: dict[str, int] = {}
    for suggestion in suggestions:
        if suggestion.target_field is not None:
            suggestion_counts[suggestion.target_field] = (
                suggestion_counts.get(suggestion.target_field, 0) + 1
            )
    choices: list[ColumnChoice] = []
    mapping_fields = (
        "Unmapped",
        *TRANSACTION_COLUMNS,
        "External line ID (optional)",
    )
    target_fields = {
        "Unmapped": None,
        **{field: field for field in TRANSACTION_COLUMNS},
        "External line ID (optional)": EXTERNAL_LINE_ID_FIELD,
    }
    with st.form("stage12_mapping_form"):
        for index, column in enumerate(first_columns):
            suggestion = suggestion_by_column[column]
            default_field = (
                suggestion.target_field
                if suggestion.target_field is not None
                and suggestion_counts[suggestion.target_field] == 1
                else "Unmapped"
            )
            if suggestion.confidence is not None:
                confidence_label = (
                    "LOW CONFIDENCE — "
                    if suggestion.confidence
                    < selected_profile.column_recognition.low_confidence_threshold
                    else ""
                )
                st.caption(
                    f"{column}: {confidence_label}{suggestion.confidence:.0%} confidence — "
                    f"{'; '.join(suggestion.evidence)}"
                )
            else:
                st.caption(f"{column}: {suggestion.evidence[0]}")
            target = st.selectbox(
                f"Map {column} to",
                options=mapping_fields,
                index=mapping_fields.index(
                    next(
                        (
                            label
                            for label, field in target_fields.items()
                            if field == default_field
                        ),
                        "Unmapped",
                    )
                ),
                key=f"stage12_map_{fingerprint[:8]}_{index}",
            )
            choices.append(
                ColumnChoice(
                    source_column=column,
                    target_field=target_fields[target],
                )
            )
        country_constant = st.text_input(
            "Country for every row (only when no country column exists)",
            disabled=country_source_present,
            key=f"stage12_country_constant_{fingerprint[:8]}",
        )
        trim_text = st.checkbox(
            "Trim surrounding whitespace in text fields",
            value=False,
            key=f"stage12_trim_text_{fingerprint[:8]}",
        )
        mapping_submitted = st.form_submit_button("Validate and preview")
    if mapping_submitted:
        if (
            country_constant.strip()
            and not any(choice.target_field == "country" for choice in choices)
        ):
            choices.append(
                ColumnChoice(
                    source_column="",
                    target_field="country",
                    constant_value=country_constant,
                )
            )
        try:
            preview = build_import_preview(
                content,
                inspection,
                selected,
                tuple(choices),
                profile=selected_profile,
                trim_text=trim_text,
            )
        except ImportValidationError as error:
            _record_attempt(uploaded.name, fingerprint, outcome="validation_blocked")
            st.error(f"Mapping or validation is blocked: {error}")
            if error.findings:
                _render_findings_table(error.findings, alt="Blocking import validation findings")
            st.session_state["stage12_import_preview"] = None
        except _IMPORT_ERRORS as error:
            _record_attempt(uploaded.name, fingerprint, outcome="validation_blocked")
            st.error(f"Mapping or validation is blocked: {error}")
            st.session_state["stage12_import_preview"] = None
        else:
            st.session_state["stage12_import_preview"] = preview
            st.session_state["stage12_import_confirmed_id"] = None

    raw_preview: object = st.session_state.get("stage12_import_preview")
    if not isinstance(raw_preview, ImportPreview):
        _render_history()
        return
    preview = raw_preview
    _render_preview(preview)
    if st.button("Reject preview and start over", key="stage12_reject_preview"):
        _record_attempt(
            preview.inspection.filename,
            preview.inspection.content_hash,
            outcome="rejected",
        )
        st.session_state["stage12_import_inspection"] = None
        st.session_state["stage12_import_preview"] = None
        st.session_state["stage12_import_selected_datasets"] = ()
        st.rerun()
    _confirmation_gate(preview)
    _render_history()


def _select_profile() -> IndustryProfile:
    override: object = st.session_state.get("stage12_import_profile")
    if isinstance(override, IndustryProfile):
        return override
    labels = {
        f"{profile.display_name} ({profile.id}/{profile.version})": profile
        for profile in _AVAILABLE_PROFILES
    }
    options = tuple(labels)
    selected_label = st.selectbox(
        "Industry configuration profile",
        options=options,
        index=0,
        key="stage12_profile_choice",
    )
    return labels[selected_label]


def _record_attempt(filename: str, content_hash: str, *, outcome: str) -> None:
    attempts = list(st.session_state.get("stage12_import_attempts", ()))
    attempts.append(
        ImportAttempt(
            filename=filename,
            content_hash=content_hash,
            attempted_at=datetime.now(UTC).isoformat(),
            outcome=outcome,
        )
    )
    st.session_state["stage12_import_attempts"] = attempts


def _render_findings_table(findings: tuple[ImportFinding, ...], *, alt: str) -> None:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Finding": finding.rule_id.replace("_", " ").capitalize(),
                    "Severity": finding.severity.capitalize(),
                    "Affected rows": finding.affected_rows,
                    "Example rows": (
                        ", ".join(str(row) for row in finding.example_rows)
                        if finding.example_rows
                        else "—"
                    ),
                    "Result": finding.message,
                }
                for finding in findings
            ]
        ),
        hide_index=True,
        alt=alt,
    )


def _render_preview(preview: ImportPreview) -> None:
    report = preview.quality
    st.subheader("Validation report")
    _render_findings_table(
        preview.findings,
        alt="Validation findings and row counts for the selected import",
    )
    st.caption(
        f"Rows: {report.input_rows:,} · eligible purchases: {report.eligible_purchase_rows:,} · "
        f"excluded: {report.excluded_rows:,} · returns: {report.return_rows:,} · "
        f"unusable returns: {report.unusable_return_rows:,}"
    )
    with st.expander("Conversion counts and row accounting"):
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Field": item.field,
                        "Converted": item.converted,
                        "Failed": item.failed,
                        "Empty": item.empty,
                    }
                    for item in preview.conversions
                ]
            ),
            hide_index=True,
            alt="Per-field conversion outcomes",
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {"Disposition": name, "Rows": rows}
                    for name, rows in preview.row_accounting
                ]
            ),
            hide_index=True,
            alt="Mutually exclusive row disposition counts",
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {"Diagnostic": name, "Rows": rows}
                    for name, rows in preview.row_diagnostics
                ]
            ),
            hide_index=True,
            alt="Secondary overlapping return diagnostics",
        )
        st.caption(
            "Primary row dispositions sum to input rows; secondary diagnostics are overlapping "
            "sub-counts and are not added to the partition."
        )
    st.subheader("Canonical import preview")
    canonical = preview.canonical_commerce
    if canonical is not None:
        st.caption(
            "Normalized entities · "
            f"{len(canonical.customers):,} customers · "
            f"{len(canonical.transactions):,} transactions · "
            f"{len(canonical.transaction_lines):,} lines · "
            f"{len(canonical.products):,} products · "
            f"{len(canonical.excluded_lines):,} lines excluded from canonical entities · "
            f"{len(canonical.duplicate_dispositions):,} duplicate evaluations"
        )
    st.caption(
        f"Preview of up to 100 of {len(preview.transactions):,} rows · "
        f"columns: {', '.join(preview.transactions.columns)}"
    )
    st.dataframe(
        preview.transactions.head(100),
        hide_index=True,
        alt="Sample of canonicalized transaction rows before analysis",
    )
    if canonical is not None:
        with st.expander("Normalized canonical commerce tables (preview of up to 100 rows)"):
            (
                tab_customers,
                tab_transactions,
                tab_lines,
                tab_products,
                tab_excluded,
                tab_duplicates,
            ) = st.tabs(
                [
                    f"Customers ({len(canonical.customers):,})",
                    f"Transactions ({len(canonical.transactions):,})",
                    f"Transaction lines ({len(canonical.transaction_lines):,})",
                    f"Products ({len(canonical.products):,})",
                    f"Excluded lines ({len(canonical.excluded_lines):,})",
                    f"Duplicate dispositions ({len(canonical.duplicate_dispositions):,})",
                ]
            )
            with tab_customers:
                st.dataframe(
                    _arrow_safe_preview(canonical.customers),
                    hide_index=True,
                    alt="Normalized canonical customers preview",
                )
            with tab_transactions:
                st.dataframe(
                    _arrow_safe_preview(canonical.transactions),
                    hide_index=True,
                    alt="Normalized canonical transactions preview",
                )
            with tab_lines:
                st.dataframe(
                    _arrow_safe_preview(canonical.transaction_lines),
                    hide_index=True,
                    alt="Normalized canonical transaction lines preview",
                )
            with tab_products:
                st.dataframe(
                    _arrow_safe_preview(canonical.products),
                    hide_index=True,
                    alt="Normalized canonical products preview",
                )
            with tab_excluded:
                st.dataframe(
                    _arrow_safe_preview(canonical.excluded_lines),
                    hide_index=True,
                    alt="Excluded canonical lines preview",
                )
            with tab_duplicates:
                st.dataframe(
                    _arrow_safe_preview(canonical.duplicate_dispositions),
                    hide_index=True,
                    alt="Duplicate disposition records preview",
                )
    dates = preview.transactions["invoice_date"].dropna()
    if not dates.empty:
        st.caption(
            f"Date span: {dates.min()} to {dates.max()} · "
            f"canonical schema: {preview.profile.canonical_schema_version}"
        )


def _arrow_safe_preview(frame: pd.DataFrame, *, limit: int = 100) -> pd.DataFrame:
    sample = frame.head(limit).copy(deep=True)
    for column in sample.columns:
        if pd.api.types.is_datetime64_any_dtype(sample[column]):
            continue
        values = sample[column]
        if values.map(lambda item: isinstance(item, (Decimal, tuple, dict))).any():
            sample[column] = values.map(
                lambda item: None
                if item is None
                else (
                    ", ".join(str(part) for part in item)
                    if isinstance(item, tuple)
                    else str(item)
                )
            ).astype("string")
    return sample


def _render_schema_inspection(tables: tuple[TableInspection, ...]) -> None:
    st.subheader("Schema inspection")
    for table in tables:
        st.caption(f"{table.name}: bounded sample of up to 100 rows")
        dtypes = dict(table.sample_dtypes)
        non_null = dict(table.non_null_counts)
        distinct = dict(table.distinct_counts)
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Source column": column,
                        "Inferred sample dtype": dtypes[column],
                        "Non-empty sample values": non_null[column],
                        "Distinct sample values": distinct[column],
                    }
                    for column in table.columns
                ]
            ),
            hide_index=True,
            alt=f"Schema inspection for worksheet {table.name}",
        )
        st.dataframe(
            table.sample,
            hide_index=True,
            alt=f"Bounded raw sample from worksheet {table.name}",
        )


def _confirmation_gate(preview: ImportPreview) -> None:
    st.subheader("Confirm import")
    warnings = preview.warnings
    acknowledged = True
    if warnings:
        acknowledged = st.checkbox(
            f"I reviewed and acknowledge all {len(warnings)} warning(s).",
            key=f"stage12_ack_{preview.inspection.content_hash[:12]}",
        )
    if st.button(
        "Confirm import and run analysis",
        type="primary",
        disabled=not acknowledged,
        key="stage12_confirm_import",
    ):
        profile = preview.profile
        acknowledgements = tuple(
            WarningAcknowledgement(
                rule_id=finding.rule_id,
                affected_rows=finding.affected_rows,
                acknowledged_at=datetime.now(UTC).isoformat(),
            )
            for finding in warnings
        )
        cleaning_transformations = [
            "Explicit source-to-canonical column mapping",
            "Canonical text, numeric and date conversion",
            f"Duplicate policy: {profile.duplicate_policy.policy}",
            "Profile-driven transaction classification",
        ]
        if preview.trim_text:
            cleaning_transformations.insert(1, "Surrounding whitespace trimmed on text fields")
        source = source_reference(preview.inspection, profile=profile)
        manifest = create_import_manifest(
            source=source,
            dataset_selection=preview.dataset_selection,
            source_columns=preview.source_columns,
            mapping=preview.mapping,
            parsing_config=preview.parsing_config,
            validation_results=validation_entries(preview),
            acknowledged_warnings=acknowledgements,
            cleaning_transformations=tuple(cleaning_transformations),
            row_accounting=preview.row_accounting,
            row_diagnostics=preview.row_diagnostics,
            canonical_schema_version=profile.canonical_schema_version,
            industry_config_version=f"{profile.id}/{profile.version}",
        )
        line_identities = preview.line_identity
        canonical_commerce = preview.canonical_commerce
        if (
            line_identities is None
            or canonical_commerce is None
            or line_identities.import_id != manifest.identity_key
            or canonical_commerce.import_id != manifest.identity_key
        ):
            st.error(
                "Canonical normalization is unavailable or does not match the confirmed "
                "import identity. Rebuild the preview before continuing."
            )
            return
        _remember_line_identities(line_identities)
        manifest = _remember_manifest(manifest)
        st.session_state["stage12_import_confirmed_id"] = manifest.import_id
        _run_confirmed_analysis(
            manifest,
            preview,
            line_identities,
            canonical_commerce,
        )


def _remember_manifest(manifest: ImportManifest) -> ImportManifest:
    history = list(st.session_state.get("stage12_import_history", ()))
    existing = next(
        (item for item in history if item.identity_key == manifest.identity_key),
        None,
    )
    if existing is not None:
        st.info(
            "This source and interpretation match a confirmed import already in this session. "
            "The existing immutable manifest will be reused; this analysis gets a new run."
        )
        return existing
    history.append(manifest)
    st.session_state["stage12_import_history"] = history
    return manifest


def _remember_line_identities(
    sidecar: CanonicalLineIdentitySidecar,
) -> None:
    history = list(st.session_state.get("stage12_line_identity_history", ()))
    existing = next(
        (item for item in history if item.import_id == sidecar.import_id),
        None,
    )
    if existing is not None:
        if existing != sidecar:
            raise ValueError(
                "The confirmed import identity produced conflicting canonical line IDs."
            )
        return
    history.append(sidecar)
    st.session_state["stage12_line_identity_history"] = history


def _analysis_config_for_profile(profile: IndustryProfile) -> AnalysisConfig:
    if profile is DEFAULT_INDUSTRY_PROFILE:
        return DEFAULT_ANALYSIS_CONFIG
    return replace(
        DEFAULT_ANALYSIS_CONFIG,
        profile=profile,
        prediction_window_days=profile.target_definition.prediction_horizon_days,
    )


def _run_confirmed_analysis(
    manifest: ImportManifest,
    preview: ImportPreview,
    line_identities: CanonicalLineIdentitySidecar,
    canonical_commerce: CanonicalCommerceData,
) -> None:
    from cbsi.app.pipeline import analyze_transactions
    from cbsi.app.state import clear_analysis, progress_reporter

    clear_analysis()
    analysis_config = _analysis_config_for_profile(preview.profile)
    run = create_analysis_run(manifest, analysis_config, status="running")
    runs = list(st.session_state.get("stage12_analysis_runs", ()))
    runs.append(run)
    st.session_state["stage12_analysis_runs"] = runs
    status = st.status("Running confirmed import through analysis…", expanded=True)
    token = progress_reporter.set(lambda message: status.update(label=message))
    try:
        bundle = analyze_transactions(
            preview.transactions,
            config=analysis_config,
            duplicate_source=preview.duplicate_source,
            line_identity=line_identities,
            external_line_ids=preview.external_line_ids,
            canonical_commerce=canonical_commerce,
            import_manifest=manifest,
            analysis_run=run,
            progress=progress_reporter.get(),
        )
    except _ANALYSIS_ERRORS as error:
        status.update(label="Analysis failed. The confirmed import is retained.", state="error")
        runs[-1] = replace(run, status="error", error=f"{type(error).__name__}: {error}")
        st.session_state["stage12_analysis_runs"] = runs
        st.session_state["analysis_error"] = error
        st.error(f"Analysis failed for import `{manifest.import_id[:12]}`: {error}")
    else:
        status.update(label="Analysis complete. Results are ready.", state="complete")
        finalized_run = replace(
            run,
            status="ok",
            output_refs=("in-session:analysis_bundle",),
            model_versions=(
                ("segmentation", str(bundle.current.selection.selected.model)),
                ("historical_segmentation", str(bundle.historical.selection.selected.model)),
                ("churn", bundle.churn_selection.selected.model_name),
                ("pandas", pd.__version__),
                ("scikit-learn", _package_version("scikit-learn")),
            ),
        )
        runs[-1] = finalized_run
        st.session_state["stage12_analysis_runs"] = runs
        if bundle.import_manifest is manifest:
            bundle = replace(bundle, analysis_run=finalized_run)
        st.session_state["analysis_bundle"] = bundle
        st.session_state["analysis_fingerprint"] = None
        st.session_state["analysis_error"] = None
        st.success(
            f"Import confirmed. Analysis run `{finalized_run.analysis_run_id[:12]}` is ready; "
            "select an analysis page in the sidebar to explore results."
        )
    finally:
        progress_reporter.reset(token)


def _render_history() -> None:
    manifests = tuple(st.session_state.get("stage12_import_history", ()))
    lineage_history = tuple(st.session_state.get("stage12_line_identity_history", ()))
    attempts = tuple(st.session_state.get("stage12_import_attempts", ()))
    runs = tuple(st.session_state.get("stage12_analysis_runs", ()))
    if not manifests and not attempts and not runs:
        return
    with st.expander("In-session import and analysis history"):
        if manifests:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Import ID": manifest.import_id[:12],
                            "Source": manifest.source.filename,
                            "Kind": manifest.source.kind,
                            "Datasets": ", ".join(manifest.dataset_selection),
                            "Imported at": manifest.imported_at,
                            "Rows": sum(value for _, value in manifest.row_accounting),
                            "Canonical line IDs": next(
                                (
                                    len(item.line_ids)
                                    for item in lineage_history
                                    if item.import_id == manifest.import_id
                                ),
                                0,
                            ),
                        }
                        for manifest in manifests
                    ]
                ),
                hide_index=True,
                alt="Confirmed imports retained in this session",
            )
        if lineage_history:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Import ID": sidecar.import_id[:12],
                            "Transaction row": row.transaction_row_index + 1,
                            "Line ID": row.line_id,
                            "External line ID": row.external_line_id,
                            "Line ID source": row.line_id_source,
                        }
                        for sidecar in lineage_history
                        for row in sidecar.iter_rows(limit=20)
                    ]
                ),
                hide_index=True,
                alt="Sample of canonical line identities retained for confirmed imports",
            )
        if attempts:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Source": attempt.filename,
                            "Content hash": attempt.content_hash[:12],
                            "Attempted at": attempt.attempted_at,
                            "Outcome": attempt.outcome,
                        }
                        for attempt in attempts
                    ]
                ),
                hide_index=True,
                alt="Failed, blocked or rejected import attempts retained in this session",
            )
        if runs:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Run ID": run.analysis_run_id[:12],
                            "Import ID": run.import_id[:12],
                            "Status": run.status,
                            "Executed at": run.executed_at,
                            "Error": run.error,
                        }
                        for run in runs
                    ]
                ),
                hide_index=True,
                alt="Analysis runs linked to confirmed imports",
            )


def _encoding_value(value: str) -> str | None:
    return {
        "Auto-detect": None,
        "UTF-8": "utf-8-sig",
        "Windows-1252": "cp1252",
    }[value]


def _delimiter_value(value: str) -> str | None:
    return {
        "Auto-detect": None,
        "Comma": ",",
        "Semicolon": ";",
        "Tab": "\t",
        "Pipe": "|",
    }[value]


def _package_version(package: str) -> str:
    from importlib.metadata import version

    return version(package)
