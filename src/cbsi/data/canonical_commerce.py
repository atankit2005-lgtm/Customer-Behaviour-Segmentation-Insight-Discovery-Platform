from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from numbers import Integral, Real
from typing import Any, Final

import pandas as pd

from cbsi.config import DEFAULT_INDUSTRY_PROFILE, IndustryProfile
from cbsi.data.line_identity import (
    CanonicalLineIdentitySidecar,
    validate_external_line_ids,
)
from cbsi.data.provenance import canonical_json
from cbsi.data.schema import TRANSACTION_COLUMNS

CUSTOMER_COLUMNS: Final[tuple[str, ...]] = (
    "customer_id",
    "external_customer_id",
    "created_at",
    "status",
    "attributes",
    "import_id",
)
TRANSACTION_ENTITY_COLUMNS: Final[tuple[str, ...]] = (
    "transaction_id",
    "external_transaction_id",
    "customer_id",
    "transaction_timestamp",
    "transaction_type",
    "currency",
    "gross_amount",
    "discount_amount",
    "tax_amount",
    "net_amount",
    "status",
    "import_id",
)
TRANSACTION_LINE_COLUMNS: Final[tuple[str, ...]] = (
    "line_id",
    "external_line_id",
    "line_id_source",
    "transaction_id",
    "product_id",
    "quantity",
    "unit_price",
    "discount_amount",
    "line_revenue",
    "line_revenue_mode",
    "import_id",
)
PRODUCT_COLUMNS: Final[tuple[str, ...]] = (
    "product_id",
    "external_product_id",
    "name",
    "category",
    "type",
    "attributes",
    "import_id",
)
EXCLUDED_LINE_COLUMNS: Final[tuple[str, ...]] = (
    "line_id",
    "row_fingerprint",
    "disposition",
    "reasons",
    "reference_line_id",
)
DUPLICATE_DISPOSITION_COLUMNS: Final[tuple[str, ...]] = (
    "line_id",
    "external_line_id",
    "row_fingerprint",
    "policy",
    "disposition",
    "reference_line_id",
    "import_id",
)
LINE_DISPOSITION_COLUMNS: Final[tuple[str, ...]] = (
    "line_id",
    "external_line_id",
    "row_fingerprint",
    "analytical_disposition",
    "canonical_disposition",
    "transaction_id",
    "reference_line_id",
    "import_id",
)

_FOUR_DP: Final[Decimal] = Decimal("0.0001")
_MAX_DECIMAL_18_4: Final[Decimal] = Decimal("99999999999999.9999")
_ZERO: Final[Decimal] = Decimal("0.0000")
_NEGATIVE_TRANSACTION_TYPES: Final[frozenset[str]] = frozenset(
    {"return", "refund", "cancellation"}
)
_TRANSACTION_STATUS_VALUES: Final[frozenset[str]] = frozenset(
    {"completed", "cancelled", "returned", "pending", "unknown"}
)
_CUSTOMER_STATUS_VALUES: Final[frozenset[str]] = frozenset(
    {"active", "inactive", "anonymous", "unknown"}
)
_PRODUCT_TYPE_VALUES: Final[frozenset[str]] = frozenset(
    {"physical_goods", "service", "plan", "unknown"}
)
_LINE_REVENUE_MODES: Final[frozenset[str]] = frozenset({"derived", "provided"})
_MISSING_KEY: Final[tuple[str]] = ("__cbsi_missing__",)


@dataclass(frozen=True)
class CanonicalFinding:
    rule_id: str
    severity: str
    affected_rows: int
    message: str
    example_rows: tuple[int, ...] = ()


class CanonicalValidationError(ValueError):
    """Blocking canonical validation failure carrying structured findings."""

    def __init__(
        self,
        message: str,
        *,
        findings: tuple[CanonicalFinding, ...] = (),
    ) -> None:
        super().__init__(message)
        self.findings = findings


@dataclass(frozen=True)
class CanonicalCommerceData:
    """Normalized commerce entities plus the unchanged analytics projection."""

    import_id: str
    customers: pd.DataFrame = field(repr=False, compare=False)
    transactions: pd.DataFrame = field(repr=False, compare=False)
    transaction_lines: pd.DataFrame = field(repr=False, compare=False)
    products: pd.DataFrame = field(repr=False, compare=False)
    excluded_lines: pd.DataFrame = field(repr=False, compare=False)
    duplicate_dispositions: pd.DataFrame = field(repr=False, compare=False)
    line_dispositions: pd.DataFrame = field(repr=False, compare=False)
    canonical_source: pd.DataFrame = field(repr=False, compare=False)
    engine_projection: pd.DataFrame = field(repr=False, compare=False)
    findings: tuple[CanonicalFinding, ...] = ()


