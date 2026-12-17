from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

import pandas as pd

from cbsi.config import DEFAULT_INDUSTRY_PROFILE, IndustryProfile
from cbsi.data.canonical_commerce import (
    CanonicalCommerceData,
    CanonicalValidationError,
    normalize_commerce,
)
from cbsi.data.line_identity import (
    CanonicalLineIdentitySidecar,
    build_canonical_line_identity_sidecar,
    validate_external_line_ids,
)
from cbsi.data.provenance import (
    MappingEntry,
    SourceColumn,
    SourceReference,
    ValidationEntry,
    create_import_manifest,
)
from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.preprocessing.transactions import (
    DataQualityReport,
    require_timezone_naive_dates,
    split_transactions,
)

_PREVIEW_ROWS: Final[int] = 100
_TEXT_FIELDS: Final[tuple[str, ...]] = (
    "invoice_no",
    "stock_code",
    "description",
    "customer_id",
    "country",
)
_NUMERIC_FIELDS: Final[tuple[str, ...]] = ("quantity", "unit_price")
_SUPPORTED_SUFFIXES: Final[tuple[str, ...]] = (".csv", ".xlsx")
EXTERNAL_LINE_ID_FIELD: Final[str] = "external_line_id"
_SHAPE_TYPES: Final[dict[str, str]] = {
    "identifier": "text",
    "text": "text",
    "numeric": "numeric",
    "date": "date",
}


@dataclass(frozen=True)
class TableInspection:
    name: str
    columns: tuple[str, ...]
    sample: pd.DataFrame
    sample_dtypes: tuple[tuple[str, str], ...]
    non_null_counts: tuple[tuple[str, int], ...]
    distinct_counts: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class SourceInspection:
    kind: str
    filename: str
    content_hash: str
    byte_size: int
    mtime_ns: int | None
    encoding: str | None
    delimiter: str | None
    has_header: bool
    tables: tuple[TableInspection, ...]


@dataclass(frozen=True)
class ColumnSuggestion:
    source_column: str
    target_field: str | None
    confidence: float | None
    evidence: tuple[str, ...]
    candidates: tuple[str, ...] = ()


@dataclass(frozen=True)
class ColumnChoice:
    source_column: str
    target_field: str | None
    constant_value: str | None = None


@dataclass(frozen=True)
class ConversionSummary:
    field: str
    converted: int
    failed: int
    empty: int


@dataclass(frozen=True)
class ImportFinding:
    rule_id: str
    severity: str
    affected_rows: int
    message: str
    example_rows: tuple[int, ...] = ()


class ImportValidationError(ValueError):
    """Blocking import or mapping validation error carrying structured findings."""

    def __init__(
        self,
        message: str,
        *,
        findings: tuple[ImportFinding, ...] = (),
    ) -> None:
        super().__init__(message)
        self.findings = findings


@dataclass(frozen=True)
class ImportPreview:
    inspection: SourceInspection
    dataset_selection: tuple[str, ...]
    transactions: pd.DataFrame
    duplicate_source: pd.DataFrame
    external_line_ids: tuple[str | None, ...]
    mapping: tuple[MappingEntry, ...]
    source_columns: tuple[SourceColumn, ...]
    parsing_config: tuple[tuple[str, str], ...]
    quality: DataQualityReport
    findings: tuple[ImportFinding, ...]
    conversions: tuple[ConversionSummary, ...]
    row_accounting: tuple[tuple[str, int], ...]
    row_diagnostics: tuple[tuple[str, int], ...]
    line_identity: CanonicalLineIdentitySidecar | None = None
    canonical_commerce: CanonicalCommerceData | None = None
    canonical_source: pd.DataFrame | None = None
    profile: IndustryProfile = DEFAULT_INDUSTRY_PROFILE
    trim_text: bool = False

    @property
    def warnings(self) -> tuple[ImportFinding, ...]:
        return tuple(finding for finding in self.findings if finding.severity == "warning")


