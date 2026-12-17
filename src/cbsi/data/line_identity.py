from __future__ import annotations

import hashlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd

from cbsi.data.provenance import canonical_json
from cbsi.data.schema import TRANSACTION_COLUMNS


@dataclass(frozen=True, slots=True)
class CanonicalLineIdentity:
    transaction_row_index: int
    row_fingerprint: str
    line_id: str
    external_line_id: str | None
    line_id_source: str
    occurrence_index: int | None


@dataclass(frozen=True, slots=True)
class CanonicalLineIdentitySidecar:
    import_id: str
    row_fingerprints: tuple[str, ...]
    line_ids: tuple[str, ...]
    external_line_ids: tuple[str | None, ...]
    line_id_sources: tuple[str, ...]
    occurrence_indices: tuple[int | None, ...]

    def __post_init__(self) -> None:
        lengths = {
            len(self.row_fingerprints),
            len(self.line_ids),
            len(self.external_line_ids),
            len(self.line_id_sources),
            len(self.occurrence_indices),
        }
        if len(lengths) != 1:
            raise ValueError("Canonical line identity relation columns must have equal lengths.")
        if len(set(self.line_ids)) != len(self.line_ids):
            raise ValueError("Canonical line IDs must be unique within an import.")

    def iter_rows(self, *, limit: int | None = None) -> Iterator[CanonicalLineIdentity]:
        row_count = len(self.line_ids) if limit is None else min(limit, len(self.line_ids))
        for index in range(row_count):
            yield CanonicalLineIdentity(
                transaction_row_index=index,
                row_fingerprint=self.row_fingerprints[index],
                line_id=self.line_ids[index],
                external_line_id=self.external_line_ids[index],
                line_id_source=self.line_id_sources[index],
                occurrence_index=self.occurrence_indices[index],
            )

    def identities_for(
        self,
        transactions: pd.DataFrame,
        *,
        external_line_ids: Sequence[str | None] | None = None,
    ) -> tuple[CanonicalLineIdentity, ...]:
        """Resolve line identities by canonical row content, never by DataFrame index."""
        if external_line_ids is not None and len(external_line_ids) != len(transactions):
            raise ValueError("External line IDs must have the same number of rows as transactions.")
        match_by_source_id = external_line_ids is not None
        buckets: dict[tuple[str, str | None], list[CanonicalLineIdentity]] = {}
        for identity in self.iter_rows():
            source_id = identity.external_line_id if match_by_source_id else None
            buckets.setdefault(
                (identity.row_fingerprint, source_id), []
            ).append(identity)
        for identities in buckets.values():
            identities.sort(
                key=lambda identity: (
                    identity.occurrence_index is None,
                    identity.occurrence_index
                    if identity.occurrence_index is not None
                    else identity.line_id,
                )
            )
            if (
                not match_by_source_id
                and len(identities) > 1
                and any(identity.external_line_id is not None for identity in identities)
            ):
                raise ValueError(
                    "External line IDs are required to resolve repeated canonical rows."
                )

        resolved: list[CanonicalLineIdentity] = []
        rows = transactions.loc[:, list(TRANSACTION_COLUMNS)].itertuples(
            index=False, name=None
        )
        for index, row in enumerate(rows):
            record = dict(zip(TRANSACTION_COLUMNS, row, strict=True))
            row_fingerprint = _row_fingerprint(record)
            source_id = (
                _external_line_token(external_line_ids[index])
                if external_line_ids is not None
                else None
            )
            matching = buckets.get(
                (row_fingerprint, source_id if match_by_source_id else None)
            )
            if not matching:
                raise ValueError(
                    "Canonical line identities do not cover the supplied transaction rows."
                )
            identity = matching.pop(0)
            resolved.append(
                CanonicalLineIdentity(
                    transaction_row_index=index,
                    row_fingerprint=identity.row_fingerprint,
                    line_id=identity.line_id,
                    external_line_id=identity.external_line_id,
                    line_id_source=identity.line_id_source,
                    occurrence_index=identity.occurrence_index,
                )
            )
        return tuple(resolved)


@dataclass(frozen=True, slots=True)
class CanonicalLineIdentitySplit:
    imported: CanonicalLineIdentitySidecar
    purchases: CanonicalLineIdentitySidecar
    returns: CanonicalLineIdentitySidecar


def validate_external_line_ids(
    transactions: pd.DataFrame,
    external_line_ids: Sequence[str | None],
) -> tuple[str | None, ...]:
    if len(external_line_ids) != len(transactions):
        raise ValueError("External line IDs must have the same number of rows as transactions.")
    normalized = tuple(_external_line_token(value) for value in external_line_ids)
    duplicates: set[tuple[str | None, str]] = set()
    seen: set[tuple[str | None, str]] = set()
    for row, external_line_id in zip(
        transactions.loc[:, list(TRANSACTION_COLUMNS)].itertuples(index=False, name=None),
        normalized,
        strict=True,
    ):
        if external_line_id is None:
            continue
        record = dict(zip(TRANSACTION_COLUMNS, row, strict=True))
        key = (_text_token(record["invoice_no"]), external_line_id)
        if key in seen:
            duplicates.add(key)
        seen.add(key)
    if duplicates:
        transaction, external = sorted(
            duplicates,
            key=lambda item: (item[0] or "", item[1]),
        )[0]
        raise ValueError(
            "Duplicate source line ID within transaction "
            f"{transaction!r}: {external!r}."
        )
    return normalized