@dataclass
class _TransactionAccumulator:
    transaction_id: str
    external_transaction_id: str
    customer_id: str | None
    transaction_timestamp: pd.Timestamp
    transaction_type: str
    status: str
    import_id: str
    currency: str = "unspecified"
    gross_total: Decimal = _ZERO
    discount_amount: Decimal = _ZERO
    tax_amount: Decimal | None = None
    net_total: Decimal = _ZERO


def normalize_commerce(
    import_id: str,
    transactions: pd.DataFrame,
    line_identity: CanonicalLineIdentitySidecar,
    *,
    external_line_ids: Sequence[str | None] | None = None,
    profile: IndustryProfile = DEFAULT_INDUSTRY_PROFILE,
    duplicate_source: pd.DataFrame | None = None,
    engine_projection: pd.DataFrame | None = None,
) -> CanonicalCommerceData:
    """Build normalized canonical commerce relations reconciled to the split policy.

    ``transactions`` is the exact pre-float canonical source frame. When provided,
    ``duplicate_source`` supplies the unconverted raw values used to evaluate
    ``profile.duplicate_policy`` and ``engine_projection`` supplies the eight-column
    analytics frame passed to the downstream engine.
    """
    if not isinstance(import_id, str) or not import_id:
        raise ValueError("A non-empty import identity is required for canonical commerce.")
    if line_identity.import_id != import_id:
        raise ValueError("Canonical line identity belongs to a different import.")
    _require_transaction_columns(transactions, "Transaction data")
    if duplicate_source is not None:
        _require_transaction_columns(duplicate_source, "Duplicate-source data")
        if len(duplicate_source) != len(transactions):
            raise ValueError(
                "Duplicate-source data must have the same number of rows as transactions."
            )
    if engine_projection is not None:
        _require_transaction_columns(engine_projection, "Engine projection")
        if len(engine_projection) != len(transactions):
            raise ValueError(
                "Engine projection must have the same number of rows as transactions."
            )
    if external_line_ids is not None:
        normalized_external_ids = validate_external_line_ids(
            transactions, external_line_ids
        )
    else:
        normalized_external_ids = None

    identities = line_identity.identities_for(
        transactions,
        external_line_ids=normalized_external_ids,
    )
    if len(identities) != len(transactions):
        raise ValueError("Canonical line identity does not cover every imported row.")

    duplicate_basis = (
        duplicate_source.loc[:, list(TRANSACTION_COLUMNS)].reset_index(drop=True)
        if duplicate_source is not None
        else transactions.loc[:, list(TRANSACTION_COLUMNS)].reset_index(drop=True)
    )
    duplicate_mask = duplicate_basis.duplicated(keep="first").tolist()
    first_occurrence_line_id: dict[tuple[object, ...], str] = {}
    duplicate_policy = profile.duplicate_policy.policy

    customer_records: dict[str, dict[str, object]] = {}
    product_descriptions: dict[str, set[str]] = defaultdict(set)
    transaction_records: dict[str, _TransactionAccumulator] = {}
    line_records: list[dict[str, object]] = []
    excluded_records: list[dict[str, object]] = []
    duplicate_records: list[dict[str, object]] = []
    disposition_records: list[dict[str, object]] = []
    timestamp_values: dict[str, set[pd.Timestamp]] = defaultdict(set)
    timestamp_row_counts: dict[str, int] = defaultdict(int)
    customer_conflict_rows: dict[str, list[int]] = defaultdict(list)
    type_conflict_rows: dict[str, list[int]] = defaultdict(list)
    tz_conflict_rows: list[int] = []
    overflow_rows: list[int] = []

    source_rows = transactions.loc[:, list(TRANSACTION_COLUMNS)].itertuples(
        index=False, name=None
    )
    duplicate_rows = duplicate_basis.itertuples(index=False, name=None)

    for row_number, (row, dup_row, identity, is_duplicate) in enumerate(
        zip(source_rows, duplicate_rows, identities, duplicate_mask, strict=True),
        start=1,
    ):
        row_key = _duplicate_row_key(dup_row)
        retained_ref = first_occurrence_line_id.get(row_key)
        if retained_ref is None:
            first_occurrence_line_id[row_key] = identity.line_id

        if is_duplicate:
            duplicate_records.append(
                {
                    "line_id": identity.line_id,
                    "external_line_id": identity.external_line_id,
                    "row_fingerprint": identity.row_fingerprint,
                    "policy": duplicate_policy,
                    "disposition": (
                        "collapsed_duplicate"
                        if duplicate_policy == "collapse_exact"
                        else "preserved_identical"
                    ),
                    "reference_line_id": retained_ref,
                    "import_id": import_id,
                }
            )
            if duplicate_policy == "collapse_exact":
                excluded_records.append(
                    {
                        "line_id": identity.line_id,
                        "row_fingerprint": identity.row_fingerprint,
                        "disposition": "duplicate",
                        "reasons": ("collapsed_duplicate",),
                        "reference_line_id": retained_ref,
                    }
                )
                disposition_records.append(
                    {
                        "line_id": identity.line_id,
                        "external_line_id": identity.external_line_id,
                        "row_fingerprint": identity.row_fingerprint,
                        "analytical_disposition": "duplicate",
                        "canonical_disposition": "collapsed_duplicate",
                        "transaction_id": None,
                        "reference_line_id": retained_ref,
                        "import_id": import_id,
                    }
                )
                continue

        record = dict(zip(TRANSACTION_COLUMNS, row, strict=True))
        invoice_id = _source_identifier(record["invoice_no"])
        customer_external_id = _source_identifier(record["customer_id"])
        try:
            timestamp = _timestamp(record["invoice_date"])
        except CanonicalValidationError:
            tz_conflict_rows.append(row_number)
            timestamp = None
        try:
            source_quantity = _decimal_value(record["quantity"], "quantity")
            source_price = _decimal_value(record["unit_price"], "unit_price")
        except CanonicalValidationError:
            overflow_rows.append(row_number)
            source_quantity = None
            source_price = None

        is_return_candidate = _is_return_candidate(
            invoice_id, source_quantity, profile=profile
        )
        analytical_disposition = _analytical_disposition(
            customer_external_id=customer_external_id,
            is_return_candidate=is_return_candidate,
            timestamp=timestamp,
            source_quantity=source_quantity,
            source_price=source_price,
        )

        reasons: list[str] = []
        if invoice_id is None:
            reasons.append("missing_external_transaction_id")
        if timestamp is None:
            reasons.append("invalid_transaction_timestamp")
        if source_quantity is None:
            reasons.append("invalid_quantity")
        elif source_quantity == _ZERO:
            reasons.append("zero_quantity")
        elif not is_return_candidate and source_quantity < _ZERO:
            reasons.append("non_positive_quantity")
        if source_price is None:
            reasons.append("invalid_unit_price")
        elif is_return_candidate and source_price < _ZERO:
            reasons.append("negative_unit_price")
        elif not is_return_candidate and source_price <= _ZERO:
            reasons.append("non_positive_unit_price")

        if reasons:
            excluded_records.append(
                {
                    "line_id": identity.line_id,
                    "row_fingerprint": identity.row_fingerprint,
                    "disposition": "excluded",
                    "reasons": tuple(reasons),
                    "reference_line_id": None,
                }
            )
            disposition_records.append(
                {
                    "line_id": identity.line_id,
                    "external_line_id": identity.external_line_id,
                    "row_fingerprint": identity.row_fingerprint,
                    "analytical_disposition": analytical_disposition,
                    "canonical_disposition": "excluded",
                    "transaction_id": None,
                    "reference_line_id": None,
                    "import_id": import_id,
                }
            )
            continue

        assert invoice_id is not None
        assert timestamp is not None
        assert source_quantity is not None
        assert source_price is not None
        transaction_type = _transaction_type(
            invoice_id,
            source_quantity,
            profile=profile,
        )
        transaction_status = _transaction_status(transaction_type)
        transaction_id = _scoped_id(import_id, "transaction", invoice_id)
        customer_id = (
            _scoped_id(import_id, "customer", customer_external_id)
            if customer_external_id is not None
            else None
        )
        product_external_id = _source_identifier(record["stock_code"])
        product_id = (
            _scoped_id(import_id, "product", product_external_id)
            if product_external_id is not None
            else None
        )

        existing_transaction = transaction_records.get(invoice_id)
        if existing_transaction is None:
            timestamp_values[invoice_id].add(timestamp)
            timestamp_row_counts[invoice_id] += 1
            transaction_records[invoice_id] = _TransactionAccumulator(
                transaction_id=transaction_id,
                external_transaction_id=invoice_id,
                customer_id=customer_id,
                transaction_timestamp=timestamp,
                transaction_type=transaction_type,
                status=transaction_status,
                import_id=import_id,
            )
        else:
            if existing_transaction.customer_id != customer_id:
                customer_conflict_rows[invoice_id].append(row_number)
            if existing_transaction.transaction_type != transaction_type:
                type_conflict_rows[invoice_id].append(row_number)
            timestamp_values[invoice_id].add(timestamp)
            timestamp_row_counts[invoice_id] += 1
            if timestamp < existing_transaction.transaction_timestamp:
                existing_transaction.transaction_timestamp = timestamp

        try:
            quantity = _quantize(abs(source_quantity), field_name="quantity")
            unit_price = _quantize(source_price, field_name="unit_price")
            discount_amount = _ZERO
            direction = (
                Decimal(-1)
                if transaction_type in _NEGATIVE_TRANSACTION_TYPES
                else Decimal(1)
            )
            with localcontext() as context:
                context.prec = 60
                line_revenue = _quantize(
                    direction * (quantity * unit_price - discount_amount),
                    field_name="line_revenue",
                )
                line_gross = abs(quantity * unit_price)
        except CanonicalValidationError:
            overflow_rows.append(row_number)
            continue

        transaction = transaction_records[invoice_id]
        with localcontext() as context:
            context.prec = 60
            transaction.gross_total = transaction.gross_total + line_gross
            transaction.net_total = transaction.net_total + line_revenue

        if customer_external_id is not None:
            customer_records.setdefault(
                customer_external_id,
                {
                    "customer_id": customer_id,
                    "external_customer_id": customer_external_id,
                    "created_at": None,
                    "status": "unknown",
                    "attributes": None,
                    "import_id": import_id,
                },
            )
        description = _source_text(record["description"])
        if product_external_id is not None:
            if description is not None:
                product_descriptions[product_external_id].add(description)
            else:
                product_descriptions.setdefault(product_external_id, set())

        line_records.append(
            {
                "line_id": identity.line_id,
                "external_line_id": identity.external_line_id,
                "line_id_source": identity.line_id_source,
                "transaction_id": transaction_id,
                "product_id": product_id,
                "quantity": quantity,
                "unit_price": unit_price,
                "discount_amount": discount_amount,
                "line_revenue": line_revenue,
                "line_revenue_mode": "derived",
                "import_id": import_id,
            }
        )
        disposition_records.append(
            {
                "line_id": identity.line_id,
                "external_line_id": identity.external_line_id,
                "row_fingerprint": identity.row_fingerprint,
                "analytical_disposition": analytical_disposition,
                "canonical_disposition": (
                    "anonymous_retained" if customer_id is None else "retained"
                ),
                "transaction_id": transaction_id,
                "reference_line_id": None,
                "import_id": import_id,
            }
        )

    blocking_findings: list[CanonicalFinding] = []
    if tz_conflict_rows:
        blocking_findings.append(
            CanonicalFinding(
                rule_id="timezone_aware_timestamps",
                severity="blocking",
                affected_rows=len(tz_conflict_rows),
                message=(
                    "Canonical transaction timestamps must be timezone-naive; "
                    "declare and normalize the source timezone explicitly."
                ),
                example_rows=tuple(tz_conflict_rows[:5]),
            )
        )
    if overflow_rows:
        blocking_findings.append(
            CanonicalFinding(
                rule_id="decimal_overflow",
                severity="blocking",
                affected_rows=len(overflow_rows),
                message="Monetary values exceed the canonical decimal(18,4) range.",
                example_rows=tuple(overflow_rows[:5]),
            )
        )
    if customer_conflict_rows:
        examples = tuple(
            row
            for invoice in sorted(customer_conflict_rows)
            for row in customer_conflict_rows[invoice]
        )[:5]
        invoices = ", ".join(repr(item) for item in sorted(customer_conflict_rows)[:3])
        blocking_findings.append(
            CanonicalFinding(
                rule_id="conflicting_transaction_customer",
                severity="blocking",
                affected_rows=sum(len(rows) for rows in customer_conflict_rows.values()),
                message=(
                    "Canonical transaction has multiple customer identities: "
                    f"{invoices}."
                ),
                example_rows=examples,
            )
        )
    if type_conflict_rows:
        examples = tuple(
            row
            for invoice in sorted(type_conflict_rows)
            for row in type_conflict_rows[invoice]
        )[:5]
        invoices = ", ".join(repr(item) for item in sorted(type_conflict_rows)[:3])
        blocking_findings.append(
            CanonicalFinding(
                rule_id="conflicting_transaction_type",
                severity="blocking",
                affected_rows=sum(len(rows) for rows in type_conflict_rows.values()),
                message=(
                    "Canonical transaction has conflicting transaction types: "
                    f"{invoices}."
                ),
                example_rows=examples,
            )
        )
    if blocking_findings:
        raise CanonicalValidationError(
            " ".join(finding.message for finding in blocking_findings),
            findings=tuple(blocking_findings),
        )

    transaction_rows: list[dict[str, object]] = []
    for invoice_id in sorted(transaction_records):
        accumulator = transaction_records[invoice_id]
        try:
            gross_amount = _quantize(accumulator.gross_total, field_name="gross_amount")
            net_amount = _quantize(accumulator.net_total, field_name="net_amount")
        except CanonicalValidationError as error:
            raise CanonicalValidationError(
                str(error),
                findings=(
                    CanonicalFinding(
                        rule_id="decimal_overflow",
                        severity="blocking",
                        affected_rows=1,
                        message=str(error),
                    ),
                ),
            ) from error
        currency = (
            "unknown"
            if gross_amount == _ZERO and net_amount == _ZERO
            else accumulator.currency
        )
        transaction_rows.append(
            {
                "transaction_id": accumulator.transaction_id,
                "external_transaction_id": accumulator.external_transaction_id,
                "customer_id": accumulator.customer_id,
                "transaction_timestamp": accumulator.transaction_timestamp,
                "transaction_type": accumulator.transaction_type,
                "currency": currency,
                "gross_amount": gross_amount,
                "discount_amount": accumulator.discount_amount,
                "tax_amount": accumulator.tax_amount,
                "net_amount": net_amount,
                "status": accumulator.status,
                "import_id": accumulator.import_id,
            }
        )

    customer_rows = [
        customer_records[key] for key in sorted(customer_records)
    ]
    product_rows: list[dict[str, object]] = []
    product_name_conflicts = 0
    for external_product_id in sorted(product_descriptions):
        descriptions = sorted(product_descriptions[external_product_id])
        conflict = len(descriptions) > 1
        product_name_conflicts += int(conflict)
        product_rows.append(
            {
                "product_id": _scoped_id(import_id, "product", external_product_id),
                "external_product_id": external_product_id,
                "name": descriptions[0] if len(descriptions) == 1 else None,
                "category": None,
                "type": "unknown",
                "attributes": (
                    {"source_description_variants": descriptions}
                    if conflict
                    else None
                ),
                "import_id": import_id,
            }
        )

    findings: list[CanonicalFinding] = []
    conflicting_timestamp_rows = sum(
        timestamp_row_counts[invoice_id]
        for invoice_id, values in timestamp_values.items()
        if len(values) > 1
    )
    if conflicting_timestamp_rows:
        findings.append(
            CanonicalFinding(
                rule_id="transaction_timestamp_conflict",
                severity="warning",
                affected_rows=conflicting_timestamp_rows,
                message=(
                    "Some source rows for one invoice have different timestamps. "
                    "The earliest valid timestamp is used for the canonical transaction; "
                    "the unchanged engine projection retains every original row timestamp."
                ),
            )
        )
    if product_name_conflicts:
        findings.append(
            CanonicalFinding(
                rule_id="product_description_conflict",
                severity="warning",
                affected_rows=product_name_conflicts,
                message=(
                    "Some stock codes have multiple source descriptions. Their canonical "
                    "product name is left null and every distinct description is retained "
                    "in source_description_variants."
                ),
            )
        )
    invalid_excluded = [
        item for item in excluded_records if item["disposition"] == "excluded"
    ]
    if invalid_excluded:
        findings.append(
            CanonicalFinding(
                rule_id="canonical_line_excluded",
                severity="warning",
                affected_rows=len(invalid_excluded),
                message=(
                    "Rows with an unusable transaction id, timestamp, quantity, or unit "
                    "price are retained in the engine projection and identity relation, "
                    "but omitted from canonical entity tables."
                ),
            )
        )

    canonical_source_frame = transactions.loc[:, list(TRANSACTION_COLUMNS)].copy(deep=True)
    projection_frame = (
        engine_projection.loc[:, list(TRANSACTION_COLUMNS)].copy(deep=True)
        if engine_projection is not None
        else canonical_source_frame.copy(deep=True)
    )

    result = CanonicalCommerceData(
        import_id=import_id,
        customers=_table(CUSTOMER_COLUMNS, customer_rows),
        transactions=_table(
            TRANSACTION_ENTITY_COLUMNS,
            transaction_rows,
            datetime_columns=("transaction_timestamp",),
        ),
        transaction_lines=_table(TRANSACTION_LINE_COLUMNS, line_records),
        products=_table(PRODUCT_COLUMNS, product_rows),
        excluded_lines=_table(EXCLUDED_LINE_COLUMNS, excluded_records),
        duplicate_dispositions=_table(DUPLICATE_DISPOSITION_COLUMNS, duplicate_records),
        line_dispositions=_table(LINE_DISPOSITION_COLUMNS, disposition_records),
        canonical_source=canonical_source_frame,
        engine_projection=projection_frame,
        findings=tuple(findings),
    )
    validate_canonical_commerce(result, expected_line_ids=line_identity.line_ids)
    return result