def inspect_source(
    content: bytes,
    filename: str,
    *,
    encoding: str | None = None,
    delimiter: str | None = None,
    has_header: bool = True,
    mtime_ns: int | None = None,
) -> SourceInspection:
    """Inspect CSV or XLSX headers and bounded samples without importing rows."""
    suffix = Path(filename).suffix.lower()
    if suffix not in _SUPPORTED_SUFFIXES:
        raise ValueError(f"Only CSV and .xlsx files are supported, got {suffix or 'no extension'}.")
    if not content:
        raise ValueError("The selected source file is empty.")
    content_hash = hashlib.sha256(content).hexdigest()

    if suffix == ".csv":
        selected_encoding = encoding or _detect_encoding(content)
        selected_delimiter = delimiter or _detect_delimiter(content, selected_encoding)
        sample = pd.read_csv(
            io.BytesIO(content),
            encoding=selected_encoding,
            sep=selected_delimiter,
            header=0 if has_header else None,
            nrows=_PREVIEW_ROWS,
            dtype=str,
        )
        sample = _normalize_headers(sample, has_header=has_header)
        csv_tables: tuple[TableInspection, ...] = (_table_inspection(filename, sample),)
        return SourceInspection(
            kind="csv",
            filename=filename,
            content_hash=content_hash,
            byte_size=len(content),
            mtime_ns=mtime_ns,
            encoding=selected_encoding,
            delimiter=selected_delimiter,
            has_header=has_header,
            tables=csv_tables,
        )

    with pd.ExcelFile(io.BytesIO(content)) as workbook:
        if not workbook.sheet_names:
            raise ValueError("The Excel workbook does not contain any worksheets.")
        tables: tuple[TableInspection, ...] = tuple(
            _table_inspection(
                sheet,
                _normalize_headers(
                    pd.read_excel(workbook, sheet_name=sheet, nrows=_PREVIEW_ROWS),
                    has_header=True,
                ),
            )
            for sheet in workbook.sheet_names
        )
    return SourceInspection(
        kind="excel",
        filename=filename,
        content_hash=content_hash,
        byte_size=len(content),
        mtime_ns=mtime_ns,
        encoding=None,
        delimiter=None,
        has_header=True,
        tables=tables,
    )


def suggest_mappings(
    inspection: SourceInspection,
    *,
    selected_datasets: tuple[str, ...] | None = None,
    profile: IndustryProfile = DEFAULT_INDUSTRY_PROFILE,
) -> tuple[tuple[ColumnSuggestion, ...], tuple[str, ...]]:
    """Return deterministic, evidence-bearing header suggestions and ambiguities."""
    tables = _selected_tables(inspection, selected_datasets)
    columns = _compatible_columns(tables)
    aliases: dict[str, set[str]] = {}
    for field, names in profile.column_recognition.column_synonyms:
        aliases.setdefault(_normalize_name(field), set()).add(field)
        for name in names:
            aliases.setdefault(_normalize_name(name), set()).add(field)
    for adapter in profile.source_adapters:
        for rename in adapter.column_mapping:
            aliases.setdefault(_normalize_name(rename.source_name), set()).add(
                rename.canonical_name
            )

    suggestions: list[ColumnSuggestion] = []
    for column in columns:
        matching = tuple(sorted(aliases.get(_normalize_name(column), ())))
        if not matching:
            suggestions.append(
                ColumnSuggestion(
                    source_column=column,
                    target_field=None,
                    confidence=None,
                    evidence=("No exact canonical or configured synonym matched this header.",),
                )
            )
            continue
        sample = tables[0].sample[column]
        if len(matching) > 1:
            suggestions.append(
                ColumnSuggestion(
                    source_column=column,
                    target_field=None,
                    confidence=None,
                    evidence=("Header matches multiple canonical fields.",),
                    candidates=matching,
                )
            )
            continue
        target = matching[0]
        hint = dict(profile.column_recognition.value_shape_hints)[target]
        compatible, shape_evidence = _sample_type_evidence(sample, hint)
        confidence = (
            1.0
            if compatible
            else profile.column_recognition.low_confidence_threshold / 2
        )
        suggestions.append(
            ColumnSuggestion(
                source_column=column,
                target_field=target,
                confidence=confidence,
                evidence=(
                    "Header exactly matches a canonical name or configured synonym.",
                    *shape_evidence,
                ),
            )
        )

    target_sources: dict[str, list[str]] = {}
    for suggestion in suggestions:
        if suggestion.target_field is not None:
            target_sources.setdefault(suggestion.target_field, []).append(
                suggestion.source_column
            )
    ambiguities = [
        f"Multiple source columns suggest {target!r}: {', '.join(sources)}."
        for target, sources in target_sources.items()
        if len(sources) > 1
    ]
    ambiguities.extend(
        f"Source column {suggestion.source_column!r} could map to "
        f"{', '.join(suggestion.candidates)}."
        for suggestion in suggestions
        if suggestion.candidates
    )
    return tuple(suggestions), tuple(ambiguities)


def _blocking(
    rule_id: str,
    message: str,
    *,
    affected_rows: int = 0,
    example_rows: tuple[int, ...] = (),
) -> ImportValidationError:
    return ImportValidationError(
        message,
        findings=(
            ImportFinding(
                rule_id=rule_id,
                severity="blocking",
                affected_rows=affected_rows,
                message=message,
                example_rows=example_rows,
            ),
        ),
    )


