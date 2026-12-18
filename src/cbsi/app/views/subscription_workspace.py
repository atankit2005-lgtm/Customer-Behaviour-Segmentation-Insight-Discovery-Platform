"""Subscription import, validation, lifecycle, revenue and customer intelligence workspace."""

from __future__ import annotations

from datetime import date
from hashlib import sha256
from io import BytesIO

import pandas as pd
import streamlit as st

from cbsi.data.provenance import (
    MappingEntry,
    SourceColumn,
    SourceReference,
    ValidationEntry,
    create_import_manifest,
)
from cbsi.subscription.analytics import (
    assign_segments,
    build_churn_labels,
    build_customer_churn_labels,
    build_customer_features,
    build_retention_cohorts,
    build_subscription_features,
    build_subscription_kpis,
    calculate_net_revenue_retention,
    calculate_payment_recovery,
    calculate_renewal_rate,
    calculate_trial_conversion,
)
from cbsi.subscription.ingestion import (
    ALLOWED,
    ENTITY_FIELDS,
    import_subscription_file,
    import_subscription_tables,
    read_subscription_source,
)
from cbsi.subscription.model import train_evaluate_subscription_churn
from cbsi.subscription.profile import SUBSCRIPTION_PROFILE


def render() -> None:
    st.title(SUBSCRIPTION_PROFILE.display_name)
    st.caption(
        f"Profile {SUBSCRIPTION_PROFILE.id}/{SUBSCRIPTION_PROFILE.version} · "
        f"{SUBSCRIPTION_PROFILE.canonical_schema_version}"
    )
    st.write(
        "Import subscription records into the separate subscription domain. Commerce transaction "
        "rows are not required or synthesized."
    )
    uploaded = st.file_uploader(
        "Choose a subscription CSV or XLSX", type=["csv", "xlsx"], key="subscription_upload"
    )
    if uploaded is None:
        st.info(
            "Upload a subscription table to begin. Required fields: subscription ID, customer ID, "
            "start date, and current status."
        )
        return
    content = uploaded.getvalue()
    sheet_name: str | int = 0
    if uploaded.name.casefold().endswith(".xlsx"):
        excel = pd.ExcelFile(BytesIO(content), engine="openpyxl")
        sheet_name = st.selectbox(
            "Subscription worksheet", excel.sheet_names, key="subscription_sheet"
        )
    try:
        raw = read_subscription_source(content, uploaded.name, sheet_name=sheet_name)
    except (ValueError, OSError, ImportError) as error:
        st.error(f"Could not inspect the uploaded source: {error}")
        return
    st.caption(
        f"Source rows: {len(raw):,} · columns: {len(raw.columns)} · "
        f"SHA-256: {sha256(content).hexdigest()[:16]}…"
    )
    fields = ("Unmapped", *sorted(ALLOWED))
    mapping: dict[str, str] = {}
    with st.form("subscription_column_mapping"):
        for index, column in enumerate(raw.columns):
            normalized = str(column).strip().casefold().replace(" ", "_")
            default = normalized if normalized in ALLOWED else "Unmapped"
            choice = st.selectbox(
                f"Map {column}",
                fields,
                index=fields.index(default),
                key=f"subscription_map_{index}",
            )
            if choice != "Unmapped":
                mapping[str(column)] = choice
        submitted = st.form_submit_button("Validate and analyze", type="primary")
    if submitted:
        try:
            result = import_subscription_file(
                content, uploaded.name, mapping, sheet_name=sheet_name
            )
        except (ValueError, OSError, ImportError) as error:
            st.error(str(error))
            return
        st.session_state["subscription_import_result"] = result
        st.session_state["subscription_base_source"] = (
            content,
            uploaded.name,
            mapping,
            sheet_name,
        )
        st.session_state.pop("subscription_import_bundle", None)
        st.session_state.pop("subscription_tables", None)
        st.session_state.pop("subscription_analysis_tables", None)
        st.session_state.pop("subscription_table_manifests", None)
        records = result.records.copy()
        records["status_observed_at"] = pd.Timestamp(date.today())
        st.session_state["subscription_records"] = records
        kind = "csv" if uploaded.name.casefold().endswith(".csv") else "excel"
        findings = tuple(
            ValidationEntry(
                rule_id=reason,
                severity="warning",
                affected_rows=1,
                message=f"Source row {finding['source_row']}: {reason}",
                example_rows=(int(finding["source_row"]),),
            )
            for finding in result.findings
            for reason in finding["reasons"]
        )
        manifest = create_import_manifest(
            source=SourceReference(
                kind=kind,
                adapter_id="subscription-file",
                adapter_version=SUBSCRIPTION_PROFILE.version,
                filename=uploaded.name,
                byte_size=len(content),
                mtime_ns=None,
                content_hash=result.content_hash,
            ),
            dataset_selection=(uploaded.name, str(sheet_name)),
            source_columns=tuple(
                SourceColumn(str(column), str(raw[column].dtype)) for column in raw.columns
            ),
            mapping=tuple(
                MappingEntry(
                    source_column=source,
                    target_field=target,
                    origin="user",
                    confidence=1.0,
                    suggested_field=None,
                    evidence=("Explicitly selected in subscription workspace",),
                )
                for source, target in result.column_mapping
            ),
            parsing_config=(
                ("format", kind),
                ("encoding", "pandas default"),
                ("date_policy", "pandas to_datetime errors=coerce"),
            ),
            validation_results=findings,
            acknowledged_warnings=(),
            cleaning_transformations=(
                "Explicit source-to-subscription mapping",
                "Date and numeric validation",
                "Duplicate subscription identifiers rejected",
            ),
            row_accounting=(
                ("source", result.source_rows),
                ("accepted", result.accepted_rows),
                ("rejected", result.rejected_rows),
            ),
            row_diagnostics=(("duplicate_subscription_ids", result.duplicate_rows),),
            canonical_schema_version=SUBSCRIPTION_PROFILE.canonical_schema_version,
            industry_config_version=f"{SUBSCRIPTION_PROFILE.id}/{SUBSCRIPTION_PROFILE.version}",
        )
        st.session_state["subscription_import_manifest"] = manifest
    result = st.session_state.get("subscription_import_result")
    records = st.session_state.get("subscription_records")
    if result is None or not isinstance(records, pd.DataFrame):
        return
    st.subheader("Import findings")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Source rows", result.source_rows)
    c2.metric("Accepted rows", result.accepted_rows)
    c3.metric("Rejected rows", result.rejected_rows)
    c4.metric("Duplicate subscription IDs", result.duplicate_rows)
    if result.findings:
        st.dataframe(pd.DataFrame(result.findings), hide_index=True)
    if not result.rejected_records.empty:
        with st.expander("Inspect rejected source rows"):
            st.dataframe(result.rejected_records, hide_index=True)
    manifest = st.session_state.get("subscription_import_manifest")
    st.caption(
        f"Import manifest `{manifest.import_id[:16] if manifest else result.content_hash[:16]}` · "
        f"source hash {result.content_hash[:16]} · mapping recorded for this session. "
        "No source rows are silently removed."
    )
    related_uploads: dict[str, tuple[bytes, str, dict[str, str], str | int]] = {}
    related_mapping_error = False
    with st.expander("Add customers, plans, billing, lifecycle, or revenue snapshot tables"):
        st.caption(
            "Each table is mapped independently. Rows with duplicate keys or orphan references "
            "remain visible in the import findings."
        )
        for entity in (
            "customers",
            "plans",
            "billing_events",
            "lifecycle_events",
            "revenue_snapshots",
        ):
            related_file = st.file_uploader(
                f"{entity.replace('_', ' ').title()} file (optional)",
                type=["csv", "xlsx"],
                key=f"subscription_related_{entity}",
            )
            if related_file is None:
                continue
            related_content = related_file.getvalue()
            related_sheet: str | int = 0
            if related_file.name.casefold().endswith(".xlsx"):
                book = pd.ExcelFile(BytesIO(related_content), engine="openpyxl")
                related_sheet = st.selectbox(
                    f"{entity.replace('_', ' ').title()} worksheet",
                    book.sheet_names,
                    key=f"subscription_related_sheet_{entity}",
                )
            try:
                related_raw = read_subscription_source(
                    related_content, related_file.name, sheet_name=related_sheet
                )
            except (ValueError, OSError, ImportError) as error:
                st.error(f"Could not inspect {entity} source: {error}")
                related_mapping_error = True
                continue
            st.caption(
                f"{entity}: {len(related_raw):,} rows · "
                f"SHA-256 {sha256(related_content).hexdigest()[:16]}…"
            )
            fields = sorted(ENTITY_FIELDS[entity][0])
            related_mapping: dict[str, str] = {}
            for index, column in enumerate(related_raw.columns):
                normalized = str(column).strip().casefold().replace(" ", "_")
                default = normalized if normalized in fields else "Unmapped"
                target = st.selectbox(
                    f"{entity}: map {column}",
                    ("Unmapped", *fields),
                    index=(fields.index(default) + 1) if default != "Unmapped" else 0,
                    key=f"subscription_related_map_{entity}_{index}",
                )
                if target != "Unmapped":
                    related_mapping[str(column)] = target
            if len(set(related_mapping.values())) != len(related_mapping):
                st.error(f"{entity}: map each canonical field from at most one source column.")
                related_mapping_error = True
            related_uploads[entity] = (
                related_content,
                related_file.name,
                related_mapping,
                related_sheet,
            )
        associate = st.button(
            "Validate and associate selected tables",
            disabled=not related_uploads or related_mapping_error,
            key="subscription_import_related_tables",
        )
        if associate:
            base_source = st.session_state.get("subscription_base_source")
            if base_source is None:
                st.error("Import the required subscriptions table before adding related tables.")
            else:
                base_content, base_name, base_mapping, base_sheet = base_source
                source_payload = {
                    "subscriptions": (base_content, base_name, base_mapping, base_sheet)
                }
                source_payload.update(
                    {entity: payload for entity, payload in related_uploads.items()}
                )
                try:
                    imported = import_subscription_tables(source_payload)
                except (ValueError, OSError, ImportError) as error:
                    st.error(f"Related table validation failed: {error}")
                else:
                    st.session_state["subscription_import_bundle"] = imported
                    st.session_state["subscription_tables"] = imported.tables
                    st.session_state["subscription_analysis_tables"] = (
                        imported.analysis_tables
                    )
                    manifests = _table_manifests(
                        imported, source_payload, {"subscriptions": base_sheet}
                    )
                    st.session_state["subscription_table_manifests"] = manifests
                    st.session_state["subscription_import_manifest"] = manifests.get(
                        "subscriptions"
                    )
                    st.session_state["subscription_records"] = imported.analysis_tables[
                        "subscriptions"
                    ].assign(status_observed_at=pd.Timestamp(date.today()))
                    st.success(
                        f"Associated {len(imported.imports)} entity tables; "
                        f"{len(imported.findings)} validation finding(s)."
                    )
    import_bundle = st.session_state.get("subscription_import_bundle")
    records = st.session_state.get("subscription_records")
    if import_bundle is not None:
        st.subheader("Multi-table data quality and provenance")
        summary = pd.DataFrame(
            [
                {
                    "Entity": entity,
                    "Source rows": item.source_rows,
                    "Accepted": item.accepted_rows,
                    "Rejected": item.rejected_rows,
                    "Duplicate keys": item.duplicate_rows,
                    "Content hash": item.content_hash,
                }
                for entity, item in import_bundle.imports.items()
            ]
        )
        st.dataframe(summary, hide_index=True)
        if import_bundle.findings:
            st.dataframe(pd.DataFrame(import_bundle.findings), hide_index=True)
        for entity, item in import_bundle.imports.items():
            if not item.rejected_records.empty:
                with st.expander(f"Inspect rejected {entity} source rows"):
                    st.dataframe(item.rejected_records, hide_index=True)
        manifests = st.session_state.get("subscription_table_manifests", {})
        st.caption(
            "Per-table import manifests: "
            + ", ".join(
                f"{entity}={manifest.import_id[:12]}" for entity, manifest in manifests.items()
            )
        )
    if records.empty:
        st.warning("No valid subscription rows are available for analysis.")
        return
    with st.sidebar:
        cutoff = st.date_input(
            "Subscription observation cutoff", value=date.today(), key="subscription_cutoff"
        )
        horizon = st.number_input(
            "Churn observation window (days)",
            min_value=1,
            max_value=730,
            value=SUBSCRIPTION_PROFILE.prediction_window_days,
        )
    tables = st.session_state.get(
        "subscription_analysis_tables",
        st.session_state.get("subscription_tables", {"subscriptions": records}),
    )
    billing_events = tables.get("billing_events")
    lifecycle_events = tables.get("lifecycle_events")
    features = build_customer_features(
        records,
        as_of=cutoff,
        billing_events=billing_events,
        events=lifecycle_events,
    )
    if features.empty:
        st.warning("No subscriptions began on or before the selected cutoff.")
        return
    segmented = assign_segments(features)
    subscription_features = build_subscription_features(
        records,
        as_of=cutoff,
        billing_events=billing_events,
        lifecycle_events=lifecycle_events,
    )
    churn_labels = build_customer_churn_labels(
        records,
        observation_cutoff=cutoff,
        prediction_days=int(horizon),
        grace_days=SUBSCRIPTION_PROFILE.grace_period_days,
        lifecycle_events=lifecycle_events,
        billing_events=billing_events,
    )
    subscription_labels = build_churn_labels(
        records,
        observation_cutoff=cutoff,
        prediction_days=int(horizon),
        grace_days=SUBSCRIPTION_PROFILE.grace_period_days,
        billing_events=billing_events,
    )
    kpis = build_subscription_kpis(
        records,
        as_of=cutoff,
        plans=tables.get("plans"),
        billing_events=billing_events,
        lifecycle_events=lifecycle_events,
        customer_labels=churn_labels,
        subscription_labels=subscription_labels,
    )
    if churn_labels.empty:
        training = features.iloc[0:0].copy()
        training["label"] = pd.Series(dtype="int8")
    else:
        training = features.merge(
            churn_labels[["customer_id", "label"]], on="customer_id", how="inner"
        )
    training["observation_cutoff"] = pd.Timestamp(cutoff)
    model_result = train_evaluate_subscription_churn(training)
    retention = build_retention_cohorts(records, as_of=cutoff)
    trial_conversion = (
        calculate_trial_conversion(records, lifecycle_events, as_of=cutoff)
        if lifecycle_events is not None
        else {"rate": None, "status": "unavailable: lifecycle events were not imported"}
    )
    payment_recovery = (
        calculate_payment_recovery(billing_events, as_of=cutoff)
        if billing_events is not None
        else {"rate": None, "status": "unavailable: billing events were not imported"}
    )
    renewal_rate = (
        calculate_renewal_rate(lifecycle_events, billing_events, as_of=cutoff)
        if lifecycle_events is not None and billing_events is not None
        else {"rate": None, "status": "unavailable: billing and lifecycle events are required"}
    )
    revenue_snapshots = tables.get("revenue_snapshots")
    nrr = pd.DataFrame()
    if revenue_snapshots is not None:
        snapshot_dates = sorted(revenue_snapshots["snapshot_date"].dropna().unique())
        if len(snapshot_dates) >= 2:
            nrr = calculate_net_revenue_retention(
                revenue_snapshots,
                cohort_start=snapshot_dates[-2],
                cohort_end=snapshot_dates[-1],
            )
    st.subheader("Subscription overview")
    metrics = st.columns(5)
    metrics[0].metric("Active subscriptions", kpis["active_subscriptions"])
    metrics[1].metric("New at cutoff", kpis["new_subscriptions"])
    metrics[2].metric("Cancelled", kpis["cancelled_subscriptions"])
    metrics[3].metric("Paused subscriptions", kpis.get("paused_subscriptions", 0))
    metrics[4].metric("Customers", len(features))
    tabs = st.tabs(
        [
            "Lifecycle",
            "Revenue",
            "Retention and cohorts",
            "Churn intelligence",
            "Segments and insights",
            "Customer detail",
        ]
    )
    with tabs[0]:
        st.subheader("Customer lifecycle")
        st.dataframe(
            segmented[
                [
                    c
                    for c in (
                        "customer_id",
                        "subscription_count",
                        "active_subscriptions",
                        "trial_subscriptions",
                        "cancelled_subscriptions",
                        "expired_subscriptions",
                        "tenure_days",
                    )
                    if c in segmented
                ]
            ],
            hide_index=True,
        )
        st.subheader("Subscription lifecycle detail")
        detail_cols = [
            name
            for name in (
                "subscription_id",
                "customer_id",
                "current_status",
                "tenure_days",
                "active_at_cutoff",
                "paused_at_cutoff",
                "trial_at_cutoff",
                "trial_converted",
                "renewal_count",
                "days_since_last_renewal",
                "days_until_next_renewal",
                "upgrade_count",
                "downgrade_count",
                "cancellation_request_count",
                "reactivation_count",
                "succeeded_payment_count",
                "failed_payment_count",
                "payment_failure_rate",
                "payment_recovery_rate",
            )
            if name in subscription_features
        ]
        st.dataframe(subscription_features[detail_cols], hide_index=True)
        st.metric(
            "Trial conversion",
            trial_conversion.get("rate"),
            help=str(trial_conversion.get("status")),
        )
    with tabs[1]:
        st.write("MRR by currency")
        st.json(kpis["mrr_by_currency"])
        st.write("ARR by currency (annualized recurring price)")
        st.json(kpis["arr_by_currency"])
        for name, why in kpis["availability"].items():
            if why.startswith("Unavailable"):
                st.caption(f"{name}: {why}")
        st.metric(
            "Failed payment recovery",
            payment_recovery.get("rate"),
            help=str(payment_recovery.get("status")),
        )
        st.metric("Renewal rate", renewal_rate.get("rate"), help=str(renewal_rate.get("status")))
        st.metric(
            "Failed payment rate",
            kpis.get("failed_payment_rate"),
            help=str(kpis["availability"].get("failed_payment_rate", "")),
        )
        if not nrr.empty:
            st.subheader("Net revenue retention by currency")
            st.dataframe(nrr, hide_index=True)
        elif revenue_snapshots is None:
            st.caption(
                "NRR unavailable: import dated, complete revenue snapshots to measure expansion "
                "and contraction."
            )
    with tabs[2]:
        st.subheader("Customer retention cohorts")
        if retention.empty:
            st.info("No mature cohort cells have complete follow-up at the selected cutoff.")
        else:
            st.dataframe(retention, hide_index=True)
    with tabs[3]:
        st.subheader("Customer-level churn labels")
        st.caption(
            "A customer is labeled churned only when all subscriptions active at cutoff end "
            "within the horizon, no new subscription/reactivation occurs, and follow-up is "
            "complete."
        )
        if churn_labels.empty:
            st.info("No uncensored customer cohort is available for this horizon.")
        else:
            st.dataframe(churn_labels, hide_index=True)
            st.metric("Observed customer churn rate", float(churn_labels["label"].mean()))
            by_type = (
                churn_labels["churn_type"]
                .value_counts()
                .rename_axis("Outcome")
                .reset_index(name="Customers")
            )
            st.dataframe(by_type, hide_index=True)
        st.caption(
            "Eligible subscription churn rate: "
            + (
                f"{kpis['subscription_churn_rate']:.1%}"
                if kpis["subscription_churn_rate"] is not None
                else "unavailable without complete follow-up"
            )
        )
        st.subheader("Predictive model evaluation")
        if model_result.status == "trained":
            st.caption(
                f"Chronological holdout: train through {model_result.train_end.date()}, "
                f"test from {model_result.test_start.date()}. The baseline and logistic model "
                "are evaluated on the later time block."
            )
            st.dataframe(model_result.metrics, hide_index=True)
        else:
            st.info(f"No churn model scores are shown: {model_result.reason}")
    with tabs[4]:
        counts = (
            segmented["segment"].value_counts().rename_axis("Segment").reset_index(name="Customers")
        )
        st.dataframe(counts, hide_index=True)
        st.dataframe(segmented[["customer_id", "segment", "segment_reason"]], hide_index=True)
        st.caption(
            "Transparent state rules; payment attention starts at a 20% observed "
            "failure share. This is an operational flag, not a learned risk score."
        )
    with tabs[5]:
        customer = st.selectbox(
            "Customer", segmented["customer_id"].astype(str).tolist(), key="subscription_customer"
        )
        st.dataframe(records.loc[records["customer_id"].astype(str).eq(customer)], hide_index=True)