def validate_canonical_commerce(
    data: CanonicalCommerceData,
    *,
    expected_line_ids: Sequence[str] | None = None,
) -> None:
    """Raise ``ValueError`` when canonical keys, references, or totals are invalid."""
    _validate_entity_table(data.customers, CUSTOMER_COLUMNS, "customer_id")
    _validate_entity_table(data.transactions, TRANSACTION_ENTITY_COLUMNS, "transaction_id")
    _validate_entity_table(data.transaction_lines, TRANSACTION_LINE_COLUMNS, "line_id")
    _validate_entity_table(data.products, PRODUCT_COLUMNS, "product_id")
    _validate_entity_table(data.excluded_lines, EXCLUDED_LINE_COLUMNS, "line_id")
    _validate_entity_table(
        data.duplicate_dispositions, DUPLICATE_DISPOSITION_COLUMNS, "line_id"
    )
    _validate_entity_table(data.line_dispositions, LINE_DISPOSITION_COLUMNS, "line_id")
    if tuple(data.canonical_source.columns) != TRANSACTION_COLUMNS:
        raise ValueError("The canonical source must keep the exact TRANSACTION_COLUMNS schema.")
    if tuple(data.engine_projection.columns) != TRANSACTION_COLUMNS:
        raise ValueError("The engine projection must keep the exact TRANSACTION_COLUMNS schema.")
    if len(data.canonical_source) != len(data.engine_projection):
        raise ValueError(
            "The canonical source and engine projection must have identical row counts."
        )

    for table_name, table in (
        ("customers", data.customers),
        ("transactions", data.transactions),
        ("transaction lines", data.transaction_lines),
        ("products", data.products),
        ("duplicate dispositions", data.duplicate_dispositions),
        ("line dispositions", data.line_dispositions),
    ):
        if not table.empty and not table["import_id"].eq(data.import_id).all():
            raise ValueError(f"Every {table_name} row must reference this import.")

    customer_ids = set(data.customers["customer_id"])
    transaction_ids = set(data.transactions["transaction_id"])
    product_ids = set(data.products["product_id"])
    if not data.transactions["customer_id"].dropna().isin(customer_ids).all():
        raise ValueError("Canonical transaction references a missing customer.")
    if not data.transaction_lines["transaction_id"].isin(transaction_ids).all():
        raise ValueError("Canonical transaction line references a missing transaction.")
    product_refs = data.transaction_lines["product_id"].dropna()
    if not product_refs.isin(product_ids).all():
        raise ValueError("Canonical transaction line references a missing product.")

    if data.transactions["external_transaction_id"].duplicated().any():
        raise ValueError("Canonical external transaction IDs must be unique per import.")
    if data.customers["external_customer_id"].duplicated().any():
        raise ValueError("Canonical external customer IDs must be unique per import.")
    if data.products["external_product_id"].duplicated().any():
        raise ValueError("Canonical external product IDs must be unique per import.")
    if data.transactions["transaction_timestamp"].isna().any():
        raise ValueError("Canonical transaction timestamps must be non-null.")
    if not data.transactions["transaction_type"].isin(
        {"purchase", "return", "refund", "cancellation", "adjustment", "unknown"}
    ).all():
        raise ValueError("Canonical transaction type is not recognized.")
    if not data.transactions["status"].isin(_TRANSACTION_STATUS_VALUES).all():
        raise ValueError("Canonical transaction status is not recognized.")
    anonymous_transactions = data.transactions.loc[data.transactions["customer_id"].isna()]
    if not anonymous_transactions.empty:
        if not anonymous_transactions["status"].isin({"cancelled", "returned", "unknown"}).all():
            raise ValueError(
                "Anonymous canonical transactions must carry an explicit status justification."
            )
    if not data.customers.empty and not data.customers["status"].isin(
        _CUSTOMER_STATUS_VALUES
    ).all():
        raise ValueError("Canonical customer status is not recognized.")
    if not data.products.empty and not data.products["type"].isin(_PRODUCT_TYPE_VALUES).all():
        raise ValueError("Canonical product type is not recognized.")
    if data.transactions["currency"].isna().any() or data.transactions[
        "currency"
    ].astype("string").str.strip().eq("").any():
        raise ValueError("Canonical transactions require an explicit currency or unknown marker.")
    if not data.transaction_lines.empty and not data.transaction_lines[
        "line_id_source"
    ].isin({"source_namespaced", "generated_business_key"}).all():
        raise ValueError("Canonical line identity source is not recognized.")
    if not data.transaction_lines.empty and not data.transaction_lines[
        "line_revenue_mode"
    ].isin(_LINE_REVENUE_MODES).all():
        raise ValueError("Canonical line revenue mode is not recognized.")

    line_ids = set(data.transaction_lines["line_id"])
    excluded_ids = set(data.excluded_lines["line_id"])
    disposition_ids = set(data.line_dispositions["line_id"])
    if line_ids.intersection(excluded_ids):
        raise ValueError("A canonical line cannot also be excluded.")
    if expected_line_ids is not None and line_ids.union(excluded_ids) != set(
        expected_line_ids
    ):
        raise ValueError("Canonical and excluded rows must account for every imported line ID.")
    if line_ids.union(excluded_ids) != disposition_ids:
        raise ValueError("Line dispositions must match canonical and excluded line IDs.")
    if len(data.line_dispositions) != len(data.canonical_source):
        raise ValueError("Line dispositions must account for every source row exactly once.")

    retained_refs = set(
        data.excluded_lines.loc[
            data.excluded_lines["disposition"].eq("duplicate"), "reference_line_id"
        ].dropna()
    )
    if not retained_refs.issubset(disposition_ids):
        raise ValueError("Duplicate reference_line_id must reference a valid line ID.")

    line_totals: dict[str, tuple[Decimal, Decimal]] = {}
    transaction_types = data.transactions.set_index("transaction_id")[
        "transaction_type"
    ].to_dict()
    for row in data.transaction_lines.itertuples(index=False):
        if row.quantity <= _ZERO:
            raise ValueError("Canonical line quantities must be positive magnitudes.")
        if row.discount_amount < _ZERO:
            raise ValueError("Canonical line discounts must be non-negative magnitudes.")
        direction = (
            Decimal(-1)
            if transaction_types[row.transaction_id] in _NEGATIVE_TRANSACTION_TYPES
            else Decimal(1)
        )
        expected_revenue = _quantize(
            direction * (row.quantity * row.unit_price - row.discount_amount),
            field_name="line_revenue",
        )
        if expected_revenue != row.line_revenue:
            raise ValueError("Canonical line revenue does not match its declared semantics.")
        gross, net = line_totals.get(row.transaction_id, (_ZERO, _ZERO))
        with localcontext() as context:
            context.prec = 60
            gross += abs(row.quantity * row.unit_price)
            net += row.line_revenue
        line_totals[row.transaction_id] = (gross, net)

    for row in data.transactions.itertuples(index=False):
        if row.transaction_id not in line_totals:
            raise ValueError("Every canonical transaction must retain at least one line.")
        gross, net = line_totals[row.transaction_id]
        if _quantize(gross, field_name="gross_amount") != row.gross_amount:
            raise ValueError("Canonical transaction gross amount does not reconcile to its lines.")
        if net != row.net_amount:
            raise ValueError("Canonical transaction net amount does not reconcile to its lines.")