def build_import_preview(
    content: bytes,
    inspection: SourceInspection,
    selected_datasets: tuple[str, ...],
    choices: tuple[ColumnChoice, ...],
    *,
    profile: IndustryProfile = DEFAULT_INDUSTRY_PROFILE,
    trim_text: bool = False,
) -> ImportPreview:
    """Read all selected rows, validate the mapping, and build a bounded preview."""
    if hashlib.sha256(content).hexdigest() != inspection.content_hash:
        raise _blocking(
            "source_changed",
            "The source changed after inspection. Inspect it again before importing.",
        )
    if profile.required_fields != TRANSACTION_COLUMNS:
        raise _blocking(
            "incompatible_profile",
            "The selected profile is incompatible with the transaction analysis schema: "
            "required_fields must equal TRANSACTION_COLUMNS in canonical order.",
        )
    tables = _selected_tables(inspection, selected_datasets)
    source_columns = _compatible_columns(tables)
    selected_choices = tuple(choice for choice in choices if choice.target_field is not None)
    valid_targets = (*TRANSACTION_COLUMNS, EXTERNAL_LINE_ID_FIELD)
    if any(choice.target_field not in valid_targets for choice in selected_choices):
        raise _blocking(
            "invalid_target_field",
            "Mappings must target a canonical field or the optional source line ID.",
        )
    if any(
        choice.constant_value is not None
        and (choice.target_field != "country" or choice.source_column)
        for choice in selected_choices
    ):
        raise _blocking(
            "forbidden_constant",
            "User constants may fill the absent descriptive country field only; "
            "they cannot replace source values or fabricate behavioural fields.",
        )
    choice_sources = tuple(
        choice.source_column for choice in selected_choices if choice.constant_value is None
    )
    if len(set(choice_sources)) != len(choice_sources):
        raise _blocking(
            "duplicate_source_column_mapping",
            "Each source column may be assigned only once.",
        )
    if set(choice_sources) - set(source_columns):
        raise _blocking(
            "unknown_source_column",
            "The mapping contains a source column that is not in the selected data.",
        )

    target_fields = tuple(
        choice.target_field
        for choice in selected_choices
        if choice.target_field is not None
    )
    duplicates = sorted({field for field in target_fields if target_fields.count(field) > 1})
    if duplicates:
        raise _blocking(
            "double_mapped_target",
            "Each canonical field may be assigned only once; resolve duplicate mappings for "
            f"{duplicates}.",
        )
    missing_fields = [field for field in TRANSACTION_COLUMNS if field not in target_fields]
    if missing_fields:
        raise _blocking(
            "missing_required_field",
            f"Required canonical field(s) are unmapped: {missing_fields}.",
        )

    suggestions, _ = suggest_mappings(
        inspection, selected_datasets=selected_datasets, profile=profile
    )
    suggestion_by_column = {item.source_column: item for item in suggestions}
    mapping_entries = tuple(
        MappingEntry(
            source_column=choice.source_column or None,
            target_field=choice.target_field or "",
            origin=(
                "constant"
                if choice.constant_value is not None
                else (
                    "suggested"
                    if suggestion_by_column[choice.source_column].target_field
                    == choice.target_field
                    else "manual"
                )
            ),
            confidence=(
                None
                if choice.constant_value is not None
                else suggestion_by_column[choice.source_column].confidence
            ),
            suggested_field=(
                None
                if choice.constant_value is not None
                else suggestion_by_column[choice.source_column].target_field
            ),
            evidence=(
                ("User-supplied country constant.",)
                if choice.constant_value is not None
                else suggestion_by_column[choice.source_column].evidence
            ),
            constant_value=choice.constant_value,
        )
        for choice in selected_choices
    )

    source_choices = tuple(choice for choice in selected_choices if choice.constant_value is None)
    external_line_choice = next(
        (
            choice
            for choice in source_choices
            if choice.target_field == EXTERNAL_LINE_ID_FIELD
        ),
        None,
    )
    retail_compatible = _matches_retail_adapter(
        inspection,
        selected_datasets,
        source_columns,
        mapping_entries,
        profile,
        external_line_choice=external_line_choice,
    )
    full_tables = _read_selected_tables(
        content,
        inspection,
        selected_datasets,
        preserve_source_types=retail_compatible,
    )
    ragged_rows: list[int] = []
    for table in full_tables:
        if set(table.columns) != set(source_columns):
            raise _blocking(
                "schema_changed",
                f"Selected dataset {table.attrs['name']!r} has headers that differ from "
                "the inspected schema.",
            )
        ragged_rows.extend(table.attrs.get("ragged_rows", ()))
    raw = pd.concat(
        [table.loc[:, list(source_columns)] for table in full_tables],
        ignore_index=True,
    )
    if raw.empty:
        raise _blocking("empty_dataset", "The selected dataset contains no data rows.")

    canonical = raw.rename(
        columns={
            choice.source_column: choice.target_field
            for choice in source_choices
            if choice.target_field in TRANSACTION_COLUMNS
        }
    ).copy(deep=True)
    for choice in selected_choices:
        if choice.constant_value is not None and choice.target_field in TRANSACTION_COLUMNS:
            canonical[choice.target_field] = choice.constant_value
    canonical = canonical.loc[:, list(TRANSACTION_COLUMNS)]
    duplicate_source = canonical.copy(deep=True)
    if trim_text:
        canonical = _trim_text_fields(canonical)
    try:
        external_line_ids = (
            validate_external_line_ids(
                canonical,
                tuple(raw[external_line_choice.source_column].tolist()),
            )
            if external_line_choice is not None
            else (None,) * len(raw)
        )
    except ValueError as error:
        raise _blocking("duplicate_source_line_id", str(error)) from error
    try:
        canonical, canonical_source, conversions = _convert_fields(
            canonical,
            preserve_source_types=retail_compatible,
        )
    except ValueError as error:
        raise _blocking("timezone_aware_timestamps", str(error)) from error
    unconvertible = tuple(
        summary.field
        for summary in conversions
        if summary.field in (*_NUMERIC_FIELDS, "invoice_date")
        and summary.converted == 0
    )
    if unconvertible:
        counts = ", ".join(
            (
                f"{summary.field} (converted={summary.converted}, "
                f"failed={summary.failed}, empty={summary.empty})"
            )
            for summary in conversions
            if summary.field in unconvertible
        )
        raise _blocking(
            "unconvertible_required_field",
            "No non-empty values could be converted for required field(s) "
            f"{list(unconvertible)} ({counts}); revise the mapping or source format.",
            affected_rows=len(raw),
        )
    split = split_transactions(
        canonical,
        profile=profile,
        duplicate_source=duplicate_source,
    )
    row_accounting = tuple(
        (bucket.report_field, int(getattr(split.report, bucket.report_field)))
        for bucket in (
            next(item for item in profile.row_disposition.buckets if item.name == name)
            for name in profile.row_disposition.precedence
        )
    )
    row_diagnostics, example_rows = _diagnostics_and_examples(
        canonical,
        duplicate_source,
        split.report,
        profile=profile,
    )
    findings = list(
        _quality_findings(
            split.report,
            profile,
            conversions,
            identical_source_rows=int(duplicate_source.duplicated().sum()),
            example_rows=example_rows,
        )
    )
    if ragged_rows:
        findings.append(
            ImportFinding(
                rule_id="ragged_csv_rows",
                severity="warning",
                affected_rows=len(ragged_rows),
                message=(
                    f"{len(ragged_rows):,} CSV row(s) had fewer fields than the header row."
                ),
                example_rows=tuple(ragged_rows[:5]),
            )
        )
    unmapped_columns = tuple(column for column in source_columns if column not in choice_sources)
    if unmapped_columns:
        findings.append(
            ImportFinding(
                rule_id="unmapped_source_columns",
                severity="informational",
                affected_rows=0,
                message=(
                    "Unmapped source columns are ignored: "
                    f"{', '.join(unmapped_columns)}."
                ),
            )
        )
    parser_config = (
        ("encoding", inspection.encoding or "not-applicable"),
        ("delimiter", inspection.delimiter or "not-applicable"),
        ("has_header", str(inspection.has_header).lower()),
        ("date_parse_policy", "pandas.to_datetime(errors=coerce); timezone-naive required"),
        ("timestamp_mode", "source_local"),
        ("canonical_money_precision", "decimal(18,4)"),
        ("canonical_money_rounding", "round-half-even"),
        ("duplicate_policy", profile.duplicate_policy.policy),
        ("duplicate_policy_version", profile.duplicate_policy.version),
        ("trim_text", str(trim_text).lower()),
    )
    cleaning_transformations = [
        "Explicit source-to-canonical column mapping",
        "Canonical text, numeric and date conversion",
        f"Duplicate policy: {profile.duplicate_policy.policy}",
        "Profile-driven transaction classification",
    ]
    if trim_text:
        cleaning_transformations.insert(1, "Surrounding whitespace trimmed on text fields")
    preview = ImportPreview(
        inspection=inspection,
        dataset_selection=selected_datasets,
        transactions=canonical,
        duplicate_source=duplicate_source,
        external_line_ids=external_line_ids,
        mapping=mapping_entries,
        source_columns=tuple(
            SourceColumn(name=column, inferred_dtype=_sample_dtype(tables, column))
            for column in source_columns
        ),
        parsing_config=parser_config,
        quality=split.report,
        findings=tuple(findings),
        conversions=conversions,
        row_accounting=row_accounting,
        row_diagnostics=row_diagnostics,
        canonical_source=canonical_source,
        profile=profile,
        trim_text=trim_text,
    )
    provisional_manifest = create_import_manifest(
        source=source_reference(inspection, profile=profile),
        dataset_selection=selected_datasets,
        source_columns=preview.source_columns,
        mapping=preview.mapping,
        parsing_config=preview.parsing_config,
        validation_results=validation_entries(preview),
        acknowledged_warnings=(),
        cleaning_transformations=tuple(cleaning_transformations),
        row_accounting=preview.row_accounting,
        row_diagnostics=preview.row_diagnostics,
        canonical_schema_version=profile.canonical_schema_version,
        industry_config_version=f"{profile.id}/{profile.version}",
    )
    line_identity = build_canonical_line_identity_sidecar(
        provisional_manifest.identity_key,
        canonical_source,
        external_line_ids=external_line_ids,
    )
    try:
        canonical_commerce = normalize_commerce(
            provisional_manifest.identity_key,
            canonical_source,
            line_identity,
            external_line_ids=external_line_ids,
            profile=profile,
            duplicate_source=duplicate_source,
            engine_projection=canonical,
        )
    except CanonicalValidationError as error:
        blocking_findings = tuple(
            ImportFinding(
                rule_id=finding.rule_id,
                severity=finding.severity,
                affected_rows=finding.affected_rows,
                message=finding.message,
                example_rows=finding.example_rows,
            )
            for finding in error.findings
        )
        raise ImportValidationError(str(error), findings=blocking_findings) from error
    canonical_findings = tuple(
        ImportFinding(
            rule_id=finding.rule_id,
            severity=finding.severity,
            affected_rows=finding.affected_rows,
            message=finding.message,
            example_rows=finding.example_rows,
        )
        for finding in canonical_commerce.findings
    )
    return replace(
        preview,
        findings=(*preview.findings, *canonical_findings),
        line_identity=line_identity,
        canonical_commerce=canonical_commerce,
    )