def _table_manifests(imported, sources, sheet_names):
    manifests = {}
    relationship_by_table: dict[str, list[dict[str, object]]] = {}
    for finding in imported.findings:
        relationship_by_table.setdefault(str(finding["table"]), []).append(finding)
    for entity, result in imported.imports.items():
        payload = sources[entity]
        content, filename, _mapping = payload[:3]
        sheet = payload[3] if len(payload) > 3 else sheet_names.get(entity, 0)
        raw = read_subscription_source(content, filename, sheet_name=sheet)
        validations = [
            ValidationEntry(
                rule_id=str(reason),
                severity="warning",
                affected_rows=1,
                message=f"Source row {finding['source_row']}: {reason}",
                example_rows=(int(finding["source_row"]),),
            )
            for finding in result.findings
            for reason in finding["reasons"]
        ]
        validations.extend(
            ValidationEntry(
                rule_id=str(finding["reason"]),
                severity=str(finding["severity"]),
                affected_rows=1,
                message=f"{entity} source row {finding['source_row']}: {finding['reason']}",
                example_rows=(int(finding["source_row"]),),
            )
            for finding in relationship_by_table.get(entity, [])
        )
        kind = "csv" if filename.casefold().endswith(".csv") else "excel"
        manifests[entity] = create_import_manifest(
            source=SourceReference(
                kind=kind,
                adapter_id=f"subscription-{entity}-file",
                adapter_version=SUBSCRIPTION_PROFILE.version,
                filename=filename,
                byte_size=len(content),
                mtime_ns=None,
                content_hash=result.content_hash,
            ),
            dataset_selection=(filename, str(sheet)),
            source_columns=tuple(
                SourceColumn(str(column), str(raw[column].dtype)) for column in raw.columns
            ),
            mapping=tuple(
                MappingEntry(
                    source_column=source,
                    target_field=target,
                    origin="user",
                    confidence=1.0,
                    suggested_field=None,
                    evidence=("Explicitly selected in subscription workspace",),
                )
                for source, target in result.column_mapping
            ),
            parsing_config=(
                ("format", kind),
                ("worksheet", str(sheet)),
                ("date_policy", "pandas to_datetime errors=coerce"),
            ),
            validation_results=tuple(validations),
            acknowledged_warnings=(),
            cleaning_transformations=(
                f"Explicit mapping for {entity}",
                "Duplicate primary keys retained as row-level rejections",
                "Relationship errors reported without dropping records",
            ),
            row_accounting=(
                ("source", result.source_rows),
                ("accepted", result.accepted_rows),
                ("rejected", result.rejected_rows),
            ),
            row_diagnostics=(
                ("duplicates", result.duplicate_rows),
                ("relationship_findings", len(relationship_by_table.get(entity, []))),
            ),
            canonical_schema_version=SUBSCRIPTION_PROFILE.canonical_schema_version,
            industry_config_version=f"{SUBSCRIPTION_PROFILE.id}/{SUBSCRIPTION_PROFILE.version}",
        )
    return manifests