def _require_transaction_columns(frame: pd.DataFrame, label: str) -> None:
    missing = [column for column in TRANSACTION_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"{label} is missing required column(s): {missing}")


def _duplicate_row_key(row: tuple[object, ...]) -> tuple[object, ...]:
    tokens: list[object] = []
    for value in row:
        if _is_missing(value):
            tokens.append(_MISSING_KEY)
        elif isinstance(value, bool):
            tokens.append(("bool", value))
        elif isinstance(value, Integral):
            tokens.append(("num", int(value)))
        elif isinstance(value, Real):
            numeric = float(value)
            tokens.append(("num", int(numeric) if numeric.is_integer() else numeric))
        elif isinstance(value, pd.Timestamp):
            tokens.append(("ts", value.value))
        else:
            tokens.append(("val", value))
    return tuple(tokens)


def _validate_entity_table(
    table: pd.DataFrame,
    expected_columns: tuple[str, ...],
    primary_key: str | None,
) -> None:
    if tuple(table.columns) != expected_columns:
        raise ValueError(
            f"Canonical entity table columns do not match the declared schema: "
            f"{expected_columns}."
        )
    if primary_key is not None and not table.empty:
        if table[primary_key].isna().any():
            raise ValueError(f"Canonical primary key {primary_key!r} must not be null.")
        if table[primary_key].duplicated().any():
            raise ValueError(f"Canonical primary key {primary_key!r} must be unique.")