def source_reference(
    inspection: SourceInspection,
    *,
    profile: IndustryProfile = DEFAULT_INDUSTRY_PROFILE,
) -> SourceReference:
    adapter = next(
        (item for item in profile.source_adapters if item.kind == inspection.kind),
        None,
    )
    if adapter is None:
        adapter_id = inspection.kind
        adapter_version = "1.0.0"
    else:
        adapter_id = profile.id
        adapter_version = profile.version
    return SourceReference(
        kind=inspection.kind,
        adapter_id=adapter_id,
        adapter_version=adapter_version,
        filename=inspection.filename,
        byte_size=inspection.byte_size,
        mtime_ns=inspection.mtime_ns,
        content_hash=inspection.content_hash,
    )


def validation_entries(preview: ImportPreview) -> tuple[ValidationEntry, ...]:
    return tuple(
        ValidationEntry(
            rule_id=finding.rule_id,
            severity=finding.severity,
            affected_rows=finding.affected_rows,
            message=finding.message,
            example_rows=finding.example_rows,
        )
        for finding in preview.findings
    )


def _detect_encoding(content: bytes) -> str:
    try:
        content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "cp1252"
    return "utf-8-sig"


def _detect_delimiter(content: bytes, encoding: str) -> str:
    sample = content[:65_536].decode(encoding)
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error as error:
        raise ValueError(
            "Could not detect the CSV delimiter. Select a delimiter explicitly."
        ) from error
    return dialect.delimiter


