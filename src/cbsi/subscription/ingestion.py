"""Explicitly mapped CSV/XLSX subscription ingestion with row-level findings."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO
from math import isfinite
from pathlib import Path

import pandas as pd

REQUIRED = ("subscription_id", "customer_id", "subscription_start_date", "current_status")
ALLOWED = frozenset(
    {
        *REQUIRED,
        "plan_id",
        "trial_start_date",
        "trial_end_date",
        "cancellation_date",
        "subscription_end_date",
        "billing_frequency",
        "currency",
        "amount",
        "billing_event_id",
        "billing_event_date",
        "event_type",
        "payment_status",
        "observation_end",
        "recovered_date",
        "cancellation_requested_date",
        "next_renewal_date",
        "termination_reason",
        "termination_invoice_id",
    }
)
ENTITY_FIELDS = {
    "customers": (frozenset({"customer_id", "acquisition_date"}), ("customer_id",)),
    "plans": (
        frozenset({"plan_id", "plan_name", "price", "billing_frequency", "currency"}),
        ("plan_id", "plan_name"),
    ),
    "subscriptions": (ALLOWED, REQUIRED),
    "billing_events": (
        frozenset(
            {
                "billing_event_id",
                "subscription_id",
                "event_date",
                "amount",
                "currency",
                "event_type",
                "payment_status",
                "invoice_id",
            }
        ),
        (
            "billing_event_id",
            "subscription_id",
            "event_date",
            "amount",
            "event_type",
            "payment_status",
        ),
    ),
    "lifecycle_events": (
        frozenset(
            {
                "event_id",
                "subscription_id",
                "event_date",
                "event_type",
                "previous_value",
                "new_value",
            }
        ),
        ("event_id", "subscription_id", "event_date", "event_type"),
    ),
    "revenue_snapshots": (
        frozenset({"snapshot_id", "customer_id", "snapshot_date", "mrr", "currency"}),
        ("snapshot_id", "customer_id", "snapshot_date", "mrr", "currency"),
    ),
}
PRIMARY_KEYS = {
    "customers": "customer_id",
    "plans": "plan_id",
    "subscriptions": "subscription_id",
    "billing_events": "billing_event_id",
    "lifecycle_events": "event_id",
    "revenue_snapshots": "snapshot_id",
}


@dataclass(frozen=True)
class SubscriptionImportResult:
    entity: str
    records: pd.DataFrame
    rejected_records: pd.DataFrame
    source_rows: int
    accepted_rows: int
    rejected_rows: int
    duplicate_rows: int
    findings: tuple[dict[str, object], ...]
    content_hash: str
    filename: str
    column_mapping: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SubscriptionImportBundle:
    """Related imported entity tables and findings; invalid relationship rows are retained."""

    tables: dict[str, pd.DataFrame]
    imports: dict[str, SubscriptionImportResult]
    findings: tuple[dict[str, object], ...]
    analysis_tables: dict[str, pd.DataFrame] = field(default_factory=dict)

    @property
    def source_rows(self) -> int:
        return sum(result.source_rows for result in self.imports.values())

    @property
    def accepted_rows(self) -> int:
        return sum(result.accepted_rows for result in self.imports.values())

    @property
    def rejected_rows(self) -> int:
        return sum(result.rejected_rows for result in self.imports.values())


def import_subscription_file(
    content: bytes,
    filename: str,
    mapping: Mapping[str, str],
    *,
    entity: str = "subscriptions",
    sheet_name: str | int = 0,
) -> SubscriptionImportResult:
    """Read one CSV/XLSX entity table with explicit source-to-canonical mapping.

    ``mapping`` is source-column to canonical-field; ambiguous auto-mapping is never done.
    Rejected source rows are represented in findings with one-based source row numbers.
    """
    if entity not in ENTITY_FIELDS:
        raise ValueError(f"Unknown subscription entity table: {entity}")
    if not content:
        raise ValueError("Uploaded file is empty")
    raw = read_subscription_source(content, filename, sheet_name=sheet_name)
    if raw.empty and len(raw.columns) == 0:
        raise ValueError("Source has no columns")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Each canonical field can be mapped from at most one source column")
    invalid = set(mapping) - set(raw.columns)
    if invalid:
        raise ValueError(f"Mapped source columns are missing: {', '.join(sorted(invalid))}")
    entity_fields, required_fields = ENTITY_FIELDS[entity]
    unsupported = set(mapping.values()) - entity_fields
    if unsupported:
        raise ValueError(f"Unsupported canonical fields: {', '.join(sorted(unsupported))}")
    missing = set(required_fields) - set(mapping.values())
    if missing:
        raise ValueError(f"Required fields must be mapped: {', '.join(sorted(missing))}")
    data = raw.loc[:, list(mapping)].rename(columns=dict(mapping)).copy()
    findings: list[dict[str, object]] = []
    reasons: dict[int, list[str]] = {}
    for idx, row in data.iterrows():
        for required_field in required_fields:
            if pd.isna(row[required_field]) or not str(row[required_field]).strip():
                reasons.setdefault(idx, []).append(f"missing_{required_field}")
    primary_key = PRIMARY_KEYS[entity]
    dup = data[primary_key].duplicated(keep="first")
    for idx in data.index[dup]:
        reasons.setdefault(idx, []).append(f"duplicate_{primary_key}")
    for column in (
        "subscription_start_date",
        "trial_start_date",
        "trial_end_date",
        "cancellation_date",
        "subscription_end_date",
        "billing_event_date",
        "observation_end",
        "recovered_date",
        "cancellation_requested_date",
        "next_renewal_date",
        "acquisition_date",
        "event_date",
        "snapshot_date",
    ):
        if column in data:
            parsed = pd.to_datetime(data[column], errors="coerce")
            bad = data[column].notna() & parsed.isna()
            for idx in data.index[bad]:
                reasons.setdefault(idx, []).append(f"invalid_{column}")
            data[column] = parsed
    for column in ("amount", "price", "mrr"):
        if column in data:
            parsed = pd.to_numeric(data[column], errors="coerce")
            for idx in data.index[parsed.isna() & data[column].notna()]:
                reasons.setdefault(idx, []).append(f"invalid_{column}")
            finite = parsed.map(lambda value: isfinite(float(value)))
            for idx in data.index[parsed.notna() & ~finite]:
                reasons.setdefault(idx, []).append(f"invalid_{column}")
            if column in {"amount", "price", "mrr"}:
                for idx in data.index[parsed.notna() & parsed.lt(0)]:
                    reasons.setdefault(idx, []).append(f"negative_{column}")
            data[column] = parsed
    if "currency" in data:
        for idx, value in data["currency"].items():
            if pd.isna(value) or not str(value).strip():
                data.at[idx, "currency"] = pd.NA
            elif len(str(value).strip()) != 3 or not str(value).strip().isalpha():
                reasons.setdefault(idx, []).append("invalid_currency")
            else:
                data.at[idx, "currency"] = str(value).strip().upper()
    if {"subscription_start_date", "trial_start_date", "trial_end_date"}.issubset(data):
        invalid_trial = (
            data["trial_start_date"].notna()
            & data["trial_end_date"].notna()
            & data["trial_end_date"].lt(data["trial_start_date"])
        )
        for idx in data.index[invalid_trial]:
            reasons.setdefault(idx, []).append("trial_end_before_trial_start")
    if "subscription_start_date" in data:
        for field in ("cancellation_date", "subscription_end_date"):
            if field in data:
                invalid_order = data[field].notna() & data[field].lt(
                    data["subscription_start_date"]
                )
                for idx in data.index[invalid_order]:
                    reasons.setdefault(idx, []).append(f"{field}_before_subscription_start")
    statuses = {
        "trial",
        "active",
        "paused",
        "pending_cancellation",
        "cancelled",
        "expired",
        "reactivated",
    }
    if "current_status" in data:
        for idx, val in data["current_status"].items():
            if pd.notna(val) and str(val).strip().casefold() not in statuses:
                reasons.setdefault(idx, []).append("invalid_current_status")
            elif pd.notna(val):
                data.at[idx, "current_status"] = str(val).strip().casefold()
    if "billing_frequency" in data:
        allowed_frequency = {"weekly", "monthly", "quarterly", "annual", "one_time", "unknown"}
        for idx, val in data["billing_frequency"].items():
            normalized = str(val).strip().casefold() if pd.notna(val) else "unknown"
            if normalized not in allowed_frequency:
                reasons.setdefault(idx, []).append("invalid_billing_frequency")
            data.at[idx, "billing_frequency"] = normalized
    if "payment_status" in data:
        allowed = {"succeeded", "failed", "pending", "refunded"}
        for idx, val in data["payment_status"].items():
            normalized = str(val).strip().casefold() if pd.notna(val) else ""
            if normalized not in allowed:
                reasons.setdefault(idx, []).append("invalid_payment_status")
            else:
                data.at[idx, "payment_status"] = normalized
    if "event_type" in data:
        allowed_events = {
            "charge",
            "refund",
            "renewal",
            "adjustment",
            "created",
            "trial_started",
            "trial_converted",
            "renewed",
            "payment_succeeded",
            "payment_failed",
            "paused",
            "resumed",
            "upgraded",
            "downgraded",
            "cancellation_requested",
            "cancelled",
            "expired",
            "reactivated",
            "renewal_due",
        }
        for idx, val in data["event_type"].items():
            normalized = str(val).strip().casefold() if pd.notna(val) else ""
            if normalized not in allowed_events:
                reasons.setdefault(idx, []).append("invalid_event_type")
            else:
                data.at[idx, "event_type"] = normalized
    duplicates = int(dup.sum())
    for idx, why in reasons.items():
        findings.append({"source_row": int(idx) + 2, "severity": "error", "reasons": tuple(why)})
    data["source_row"] = data.index + 2
    accepted = data.loc[~data.index.isin(reasons)].reset_index(drop=True)
    rejected = data.loc[data.index.isin(reasons)].reset_index(drop=True)
    findings.sort(key=lambda finding: _source_row(finding["source_row"]))
    return SubscriptionImportResult(
        entity,
        accepted,
        rejected,
        len(raw),
        len(accepted),
        len(reasons),
        duplicates,
        tuple(findings),
        sha256(content).hexdigest(),
        filename,
        tuple(mapping.items()),
    )


def import_subscription_tables(
    sources: Mapping[str, tuple],
) -> SubscriptionImportBundle:
    """Import and associate named entity files; report orphans without dropping source rows.

    Each value contains source bytes, filename, and explicit column mapping. Supported keys are
    customers, plans, subscriptions, billing_events, lifecycle_events and revenue_snapshots.
    """
    unknown = set(sources) - set(ENTITY_FIELDS)
    if unknown:
        raise ValueError(f"Unknown subscription entity tables: {', '.join(sorted(unknown))}")
    if "subscriptions" not in sources:
        raise ValueError("A subscriptions table is required")
    imports = {}
    for entity, payload in sources.items():
        content, filename, mapping = payload[:3]
        sheet = payload[3] if len(payload) > 3 else 0
        imports[entity] = import_subscription_file(
            content, filename, mapping, entity=entity, sheet_name=sheet
        )
    tables = {entity: result.records.copy() for entity, result in imports.items()}
    all_rows = {
        entity: pd.concat([result.records, result.rejected_records], ignore_index=True)
        for entity, result in imports.items()
    }
    findings: list[dict[str, object]] = []
    if "customers" in tables:
        known = set(tables["customers"]["customer_id"].dropna().astype(str))
        for row in all_rows["subscriptions"].itertuples(index=False):
            if str(row.customer_id) not in known:
                findings.append(
                    {
                        "table": "subscriptions",
                        "source_row": int(row.source_row),
                        "relationship_field": "customer_id",
                        "referenced_value": str(row.customer_id),
                        "severity": "error",
                        "reason": "orphan_customer_reference",
                    }
                )
    if "plans" in tables:
        known = set(tables["plans"]["plan_id"].dropna().astype(str))
        if "plan_id" in tables["subscriptions"]:
            for row in all_rows["subscriptions"].dropna(subset=["plan_id"]).itertuples(index=False):
                if str(row.plan_id) not in known:
                    findings.append(
                        {
                            "table": "subscriptions",
                            "source_row": int(row.source_row),
                            "relationship_field": "plan_id",
                            "referenced_value": str(row.plan_id),
                            "severity": "error",
                            "reason": "orphan_plan_reference",
                        }
                    )
    known_subscriptions = set(tables["subscriptions"]["subscription_id"].astype(str))
    for entity in ("billing_events", "lifecycle_events"):
        if entity in tables:
            for row in all_rows[entity].itertuples(index=False):
                if str(row.subscription_id) not in known_subscriptions:
                    findings.append(
                        {
                            "table": entity,
                            "source_row": int(row.source_row),
                            "relationship_field": "subscription_id",
                            "referenced_value": str(row.subscription_id),
                            "severity": "error",
                            "reason": "orphan_subscription_reference",
                        }
                    )
    if "revenue_snapshots" in tables and "customers" in tables:
        customer_ids = set(tables["customers"]["customer_id"].astype(str))
        for row in all_rows["revenue_snapshots"].itertuples(index=False):
            if str(row.customer_id) not in customer_ids:
                findings.append(
                    {
                        "table": "revenue_snapshots",
                        "source_row": int(row.source_row),
                        "relationship_field": "customer_id",
                        "referenced_value": str(row.customer_id),
                        "severity": "error",
                        "reason": "orphan_customer_reference",
                    }
                )
    if "lifecycle_events" in all_rows:
        event_rows = all_rows["lifecycle_events"].sort_values(
            ["subscription_id", "event_date", "source_row"]
        )
        for subscription_id, history in event_rows.groupby("subscription_id"):
            paused = False
            terminal = False
            trial_started = False
            for row in history.itertuples(index=False):
                event = str(row.event_type)
                reason = None
                if terminal and event not in {"reactivated", "created"}:
                    reason = "event_after_terminal_state_without_reactivation"
                elif event == "paused" and paused:
                    reason = "duplicate_pause_without_resume"
                elif event == "resumed" and not paused:
                    reason = "resume_without_prior_pause"
                elif event == "trial_converted" and not trial_started:
                    reason = "trial_conversion_without_trial_start"
                if reason:
                    findings.append(
                        {
                            "table": "lifecycle_events",
                            "source_row": int(row.source_row),
                            "severity": "warning",
                            "reason": reason,
                            "subscription_id": str(subscription_id),
                        }
                    )
                if event == "trial_started":
                    trial_started = True
                if event == "paused":
                    paused = True
                elif event in {"resumed", "reactivated"}:
                    paused = False
                    terminal = False
                elif event in {"cancelled", "expired"}:
                    terminal = True
    if "billing_events" in all_rows and "currency" in all_rows["billing_events"]:
        declared_currency = (
            tables["subscriptions"]
            .dropna(subset=["currency"])
            .drop_duplicates("subscription_id")
            .set_index("subscription_id")["currency"]
            .astype(str)
            if "currency" in tables["subscriptions"]
            else pd.Series(dtype="string")
        )
        for row in (
            all_rows["billing_events"]
            .dropna(subset=["subscription_id", "currency"])
            .itertuples(index=False)
        ):
            expected = declared_currency.get(str(row.subscription_id))
            if expected is not None and str(row.currency) != expected:
                findings.append(
                    {
                        "table": "billing_events",
                        "source_row": int(row.source_row),
                        "relationship_field": "currency",
                        "referenced_value": str(row.currency),
                        "expected_value": expected,
                        "severity": "error",
                        "reason": "billing_currency_mismatch",
                    }
                )
    # Preserve accepted import tables as evidence; filter separate analysis copies.
    analysis_tables = {entity: frame.copy() for entity, frame in tables.items()}

    relationship_errors = {
        "orphan_customer_reference",
        "orphan_plan_reference",
        "orphan_subscription_reference",
        "billing_currency_mismatch",
    }
    excluded_rows: dict[str, set[int]] = {}
    for finding in findings:
        if (
            finding.get("severity") == "error"
            and finding.get("reason") in relationship_errors
        ):
            excluded_rows.setdefault(str(finding["table"]), set()).add(
                _source_row(finding["source_row"])
            )

    for entity, source_rows in excluded_rows.items():
        if entity in analysis_tables:
            analysis_tables[entity] = analysis_tables[entity][
                ~analysis_tables[entity]["source_row"].isin(source_rows)
            ].copy()

    # Child events cannot enter analysis when their parent subscription is quarantined.
    eligible_subscription_ids = set(
        analysis_tables["subscriptions"]["subscription_id"].dropna().astype(str)
    )
    imported_subscription_ids = set(
        tables["subscriptions"]["subscription_id"].dropna().astype(str)
    )

    for entity in ("billing_events", "lifecycle_events"):
        if entity not in analysis_tables:
            continue

        child_rows = analysis_tables[entity]
        quarantined_parent_rows = child_rows[
            child_rows["subscription_id"].astype(str).isin(imported_subscription_ids)
            & ~child_rows["subscription_id"].astype(str).isin(eligible_subscription_ids)
        ]
        for row in quarantined_parent_rows.itertuples(index=False):
            findings.append(
                {
                    "table": entity,
                    "source_row": int(row.source_row),
                    "relationship_field": "subscription_id",
                    "referenced_value": str(row.subscription_id),
                    "severity": "error",
                    "reason": "parent_subscription_quarantined",
                }
            )

        analysis_tables[entity] = child_rows[
            child_rows["subscription_id"].astype(str).isin(eligible_subscription_ids)
        ].copy()

    for entity, result in imports.items():
        findings.extend({"table": entity, **finding} for finding in result.findings)
    findings.sort(key=lambda finding: (str(finding["table"]), _source_row(finding["source_row"])))
    return SubscriptionImportBundle(
        tables=tables,
        imports=imports,
        findings=tuple(findings),
        analysis_tables=analysis_tables,
    )


def read_subscription_source(
    content: bytes, filename: str, *, sheet_name: str | int = 0
) -> pd.DataFrame:
    """Read one CSV/XLSX source table as text for mapping previews."""
    if not content:
        raise ValueError("Uploaded file is empty")
    suffix = Path(filename).suffix.casefold()
    if suffix == ".csv":
        return pd.read_csv(BytesIO(content), dtype="string")
    if suffix == ".xlsx":
        return pd.read_excel(
            BytesIO(content), sheet_name=sheet_name, dtype="string", engine="openpyxl"
        )
    raise ValueError("Subscription imports support CSV and .xlsx files")


def _source_row(value: object) -> int:
    if isinstance(value, int):
        return value
    return int(str(value))