def _table(
    columns: tuple[str, ...],
    records: list[dict[str, object]],
    *,
    datetime_columns: tuple[str, ...] = (),
) -> pd.DataFrame:
    frame = pd.DataFrame.from_records(records, columns=columns)
    for column in columns:
        if column not in datetime_columns:
            values = frame[column].astype("object")
            frame[column] = values.where(values.notna(), None)
    for column in datetime_columns:
        frame[column] = pd.to_datetime(frame[column], errors="raise")
    return frame


def _source_identifier(value: Any) -> str | None:
    if _is_missing(value):
        return None
    if isinstance(value, bool):
        token = str(value)
    elif isinstance(value, Integral):
        token = str(int(value))
    elif isinstance(value, Real):
        numeric = float(value)
        if not math.isfinite(numeric):
            return None
        token = str(int(numeric)) if numeric.is_integer() else str(value)
    elif isinstance(value, Decimal):
        if not value.is_finite():
            return None
        token = str(int(value)) if value == value.to_integral_value() else str(value)
    else:
        token = str(value)
    return None if not token.strip() else token


def _source_text(value: Any) -> str | None:
    if _is_missing(value):
        return None
    text = str(value)
    return None if not text.strip() else text


def _is_missing(value: Any) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        return False
    return bool(missing) if getattr(missing, "ndim", 0) == 0 else False