def _normalize_headers(frame: pd.DataFrame, *, has_header: bool) -> pd.DataFrame:
    result = frame.copy()
    if not has_header:
        result.columns = [f"Column {index + 1}" for index in range(len(result.columns))]
    else:
        result.columns = [str(column) for column in result.columns]
    if not result.columns.size:
        raise ValueError("The selected dataset has no columns.")
    if result.columns.duplicated().any():
        duplicates = result.columns[result.columns.duplicated()].tolist()
        raise ValueError(f"Duplicate source column names must be resolved first: {duplicates}.")
    return result


def _table_inspection(name: str, sample: pd.DataFrame) -> TableInspection:
    if sample.empty:
        raise ValueError(f"Dataset {name!r} contains headers but no data rows.")
    return TableInspection(
        name=name,
        columns=tuple(sample.columns),
        sample=sample.head(_PREVIEW_ROWS).copy(deep=True),
        sample_dtypes=tuple((str(column), str(dtype)) for column, dtype in sample.dtypes.items()),
        non_null_counts=tuple(
            (str(column), int(count)) for column, count in sample.notna().sum().items()
        ),
        distinct_counts=tuple(
            (str(column), int(count)) for column, count in sample.nunique(dropna=True).items()
        ),
    )


def _selected_tables(
    inspection: SourceInspection,
    selected_datasets: tuple[str, ...] | None,
) -> tuple[TableInspection, ...]:
    if selected_datasets is None:
        selected_datasets = (
            (inspection.tables[0].name,) if inspection.kind == "csv" else ()
        )
    if not selected_datasets:
        raise ValueError("Select at least one worksheet before continuing.")
    if len(set(selected_datasets)) != len(selected_datasets):
        raise ValueError("A worksheet may be selected only once.")
    by_name = {table.name: table for table in inspection.tables}
    missing = [name for name in selected_datasets if name not in by_name]
    if missing:
        raise ValueError(f"Selected dataset(s) are not present in the inspected source: {missing}.")
    return tuple(by_name[name] for name in selected_datasets)