def sidecar_for_identities(
    import_id: str,
    transactions: pd.DataFrame,
    identities: Sequence[CanonicalLineIdentity],
) -> CanonicalLineIdentitySidecar:
    if len(identities) != len(transactions):
        raise ValueError("Canonical line identities must have the same row count as transactions.")
    row_fingerprints = tuple(
        _row_fingerprint(dict(zip(TRANSACTION_COLUMNS, row, strict=True)))
        for row in transactions.loc[:, list(TRANSACTION_COLUMNS)].itertuples(
            index=False, name=None
        )
    )
    return CanonicalLineIdentitySidecar(
        import_id=import_id,
        row_fingerprints=row_fingerprints,
        line_ids=tuple(identity.line_id for identity in identities),
        external_line_ids=tuple(identity.external_line_id for identity in identities),
        line_id_sources=tuple(identity.line_id_source for identity in identities),
        occurrence_indices=tuple(identity.occurrence_index for identity in identities),
    )


def build_canonical_line_identity_sidecar(
    import_id: str,
    transactions: pd.DataFrame,
    *,
    external_line_ids: Sequence[str | None] | None = None,
) -> CanonicalLineIdentitySidecar:
    """Build import-scoped line identities without changing the engine transaction frame."""
    if not isinstance(import_id, str) or not import_id:
        raise ValueError("A non-empty import identity is required to generate line IDs.")
    missing = [column for column in TRANSACTION_COLUMNS if column not in transactions.columns]
    if missing:
        raise ValueError(f"Transaction data is missing required column(s): {missing}")
    if external_line_ids is not None and len(external_line_ids) != len(transactions):
        raise ValueError("External line IDs must have the same number of rows as transactions.")

    normalized_external_ids = (
        validate_external_line_ids(transactions, external_line_ids)
        if external_line_ids is not None
        else (None,) * len(transactions)
    )
    line_ids: list[str] = []
    row_fingerprints: list[str] = []
    normalized_external_line_ids: list[str | None] = []
    line_id_sources: list[str] = []
    occurrence_indices: list[int | None] = []
    generated_occurrences: dict[bytes, int] = {}

    for row_index, row in enumerate(
        transactions.loc[:, list(TRANSACTION_COLUMNS)].itertuples(index=False, name=None)
    ):
        record = dict(zip(TRANSACTION_COLUMNS, row, strict=True))
        transaction_key = _text_token(record["invoice_no"])
        external_line_id = normalized_external_ids[row_index]
        row_fingerprints.append(_row_fingerprint(record))
        if external_line_id is not None:
            occurrence_index = None
            identity_payload: dict[str, object] = {
                "import_id": import_id,
                "transaction_key": transaction_key,
                "external_line_id": external_line_id,
            }
            line_id_source = "source_namespaced"
        else:
            business_key = _business_key(record, transaction_key)
            business_key_digest = hashlib.sha256(
                canonical_json(business_key).encode("utf-8")
            ).digest()
            occurrence_index = generated_occurrences.get(business_key_digest, 0)
            generated_occurrences[business_key_digest] = occurrence_index + 1
            identity_payload = {
                "import_id": import_id,
                "business_key": business_key,
                "occurrence_index": occurrence_index,
            }
            line_id_source = "generated_business_key"

        line_id = "line_" + hashlib.sha256(
            canonical_json(identity_payload).encode("utf-8")
        ).hexdigest()
        line_ids.append(line_id)
        normalized_external_line_ids.append(external_line_id)
        line_id_sources.append(line_id_source)
        occurrence_indices.append(occurrence_index)

    return CanonicalLineIdentitySidecar(
        import_id=import_id,
        row_fingerprints=tuple(row_fingerprints),
        line_ids=tuple(line_ids),
        external_line_ids=tuple(normalized_external_line_ids),
        line_id_sources=tuple(line_id_sources),
        occurrence_indices=tuple(occurrence_indices),
    )


def _business_key(record: dict[str, Any], transaction_key: str | None) -> dict[str, object]:
    description = _text_token(record["description"])
    description_hash = (
        hashlib.sha256(description.encode("utf-8")).hexdigest()
        if description is not None
        else None
    )
    return {
        "transaction_key": transaction_key,
        "product_key": _text_token(record["stock_code"]),
        "unit_price": _decimal_token(record["unit_price"]),
        "quantity_magnitude": _decimal_token(record["quantity"], magnitude=True),
        "discount_amount": "0",
        "description_hash": description_hash,
    }


def _text_token(value: Any) -> str | None:
    if pd.isna(value):
        return None
    return str(value)


def _external_line_token(value: Any) -> str | None:
    token = _text_token(value)
    return None if token is None or not token.strip() else token


def _row_fingerprint(record: dict[str, Any]) -> str:
    tokens: dict[str, object] = {}
    for column in TRANSACTION_COLUMNS:
        value = record[column]
        if column == "invoice_date":
            tokens[column] = _timestamp_token(value)
        elif column in {"quantity", "unit_price"}:
            tokens[column] = _decimal_token(value)
        else:
            tokens[column] = _text_token(value)
    return hashlib.sha256(canonical_json(tokens).encode("utf-8")).hexdigest()


def _timestamp_token(value: Any) -> str | None:
    if value is None or value is pd.NA or value is pd.NaT or pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed).isoformat()


def _decimal_token(value: Any, *, magnitude: bool = False) -> dict[str, str] | str | None:
    if value is None or value is pd.NA or value is pd.NaT or pd.isna(value):
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        number = Decimal(raw)
    except InvalidOperation:
        return {"unparsed": raw}
    if not number.is_finite():
        return {"non_finite": raw}
    if magnitude:
        number = abs(number)
    normalized = number.normalize()
    return format(normalized, "f")