def _decimal_value(value: Any, field_name: str) -> Decimal | None:
    if _is_missing(value):
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        number = Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return _quantize(number, field_name=field_name)


def _quantize(value: Decimal, *, field_name: str) -> Decimal:
    try:
        with localcontext() as context:
            context.prec = 60
            rounded = value.quantize(_FOUR_DP, rounding=ROUND_HALF_EVEN)
    except InvalidOperation as error:
        raise CanonicalValidationError(
            f"Canonical {field_name} cannot be represented as decimal(18,4)."
        ) from error
    if abs(rounded) > _MAX_DECIMAL_18_4:
        raise CanonicalValidationError(
            f"Canonical {field_name} exceeds the decimal(18,4) range."
        )
    return rounded


def _timestamp(value: Any) -> pd.Timestamp | None:
    if _is_missing(value):
        return None
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if pd.isna(timestamp):
        return None
    if timestamp.tzinfo is not None:
        raise CanonicalValidationError(
            "Canonical transaction timestamps must be timezone-naive; "
            "declare and normalize the source timezone explicitly."
        )
    return timestamp


def _is_return_candidate(
    external_transaction_id: str | None,
    source_quantity: Decimal | None,
    *,
    profile: IndustryProfile,
) -> bool:
    rules = profile.return_rules
    cancelled = (
        external_transaction_id is not None
        and external_transaction_id.startswith(rules.cancellation_invoice_prefix)
    )
    negative_return = (
        rules.negative_quantity_is_return
        and source_quantity is not None
        and source_quantity < _ZERO
    )
    return cancelled or negative_return