def _compatible_columns(tables: tuple[TableInspection, ...]) -> tuple[str, ...]:
    expected = tables[0].columns
    expected_set = set(expected)
    for table in tables[1:]:
        if set(table.columns) != expected_set:
            raise ValueError(
                "Selected worksheets have incompatible headers after source selection. "
                f"{tables[0].name!r} and {table.name!r} must contain the same columns."
            )
    return expected


def _read_selected_tables(
    content: bytes,
    inspection: SourceInspection,
    selected_datasets: tuple[str, ...],
    *,
    preserve_source_types: bool = False,
) -> list[pd.DataFrame]:
    if inspection.kind == "csv":
        encoding = inspection.encoding or "utf-8-sig"
        delimiter = inspection.delimiter or ","
        ragged_rows, extra_field_rows = _inspect_csv_rows(
            content,
            encoding=encoding,
            delimiter=delimiter,
            has_header=inspection.has_header,
        )
        if extra_field_rows:
            raise _blocking(
                "source_parse_error",
                "CSV contains rows with more fields than the header row.",
                affected_rows=len(extra_field_rows),
                example_rows=tuple(extra_field_rows[:5]),
            )
        try:
            frame = pd.read_csv(
                io.BytesIO(content),
                encoding=encoding,
                sep=delimiter,
                header=0 if inspection.has_header else None,
                dtype=str,
            )
        except (UnicodeDecodeError, pd.errors.ParserError, csv.Error, ValueError) as error:
            raise _blocking(
                "source_parse_error",
                f"Full CSV read failed: {error}",
            ) from error
        frame = _normalize_headers(frame, has_header=inspection.has_header)
        frame.attrs["name"] = selected_datasets[0]
        frame.attrs["ragged_rows"] = ragged_rows
        return [frame]
    with pd.ExcelFile(io.BytesIO(content)) as workbook:
        missing = [name for name in selected_datasets if name not in workbook.sheet_names]
        if missing:
            raise ValueError(f"The workbook no longer contains selected worksheet(s): {missing}.")
        frames = []
        for sheet in selected_datasets:
            frame = (
                pd.read_excel(workbook, sheet_name=sheet)
                if preserve_source_types
                else pd.read_excel(workbook, sheet_name=sheet, dtype=str)
            )
            frame = _normalize_headers(frame, has_header=True)
            frame.attrs["name"] = sheet
            frame.attrs["ragged_rows"] = ()
            frames.append(frame)
    return frames


