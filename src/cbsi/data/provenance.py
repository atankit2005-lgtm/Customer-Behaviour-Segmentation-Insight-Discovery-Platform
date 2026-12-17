from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, is_dataclass
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from cbsi.app.pipeline import AnalysisConfig


def canonical_json(value: object) -> str:
    """Serialize provenance values deterministically for hashing and display."""
    return json.dumps(
        _json_value(value),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def canonical_sha256(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _json_value(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return _json_value(asdict(value))
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "item"):
        return _json_value(value.item())
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"Value of type {type(value).__name__} is not provenance-serializable")


@dataclass(frozen=True)
class SourceReference:
    kind: str
    adapter_id: str
    adapter_version: str
    filename: str
    byte_size: int
    mtime_ns: int | None
    content_hash: str
    timezone: str = "unknown"
    timestamp_mode: str = "source_local"


@dataclass(frozen=True)
class SourceColumn:
    name: str
    inferred_dtype: str


@dataclass(frozen=True)
class MappingEntry:
    source_column: str | None
    target_field: str
    origin: str
    confidence: float | None
    suggested_field: str | None
    evidence: tuple[str, ...]
    constant_value: str | None = None


@dataclass(frozen=True)
class ValidationEntry:
    rule_id: str
    severity: str
    affected_rows: int
    message: str
    example_rows: tuple[int, ...] = ()


@dataclass(frozen=True)
class WarningAcknowledgement:
    rule_id: str
    affected_rows: int
    acknowledged_at: str


@dataclass(frozen=True)
class ImportAttempt:
    filename: str
    content_hash: str
    attempted_at: str
    outcome: str


@dataclass(frozen=True)
class ImportManifest:
    manifest_version: str
    import_id: str
    identity_key: str
    source: SourceReference
    imported_at: str
    dataset_selection: tuple[str, ...]
    source_columns: tuple[SourceColumn, ...]
    mapping: tuple[MappingEntry, ...]
    mapping_profile: str | None
    mapping_digest: str
    parsing_config: tuple[tuple[str, str], ...]
    parsing_digest: str
    validation_results: tuple[ValidationEntry, ...]
    acknowledged_warnings: tuple[WarningAcknowledgement, ...]
    cleaning_transformations: tuple[str, ...]
    row_accounting: tuple[tuple[str, int], ...]
    row_diagnostics: tuple[tuple[str, int], ...]
    canonical_schema_version: str
    industry_config_version: str


@dataclass(frozen=True)
class AnalysisRun:
    analysis_run_id: str
    import_id: str
    analysis_config_json: str
    target_definition_json: str
    industry_config_version: str
    canonical_schema_version: str
    executed_at: str
    status: str
    error: str | None
    output_refs: tuple[str, ...]
    model_versions: tuple[tuple[str, str], ...]


def create_import_manifest(
    *,
    source: SourceReference,
    dataset_selection: tuple[str, ...],
    source_columns: tuple[SourceColumn, ...],
    mapping: tuple[MappingEntry, ...],
    parsing_config: tuple[tuple[str, str], ...],
    validation_results: tuple[ValidationEntry, ...],
    acknowledged_warnings: tuple[WarningAcknowledgement, ...],
    cleaning_transformations: tuple[str, ...],
    row_accounting: tuple[tuple[str, int], ...],
    row_diagnostics: tuple[tuple[str, int], ...],
    canonical_schema_version: str,
    industry_config_version: str,
    mapping_profile: str | None = None,
    imported_at: str | None = None,
) -> ImportManifest:
    mapping_payload = tuple(mapping)
    confirmed_mapping = tuple(
        {
            "source_column": entry.source_column,
            "target_field": entry.target_field,
            "origin": entry.origin,
            "constant_value": entry.constant_value,
        }
        for entry in mapping_payload
    )
    parsing_payload = tuple(parsing_config)
    mapping_digest = canonical_sha256(confirmed_mapping)
    parsing_digest = canonical_sha256(parsing_payload)
    identity = {
        "source_content_hash": source.content_hash,
        "source_kind": source.kind,
        "source_adapter": (source.adapter_id, source.adapter_version),
        "dataset_selection": dataset_selection,
        "canonical_schema_version": canonical_schema_version,
        "industry_config_version": industry_config_version,
        "mapping_digest": mapping_digest,
        "parsing_digest": parsing_digest,
    }
    identity_key = canonical_sha256(identity)
    return ImportManifest(
        manifest_version="1.0.0",
        import_id=identity_key,
        identity_key=identity_key,
        source=source,
        imported_at=imported_at or _utc_now(),
        dataset_selection=dataset_selection,
        source_columns=source_columns,
        mapping=mapping_payload,
        mapping_profile=mapping_profile,
        mapping_digest=mapping_digest,
        parsing_config=parsing_payload,
        parsing_digest=parsing_digest,
        validation_results=validation_results,
        acknowledged_warnings=acknowledged_warnings,
        cleaning_transformations=cleaning_transformations,
        row_accounting=row_accounting,
        row_diagnostics=row_diagnostics,
        canonical_schema_version=canonical_schema_version,
        industry_config_version=industry_config_version,
    )


def create_analysis_run(
    manifest: ImportManifest,
    config: AnalysisConfig,
    *,
    status: str,
    error: str | None = None,
    output_refs: tuple[str, ...] = (),
    model_versions: tuple[tuple[str, str], ...] = (),
    executed_at: str | None = None,
) -> AnalysisRun:
    if status not in {"running", "ok", "error"}:
        raise ValueError("Analysis run status must be 'running', 'ok' or 'error'")
    if (status == "error") != (error is not None):
        raise ValueError("Analysis run errors must be present only for error status")
    target = config.profile.target_definition
    return AnalysisRun(
        analysis_run_id=str(uuid4()),
        import_id=manifest.import_id,
        analysis_config_json=canonical_json(
            {
                "k_values": config.k_values,
                "dbscan_eps_values": config.dbscan_eps_values,
                "dbscan_min_samples_values": config.dbscan_min_samples_values,
                "silhouette_sample_size": config.silhouette_sample_size,
                "selection_criteria": config.selection_criteria,
                "prediction_window_days": config.prediction_window_days,
                "stability": config.stability,
                "profile_id": config.profile.id,
                "profile_version": config.profile.version,
            }
        ),
        target_definition_json=canonical_json(target),
        industry_config_version=f"{config.profile.id}/{config.profile.version}",
        canonical_schema_version=config.profile.canonical_schema_version,
        executed_at=executed_at or _utc_now(),
        status=status,
        error=error,
        output_refs=output_refs,
        model_versions=model_versions,
    )


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()