def _analytical_disposition(
    *,
    customer_external_id: str | None,
    is_return_candidate: bool,
    timestamp: pd.Timestamp | None,
    source_quantity: Decimal | None,
    source_price: Decimal | None,
) -> str:
    if customer_external_id is None:
        return "missing_customer"
    if is_return_candidate:
        return "return"
    if timestamp is None:
        return "invalid_date"
    if source_quantity is None or source_quantity <= _ZERO:
        return "invalid_quantity"
    if source_price is None or source_price <= _ZERO:
        return "invalid_price"
    return "eligible"


def _transaction_type(
    external_transaction_id: str,
    source_quantity: Decimal,
    *,
    profile: IndustryProfile,
) -> str:
    rules = profile.return_rules
    if external_transaction_id.startswith(rules.cancellation_invoice_prefix):
        return "cancellation"
    if rules.negative_quantity_is_return and source_quantity < _ZERO:
        return "return"
    return "purchase"


def _transaction_status(transaction_type: str) -> str:
    if transaction_type == "cancellation":
        return "cancelled"
    if transaction_type == "return":
        return "returned"
    return "unknown"


def _scoped_id(import_id: str, entity: str, external_id: str) -> str:
    digest = hashlib.sha256(
        canonical_json(
            {
                "import_id": import_id,
                "entity": entity,
                "external_id": external_id,
            }
        ).encode("utf-8")
    ).hexdigest()
    return f"{entity}_{digest}"