def _inspect_csv_rows(
    content: bytes,
    *,
    encoding: str,
    delimiter: str,
    has_header: bool,
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    try:
        text = content.decode(encoding)
    except UnicodeDecodeError as error:
        raise _blocking(
            "source_parse_error",
            f"CSV decoding failed beyond inspection sample using {encoding}: {error}",
        ) from error
    ragged_short: list[int] = []
    ragged_long: list[int] = []
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        first = next(reader, None)
        if first is None:
            return (), ()
        expected_width = len(first)
        start_index = 1 if has_header else 2
        if not has_header and expected_width == 0:
            return (), ()
        for row_number, row in enumerate(reader, start=start_index):
            if not row:
                continue
            if len(row) < expected_width:
                ragged_short.append(row_number)
            elif len(row) > expected_width:
                ragged_long.append(row_number)
    except csv.Error as error:
        raise _blocking(
            "source_parse_error",
            f"CSV syntax error detected during full-file validation: {error}",
        ) from error
    return tuple(ragged_short), tuple(ragged_long)


def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _sample_type_evidence(sample: pd.Series, shape_hint: str) -> tuple[bool, tuple[str, ...]]:
    non_null = sample.dropna()
    if non_null.empty:
        return False, ("The bounded sample contains no non-empty values for type evidence.",)
    expected_type = _SHAPE_TYPES[shape_hint]
    if expected_type == "text":
        return True, ("Text/identifier values are retained without numeric coercion.",)
    if expected_type == "numeric":
        parsed = pd.to_numeric(non_null, errors="coerce")
    else:
        parsed = pd.to_datetime(non_null, errors="coerce")
    ratio = float(parsed.notna().mean())
    return (
        ratio >= 0.8,
        (f"{ratio:.0%} of non-empty sample values parse as {expected_type}.",),
    )


def _sample_dtype(tables: tuple[TableInspection, ...], column: str) -> str:
    for table in tables:
        for name, dtype in table.sample_dtypes:
            if name == column:
                return dtype
    return "unknown"


def _trim_text_fields(frame: pd.DataFrame) -> pd.DataFrame:
    trimmed = frame.copy(deep=True)
    for field in _TEXT_FIELDS:
        values = trimmed[field]
        trimmed[field] = values.map(
            lambda value: value.strip() if isinstance(value, str) else value
        )
    return trimmed


def _convert_fields(
    canonical: pd.DataFrame,
    *,
    preserve_source_types: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, tuple[ConversionSummary, ...]]:
    converted = canonical.copy(deep=True)
    canonical_source = canonical.copy(deep=True)
    summaries: list[ConversionSummary] = []
    for field in TRANSACTION_COLUMNS:
        raw = converted[field]
        if field in _TEXT_FIELDS:
            values = raw.astype("string")
            canonical_source[field] = values
        elif field in _NUMERIC_FIELDS:
            values = pd.to_numeric(raw, errors="coerce")
        else:
            values = pd.to_datetime(raw, errors="coerce")
            require_timezone_naive_dates(values, "Source dates")
            canonical_source[field] = values
        empty = int(raw.isna().sum())
        failed = int((raw.notna() & values.isna()).sum())
        summaries.append(
            ConversionSummary(
                field=field,
                converted=len(raw) - empty - failed,
                failed=failed,
                empty=empty,
            )
        )
        if not preserve_source_types or field == "invoice_date":
            converted[field] = values
    return converted, canonical_source, tuple(summaries)


def _diagnostics_and_examples(
    canonical: pd.DataFrame,
    duplicate_source: pd.DataFrame,
    report: DataQualityReport,
    *,
    profile: IndustryProfile,
) -> tuple[tuple[tuple[str, int], ...], dict[str, tuple[int, ...]]]:
    import numpy as np

    dup_mask = (
        duplicate_source.loc[:, list(TRANSACTION_COLUMNS)].reset_index(drop=True).duplicated()
        if profile.duplicate_policy.policy == "collapse_exact"
        else pd.Series(False, index=range(len(canonical)))
    )
    working = canonical.loc[:, list(TRANSACTION_COLUMNS)].reset_index(drop=True).copy(deep=True)
    working["invoice_date"] = pd.to_datetime(working["invoice_date"], errors="coerce")
    working["quantity"] = pd.to_numeric(working["quantity"], errors="coerce")
    working["unit_price"] = pd.to_numeric(working["unit_price"], errors="coerce")

    prefix = profile.return_rules.cancellation_invoice_prefix
    cancelled = working["invoice_no"].astype("string").str.startswith(prefix, na=False)
    neg_qty = (
        working["quantity"].lt(0)
        if profile.return_rules.negative_quantity_is_return
        else pd.Series(False, index=working.index)
    )
    ret_or_cancel = cancelled | neg_qty
    missing_cust = working["customer_id"].isna()
    valid_date = working["invoice_date"].notna()
    valid_qty = np.isfinite(working["quantity"]) & working["quantity"].gt(0)
    valid_price = np.isfinite(working["unit_price"]) & working["unit_price"].gt(0)

    non_dup = ~dup_mask
    ret_mask = non_dup & ~missing_cust & ret_or_cancel
    unusable_ret = ret_mask & ~(valid_date & np.isfinite(working["quantity"]))
    cancellation_rows = int((ret_mask & cancelled).sum())
    return_missing_customer_rows = int((non_dup & missing_cust & ret_or_cancel).sum())
    negative_quantity_return_rows = int((ret_mask & working["quantity"].lt(0)).sum())

    row_diagnostics = (
        ("usable_return_rows", report.usable_return_rows),
        ("unusable_return_rows", report.unusable_return_rows),
        ("cancellation_rows", cancellation_rows),
        ("return_missing_customer_rows", return_missing_customer_rows),
        ("negative_quantity_return_rows", negative_quantity_return_rows),
    )

    def _rows(mask: pd.Series) -> tuple[int, ...]:
        indices = mask[mask].index.tolist()[:5]
        return tuple(int(idx) + 1 for idx in indices)

    examples = {
        "duplicate_rows": _rows(dup_mask),
        "missing_customer": _rows(non_dup & missing_cust),
        "returns": _rows(ret_mask),
        "invalid_date": _rows(non_dup & ~missing_cust & ~ret_or_cancel & ~valid_date),
        "invalid_quantity": _rows(
            non_dup & ~missing_cust & ~ret_or_cancel & valid_date & ~valid_qty
        ),
        "invalid_price": _rows(
            non_dup & ~missing_cust & ~ret_or_cancel & valid_date & valid_qty & ~valid_price
        ),
        "unusable_returns": _rows(unusable_ret),
    }
    return row_diagnostics, examples


def _matches_retail_adapter(
    inspection: SourceInspection,
    selected_datasets: tuple[str, ...],
    source_columns: tuple[str, ...],
    mapping: tuple[MappingEntry, ...],
    profile: IndustryProfile,
    *,
    external_line_choice: ColumnChoice | None = None,
) -> bool:
    if inspection.kind != "excel":
        return False
    adapter = next(
        (
            candidate
            for candidate in profile.source_adapters
            if candidate.kind == "excel"
        ),
        None,
    )
    if adapter is None or selected_datasets != adapter.expected_sheets:
        return False
    adapter_columns = tuple(rename.source_name for rename in adapter.column_mapping)
    adapter_mapping = {
        rename.source_name: rename.canonical_name for rename in adapter.column_mapping
    }
    extra_source_column = (
        external_line_choice.source_column if external_line_choice is not None else None
    )
    source_columns = tuple(column for column in source_columns if column != extra_source_column)
    chosen_mapping = {
        entry.source_column: entry.target_field
        for entry in mapping
        if entry.origin != "constant" and entry.target_field in TRANSACTION_COLUMNS
    }
    return (
        set(source_columns) == set(adapter_columns)
        and chosen_mapping == adapter_mapping
    )


def _quality_findings(
    report: DataQualityReport,
    profile: IndustryProfile,
    conversions: tuple[ConversionSummary, ...],
    *,
    identical_source_rows: int,
    example_rows: dict[str, tuple[int, ...]] | None = None,
) -> tuple[ImportFinding, ...]:
    examples = example_rows or {}
    findings: list[ImportFinding] = []
    for rule_id, severity, rows, message in (
        (
            "duplicate_rows",
            "warning" if report.duplicate_rows else "informational",
            report.duplicate_rows,
            "Exact duplicate source rows are collapsed by the selected profile policy.",
        ),
        (
            "missing_customer",
            "warning" if report.missing_customer_rows else "informational",
            report.missing_customer_rows,
            "Rows without a customer identifier are excluded from customer-level features.",
        ),
        (
            "returns",
            "informational",
            report.return_rows,
            "Return and cancellation rows are classified separately from purchases.",
        ),
        (
            "invalid_date",
            "warning" if report.invalid_date_rows else "informational",
            report.invalid_date_rows,
            "Rows with invalid dates are excluded from customer analysis.",
        ),
        (
            "invalid_quantity",
            "warning" if report.invalid_quantity_rows else "informational",
            report.invalid_quantity_rows,
            "Non-return rows with invalid quantities are excluded from customer analysis.",
        ),
        (
            "invalid_price",
            "warning" if report.invalid_price_rows else "informational",
            report.invalid_price_rows,
            "Non-return rows with invalid prices are excluded from customer analysis.",
        ),
        (
            "unusable_returns",
            "warning" if report.unusable_return_rows else "informational",
            report.unusable_return_rows,
            "These return rows have an invalid date or quantity and cannot contribute to "
            "customer return metrics.",
        ),
        (
            "currency_unknown",
            "warning" if report.eligible_purchase_rows else "informational",
            report.eligible_purchase_rows,
            "Currency is unknown; monetary amounts are preserved in source units and are not "
            "converted or compared across currencies.",
        ),
    ):
        if rows:
            findings.append(
                ImportFinding(
                    rule_id=rule_id,
                    severity=severity,
                    affected_rows=rows,
                    message=message,
                    example_rows=examples.get(rule_id, ()),
                )
            )
    if profile.duplicate_policy.policy == "preserve_all" and identical_source_rows:
        findings.append(
            ImportFinding(
                rule_id="identical_rows_preserved",
                severity="informational",
                affected_rows=identical_source_rows,
                message=(
                    f"{identical_source_rows:,} identical source row(s) were found and "
                    "preserved by the selected profile policy."
                ),
            )
        )
    for conversion in conversions:
        if conversion.field in _TEXT_FIELDS and conversion.failed:
            findings.append(
                ImportFinding(
                    rule_id=f"unparseable_{conversion.field}",
                    severity="warning",
                    affected_rows=conversion.failed,
                    message=(
                        f"{conversion.failed:,} non-empty {conversion.field} value(s) could "
                        "not be retained as text."
                    ),
                )
            )
        if (
            conversion.field in _TEXT_FIELDS
            and conversion.field != "customer_id"
            and conversion.empty
        ):
            findings.append(
                ImportFinding(
                    rule_id=f"missing_{conversion.field}",
                    severity="warning",
                    affected_rows=conversion.empty,
                    message=(
                        f"{conversion.empty:,} row(s) have no {conversion.field} value; "
                        "those rows are retained and no value is imputed."
                    ),
                )
            )
    return tuple(findings)
