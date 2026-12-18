from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from cbsi.subscription import (
    BillingEvent,
    Subscription,
    SubscriptionPlan,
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
    import_subscription_file,
    import_subscription_tables,
    train_evaluate_subscription_churn,
    validate_relationships,
)


def sample() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "customer_id": "c1",
                "plan_id": "p1",
                "subscription_start_date": "2024-01-01",
                "current_status": "active",
                "status_observed_at": "2025-01-01",
                "billing_frequency": "monthly",
                "amount": 20,
                "currency": "USD",
                "cancellation_date": None,
                "subscription_end_date": None,
                "observation_end": "2025-12-31",
            },
            {
                "subscription_id": "s2",
                "customer_id": "c1",
                "plan_id": "p2",
                "subscription_start_date": "2024-06-01",
                "current_status": "active",
                "status_observed_at": "2025-01-01",
                "billing_frequency": "annual",
                "amount": 120,
                "currency": "EUR",
                "cancellation_date": None,
                "subscription_end_date": None,
                "observation_end": "2025-12-31",
            },
            {
                "subscription_id": "s3",
                "customer_id": "c2",
                "plan_id": None,
                "subscription_start_date": "2024-03-01",
                "current_status": "cancelled",
                "status_observed_at": "2025-01-01",
                "billing_frequency": "monthly",
                "amount": 5,
                "currency": "USD",
                "cancellation_date": "2025-02-01",
                "subscription_end_date": "2025-02-01",
                "observation_end": "2025-12-31",
            },
        ]
    )


def test_domain_validation_and_multiple_customer_subscriptions() -> None:
    sub = Subscription("sub-1", "customer-1", "plan-1", date(2024, 1, 1), "active")
    assert sub.customer_id == "customer-1"
    assert SubscriptionPlan("plan-1", "Standard", Decimal("12"), "monthly", "USD").price == 12
    with pytest.raises(ValueError, match="unsupported subscription status"):
        Subscription("s", "c", None, date(2024, 1, 1), "lost")
    with pytest.raises(ValueError, match="precedes"):
        Subscription("s", "c", None, date(2024, 2, 1), "active", cancellation_date=date(2024, 1, 1))


def test_billing_event_rejects_unknown_payment_status() -> None:
    with pytest.raises(ValueError, match="payment status"):
        BillingEvent("b", "s", datetime(2024, 1, 1), Decimal("10"), "USD", "charge", "unknown")


def test_features_preserve_currency_and_multiple_subscriptions() -> None:
    features = build_customer_features(sample(), as_of="2025-01-01")
    customer = features.set_index("customer_id").loc["c1"]
    assert customer.subscription_count == 2
    assert len(features.loc[features.customer_id.eq("c1")]) == 1
    customer = features.set_index("customer_id").loc["c1"]
    assert customer.mrr_USD == pytest.approx(20)
    assert customer.mrr_EUR == pytest.approx(10)


def test_features_exclude_future_subscriptions() -> None:
    features = build_customer_features(sample(), as_of="2024-04-01")
    assert features.set_index("customer_id").loc["c1", "subscription_count"] == 1
    assert features.set_index("customer_id").loc["c1", "active_subscriptions"] == 0
    assert features.set_index("customer_id").loc["c1", "status_unknown_subscriptions"] == 1


def test_payment_failure_rate_uses_only_observed_events() -> None:
    bills = pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "event_date": "2024-01-10",
                "payment_status": "failed",
                "amount": 20,
                "currency": "USD",
            },
            {
                "subscription_id": "s1",
                "event_date": "2024-02-10",
                "payment_status": "succeeded",
                "amount": 20,
                "currency": "USD",
            },
            {
                "subscription_id": "s1",
                "event_date": "2026-01-10",
                "payment_status": "failed",
                "amount": 20,
                "currency": "USD",
            },
        ]
    )
    features = build_customer_features(sample(), as_of="2025-01-01", billing_events=bills)
    assert features.set_index("customer_id").loc["c1", "payment_failure_rate"] == pytest.approx(0.5)
    assert features.set_index("customer_id").loc["c1", "failed_payment_count"] == 1


def test_kpis_do_not_mix_currency_and_leave_unsupported_metrics_unavailable() -> None:
    kpis = build_subscription_kpis(sample(), as_of="2025-01-01")
    assert kpis["mrr_by_currency"] == {"EUR": pytest.approx(10), "USD": pytest.approx(20)}
    assert kpis["arr_by_currency"] == {"EUR": pytest.approx(120), "USD": pytest.approx(240)}
    assert kpis["availability"]["net_revenue_retention"].startswith("Unavailable")
    assert kpis["voluntary_churn_rate"] is None


def test_churn_labels_use_effective_end_not_failed_payment_or_cancellation_request() -> None:
    data = sample()
    data.loc[data.subscription_id.eq("s3"), "current_status"] = "active"
    data["cancellation_requested_date"] = ["2025-01-15", None, None]
    labels = build_churn_labels(data, observation_cutoff="2025-01-01", prediction_days=90)
    by_id = labels.set_index("subscription_id")
    assert by_id.loc["s1", "label"] == 0
    assert by_id.loc["s3", "label"] == 1


def test_churn_labels_censor_incomplete_followup_and_mark_voluntary() -> None:
    data = sample()
    data.loc[data.subscription_id.eq("s1"), "cancellation_date"] = "2025-02-15"
    data.loc[data.subscription_id.eq("s1"), "subscription_end_date"] = "2025-02-28"
    data.loc[data.subscription_id.eq("s2"), "observation_end"] = "2025-02-01"
    labels = build_churn_labels(data, observation_cutoff="2025-01-01", prediction_days=90)
    assert labels.set_index("subscription_id").loc["s1", "label"] == 1
    assert labels.set_index("subscription_id").loc["s1", "churn_type"] == "voluntary"
    assert "s2" not in set(labels.subscription_id)


def test_recovery_within_grace_period_clears_churn_label() -> None:
    data = sample()
    data.loc[data.subscription_id.eq("s1"), "cancellation_date"] = "2025-02-01"
    data.loc[data.subscription_id.eq("s1"), "recovered_date"] = "2025-02-05"
    labels = build_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90, grace_days=7
    )
    row = labels.set_index("subscription_id").loc["s1"]
    assert row.label == 0
    assert row.churn_type == "recovered"


def test_effective_termination_uses_earliest_date_and_ignores_request_date() -> None:
    data = sample().iloc[[0]].copy()
    data["cancellation_date"] = "2025-03-01"
    data["subscription_end_date"] = "2025-02-01"
    data["cancellation_requested_date"] = "2025-01-15"
    result = build_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    ).iloc[0]
    assert result.effective_termination_date == pd.Timestamp("2025-02-01")
    assert result.label == 1
    assert result.churn_type == "unknown"


def test_missing_termination_dates_do_not_create_churn_label() -> None:
    data = sample().iloc[[0]].copy()
    data["cancellation_date"] = None
    data["subscription_end_date"] = None
    data["cancellation_requested_date"] = "2025-02-01"
    result = build_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    ).iloc[0]
    assert pd.isna(result.effective_termination_date)
    assert result.label == 0
    assert result.churn_type == "none"


@pytest.mark.parametrize("status", ["cancelled", "expired"])
def test_future_observed_terminal_status_cannot_affect_historical_label(status: str) -> None:
    data = sample().iloc[[0]].copy()
    data["current_status"] = status
    data["status_observed_at"] = "2025-02-01"
    result = build_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert result.empty


@pytest.mark.parametrize("status", ["cancelled", "expired"])
def test_customer_churn_censors_future_observed_terminal_state(status: str) -> None:
    data = sample().iloc[[0]].copy()
    data["current_status"] = status
    data["status_observed_at"] = "2025-02-01"
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert labels.empty


@pytest.mark.parametrize("status", ["trial", "paused", "cancelled", "expired"])
def test_non_paid_or_terminal_states_are_not_paid_churn_eligible(status: str) -> None:
    data = sample().iloc[[0]].copy()
    data["current_status"] = status
    result = build_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert result.empty


@pytest.mark.parametrize("status", ["trial", "paused"])
def test_trial_and_paused_customers_are_outside_paid_churn_cohort(status: str) -> None:
    data = sample().iloc[[0]].copy()
    data["current_status"] = status
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert labels.empty


def test_reactivated_subscription_is_excluded_from_churn_positive() -> None:
    data = sample().iloc[[0]].copy()
    data["subscription_end_date"] = "2025-02-01"
    events = pd.DataFrame(
        [{"subscription_id": "s1", "event_type": "reactivated", "event_date": "2025-02-05"}]
    )
    result = build_churn_labels(
        data,
        observation_cutoff="2025-01-01",
        prediction_days=90,
        lifecycle_events=events,
    ).iloc[0]
    assert result.label == 0
    assert result.churn_type == "reactivated"


def test_termination_attribution_is_unknown_without_evidence() -> None:
    data = sample().iloc[[0]].copy()
    data["subscription_end_date"] = "2025-02-01"
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert labels.iloc[0].label == 1
    assert labels.iloc[0].churn_type == "unknown_termination"


def test_segments_are_explainable_and_rule_based() -> None:
    features = pd.DataFrame(
        {
            "customer_id": ["a", "b"],
            "active_subscriptions": [1, 0],
            "trial_subscriptions": [0, 0],
            "payment_failure_rate": [0.5, None],
        }
    )
    result = assign_segments(features).set_index("customer_id")
    assert result.loc["a", "segment"] == "Payment attention"
    assert "20%" in result.loc["a", "segment_reason"]
    assert result.loc["b", "segment"] == "Inactive subscribers"


def test_csv_ingestion_maps_fields_and_reports_rejects() -> None:
    raw = b"sid,cid,start,state\nS1,C1,2024-01-01,active\nS1,C2,2024-01-02,trial\nS3,,bad,unknown\n"
    result = import_subscription_file(
        raw,
        "subs.csv",
        {
            "sid": "subscription_id",
            "cid": "customer_id",
            "start": "subscription_start_date",
            "state": "current_status",
        },
    )
    assert result.source_rows == 3
    assert result.accepted_rows == 1
    assert result.duplicate_rows == 1
    assert result.rejected_rows == 2
    assert result.findings[0]["source_row"] == 3


def test_import_rejects_non_finite_or_negative_money() -> None:
    raw = (
        b"sid,cid,start,state,amount\n"
        b"S1,C1,2024-01-01,active,inf\n"
        b"S2,C2,2024-01-01,active,-2\n"
    )
    result = import_subscription_file(
        raw,
        "subs.csv",
        {
            "sid": "subscription_id",
            "cid": "customer_id",
            "start": "subscription_start_date",
            "state": "current_status",
            "amount": "amount",
        },
    )
    assert result.accepted_rows == 0
    reasons = {reason for finding in result.findings for reason in finding["reasons"]}
    assert reasons >= {
        "invalid_amount",
        "negative_amount",
    }


def test_import_requires_explicit_required_mappings() -> None:
    with pytest.raises(ValueError, match="Required fields"):
        import_subscription_file(b"x\na\n", "x.csv", {"x": "plan_id"})


def test_xlsx_ingestion_uses_explicit_mapping() -> None:
    content = BytesIO()
    pd.DataFrame(
        {
            "sub": ["s1"],
            "customer": ["c1"],
            "started": ["2024-01-01"],
            "state": ["active"],
        }
    ).to_excel(content, index=False)
    result = import_subscription_file(
        content.getvalue(),
        "subscriptions.xlsx",
        {
            "sub": "subscription_id",
            "customer": "customer_id",
            "started": "subscription_start_date",
            "state": "current_status",
        },
    )
    assert result.accepted_rows == 1
    assert result.records.loc[0, "subscription_id"] == "s1"


def test_streamlit_subscription_upload_to_analysis() -> None:
    app_file = Path(__file__).resolve().parents[1] / "src" / "cbsi" / "app" / "main.py"
    app = AppTest.from_file(str(app_file)).run(timeout=30)
    app.radio(key="page").set_value("Subscription Intelligence").run(timeout=30)
    content = (
        b"subscription_id,customer_id,subscription_start_date,current_status,"
        b"billing_frequency,amount,currency\n"
        b"sub-1,c-1,2024-01-01,active,monthly,20,USD\n"
    )
    app.file_uploader(key="subscription_upload").set_value(
        ("subscriptions.csv", content, "text/csv")
    ).run(timeout=30)
    next(button for button in app.button if button.label == "Validate and analyze").click()
    app.run(timeout=30)
    assert not app.exception
    assert app.session_state["subscription_import_result"].accepted_rows == 1
    assert app.session_state["subscription_import_manifest"].industry_config_version == (
        "subscription/1.0.0"
    )
    assert app.session_state["subscription_records"].loc[0, "status_observed_at"] is not None
    assert any(metric.label == "Active subscriptions" for metric in app.metric)
    app.file_uploader(key="subscription_related_customers").set_value(
        ("customers.csv", b"customer_id\nc-1\n", "text/csv")
    ).run(timeout=30)
    app.button(key="subscription_import_related_tables").click()
    app.run(timeout=30)
    assert not app.exception
    assert set(app.session_state["subscription_tables"]) == {"subscriptions", "customers"}
    assert set(app.session_state["subscription_analysis_tables"]) == {
        "subscriptions",
        "customers",
    }
    assert app.session_state["subscription_records"]["subscription_id"].tolist() == [
        "sub-1"
    ]
    assert set(app.session_state["subscription_table_manifests"]) == {
        "subscriptions",
        "customers",
    }


def test_relationship_validation_exposes_dangling_refs_and_currency_mismatch() -> None:
    subs = pd.DataFrame(
        {
            "subscription_id": ["s1"],
            "customer_id": ["missing-customer"],
            "plan_id": ["missing-plan"],
            "currency": ["USD"],
        }
    )
    plans = pd.DataFrame({"plan_id": ["other-plan"]})
    customers = pd.DataFrame({"customer_id": ["other-customer"]})
    billing = pd.DataFrame({"subscription_id": ["s1"], "currency": ["EUR"]})
    findings = validate_relationships(
        subs, customers=customers, plans=plans, billing_events=billing
    )
    assert len(findings) == 3
    assert any("currency" in item for item in findings)


def test_multi_table_import_keeps_duplicate_and_orphan_rows_with_provenance() -> None:
    sources = {
        "customers": (
            b"customer_id\nc1\n",
            "customers.csv",
            {"customer_id": "customer_id"},
        ),
        "plans": (
            b"plan_id,plan_name,price,billing_frequency,currency\np1,Monthly,10,monthly,USD\n",
            "plans.csv",
            {
                field: field
                for field in ("plan_id", "plan_name", "price", "billing_frequency", "currency")
            },
        ),
        "subscriptions": (
            b"subscription_id,customer_id,plan_id,subscription_start_date,current_status\ns1,c1,p1,2024-01-01,active\ns2,missing,p9,2024-01-02,active\n",
            "subscriptions.csv",
            {
                field: field
                for field in (
                    "subscription_id",
                    "customer_id",
                    "plan_id",
                    "subscription_start_date",
                    "current_status",
                )
            },
        ),
        "billing_events": (
            b"billing_event_id,subscription_id,event_date,amount,event_type,payment_status\nb1,s1,2024-02-01,10,renewal,succeeded\nb1,orphan,2024-03-01,10,renewal,failed\n",
            "billing.csv",
            {
                field: field
                for field in (
                    "billing_event_id",
                    "subscription_id",
                    "event_date",
                    "amount",
                    "event_type",
                    "payment_status",
                )
            },
        ),
        "lifecycle_events": (
            b"event_id,subscription_id,event_date,event_type\ne1,s1,2024-02-01,renewed\n",
            "lifecycle.csv",
            {field: field for field in ("event_id", "subscription_id", "event_date", "event_type")},
        ),
    }
    bundle = import_subscription_tables(sources)
    assert set(bundle.tables) == set(sources)
    assert len(bundle.tables["subscriptions"]) == 2
    assert len(bundle.tables["billing_events"]) == 1
    assert len(bundle.analysis_tables["subscriptions"]) == 1
    assert bundle.analysis_tables["subscriptions"]["subscription_id"].tolist() == ["s1"]
    assert len(bundle.analysis_tables["billing_events"]) == 1
    assert bundle.analysis_tables["billing_events"]["billing_event_id"].tolist() == ["b1"]
    assert len(bundle.analysis_tables["lifecycle_events"]) == 1
    assert bundle.analysis_tables["lifecycle_events"]["event_id"].tolist() == ["e1"]
    assert len(bundle.imports["billing_events"].rejected_records) == 1
    assert bundle.imports["billing_events"].content_hash
    reasons: set[str] = set()
    for finding in bundle.findings:
        if "reason" in finding:
            reasons.add(str(finding["reason"]))
        reasons.update(finding.get("reasons", ()))
    assert "orphan_customer_reference" in reasons
    assert "orphan_plan_reference" in reasons
    assert "orphan_subscription_reference" in reasons
    assert "duplicate_billing_event_id" in reasons


def test_customer_churn_requires_all_subscriptions_to_end() -> None:
    data = pd.DataFrame(
        [
            {
                "customer_id": "c1",
                "subscription_id": "s1",
                "subscription_start_date": "2024-01-01",
                "current_status": "active",
                "status_observed_at": "2025-01-01",
                "cancellation_date": "2025-02-01",
                "subscription_end_date": None,
                "observation_end": "2025-12-31",
            },
            {
                "customer_id": "c1",
                "subscription_id": "s2",
                "subscription_start_date": "2024-02-01",
                "current_status": "active",
                "status_observed_at": "2025-01-01",
                "cancellation_date": None,
                "subscription_end_date": None,
                "observation_end": "2025-12-31",
            },
            {
                "customer_id": "c2",
                "subscription_id": "s3",
                "subscription_start_date": "2024-02-01",
                "current_status": "active",
                "status_observed_at": "2025-01-01",
                "cancellation_date": "2025-02-01",
                "subscription_end_date": "2025-02-01",
                "observation_end": "2025-12-31",
            },
            {
                "customer_id": "c3",
                "subscription_id": "s4",
                "subscription_start_date": "2024-02-01",
                "current_status": "active",
                "status_observed_at": "2025-01-01",
                "cancellation_date": None,
                "subscription_end_date": "2025-02-01",
                "termination_reason": "payment_failure",
                "observation_end": "2025-12-31",
            },
        ]
    )
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    ).set_index("customer_id")
    assert labels.loc["c1", "label"] == 0
    assert labels.loc["c2", "churn_type"] == "voluntary"
    assert labels.loc["c3", "churn_type"] == "involuntary"


def test_customer_churn_clears_payment_failure_recovered_during_grace() -> None:
    subscriptions = pd.DataFrame(
        [
            {
                "customer_id": "c1",
                "subscription_id": "s1",
                "subscription_start_date": "2024-01-01",
                "current_status": "active",
                "status_observed_at": "2025-01-01",
                "subscription_end_date": "2025-02-01",
                "termination_reason": "payment_failure",
                "termination_invoice_id": "invoice-1",
                "observation_end": "2025-04-15",
            }
        ]
    )
    billing = pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "invoice_id": "invoice-1",
                "event_date": "2025-01-30",
                "payment_status": "failed",
            },
            {
                "subscription_id": "s1",
                "invoice_id": "invoice-1",
                "event_date": "2025-02-08",
                "payment_status": "succeeded",
            },
        ]
    )
    result = build_customer_churn_labels(
        subscriptions,
        observation_cutoff="2025-01-01",
        prediction_days=90,
        grace_days=10,
        billing_events=billing,
    ).iloc[0]
    assert result.label == 0
    assert result.churn_type == "recovered"


def test_subscription_features_capture_event_history_and_payment_recovery() -> None:
    subscriptions = sample().iloc[[0]].copy()
    billing = pd.DataFrame(
        [
            {
                "billing_event_id": "b1",
                "subscription_id": "s1",
                "invoice_id": "invoice-1",
                "event_date": "2024-02-01",
                "payment_status": "failed",
                "amount": 20,
                "currency": "USD",
            },
            {
                "billing_event_id": "b2",
                "subscription_id": "s1",
                "invoice_id": "invoice-1",
                "event_date": "2024-02-04",
                "payment_status": "succeeded",
                "amount": 20,
                "currency": "USD",
            },
        ]
    )
    events = pd.DataFrame(
        [
            {
                "event_id": "e1",
                "subscription_id": "s1",
                "event_date": "2024-02-02",
                "event_type": "upgraded",
            },
            {
                "event_id": "e2",
                "subscription_id": "s1",
                "event_date": "2024-03-01",
                "event_type": "renewed",
            },
            {
                "event_id": "e3",
                "subscription_id": "s1",
                "event_date": "2026-01-01",
                "event_type": "downgraded",
            },
        ]
    )
    features = build_subscription_features(
        subscriptions, as_of="2025-01-01", billing_events=billing, lifecycle_events=events
    ).iloc[0]
    assert features.upgrade_count == 1
    assert features.downgrade_count == 0
    assert features.succeeded_payment_count == 1
    assert features.failed_payment_count == 1
    assert features.payment_recovery_rate == pytest.approx(1.0)


def test_trial_conversion_and_renewal_rate_require_mature_cohorts() -> None:
    subscriptions = pd.DataFrame(
        {"subscription_id": ["s1", "s2"], "trial_start_date": ["2024-01-01", "2025-01-01"]}
    )
    events = pd.DataFrame(
        [
            {
                "event_id": "e1",
                "subscription_id": "s1",
                "event_date": "2024-01-10",
                "event_type": "trial_converted",
            },
            {
                "event_id": "e2",
                "subscription_id": "s1",
                "event_date": "2024-02-01",
                "event_type": "renewal_due",
            },
        ]
    )
    bills = pd.DataFrame(
        [
            {
                "billing_event_id": "b1",
                "subscription_id": "s1",
                "event_date": "2024-02-03",
                "event_type": "renewal",
                "payment_status": "succeeded",
            }
        ]
    )
    conversion = calculate_trial_conversion(subscriptions, events, as_of="2024-03-01")
    renewal = calculate_renewal_rate(events, bills, as_of="2024-03-05")
    assert conversion["rate"] == 1
    assert conversion["eligible_trials"] == 1
    assert renewal["rate"] == 1


def test_payment_recovery_kpi_excludes_unmatured_failures() -> None:
    bills = pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "invoice_id": "inv-1",
                "event_date": "2025-01-01",
                "payment_status": "failed",
            },
            {
                "subscription_id": "s1",
                "invoice_id": "inv-1",
                "event_date": "2025-01-05",
                "payment_status": "succeeded",
            },
            {
                "subscription_id": "s2",
                "invoice_id": "inv-2",
                "event_date": "2025-02-25",
                "payment_status": "failed",
            },
        ]
    )
    recovery = calculate_payment_recovery(bills, as_of="2025-03-01", recovery_window_days=30)
    assert recovery["failed_events"] == 1
    assert recovery["recovered_events"] == 1
    assert recovery["rate"] == 1


def test_payment_recovery_ignores_success_before_failed_attempt() -> None:
    bills = pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "invoice_id": "inv-1",
                "event_date": "2025-01-02",
                "payment_status": "succeeded",
            },
            {
                "subscription_id": "s1",
                "invoice_id": "inv-1",
                "event_date": "2025-01-05",
                "payment_status": "failed",
            },
        ]
    )
    result = calculate_payment_recovery(
        bills, as_of="2025-02-10", recovery_window_days=30
    )
    assert result["rate"] == 0
    assert result["recovered_events"] == 0


def test_payment_recovery_respects_window_and_requires_invoice_linkage() -> None:
    bills = pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "invoice_id": "inv-1",
                "event_date": "2025-01-01",
                "payment_status": "failed",
            },
            {
                "subscription_id": "s1",
                "invoice_id": "inv-1",
                "event_date": "2025-02-05",
                "payment_status": "succeeded",
            },
        ]
    )
    outside = calculate_payment_recovery(
        bills, as_of="2025-03-05", recovery_window_days=30
    )
    assert outside["rate"] == 0
    unlinked = calculate_payment_recovery(
        bills.drop(columns="invoice_id"), as_of="2025-03-05", recovery_window_days=30
    )
    assert unlinked["rate"] is None
    assert "unavailable" in unlinked["status"]


def test_payment_recovery_within_window_requires_same_invoice() -> None:
    bills = pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "invoice_id": "inv-1",
                "event_date": "2025-01-01",
                "payment_status": "failed",
            },
            {
                "subscription_id": "s1",
                "invoice_id": "inv-2",
                "event_date": "2025-01-05",
                "payment_status": "succeeded",
            },
        ]
    )
    result = calculate_payment_recovery(
        bills, as_of="2025-02-10", recovery_window_days=30
    )
    assert result["rate"] == 0


def _churn_with_attempts(
    attempts: list[tuple[str, str, str, str]], *, recovery_window_days: int = 30
) -> pd.Series:
    subscriptions = pd.DataFrame(
        [{
            "customer_id": "c1", "subscription_id": "s1",
            "subscription_start_date": "2024-01-01", "current_status": "active",
            "status_observed_at": "2025-01-01", "subscription_end_date": "2025-02-01",
            "termination_reason": "payment_failure", "termination_invoice_id": "inv-1",
            "observation_end": "2025-05-01",
        }]
    )
    billing = pd.DataFrame([
        {"subscription_id": sub, "invoice_id": invoice, "event_date": event_date,
         "payment_status": status}
        for sub, invoice, event_date, status in (
            ("s1", "inv-1", "2025-01-30", "failed"), *attempts
        )
    ])
    return build_customer_churn_labels(
        subscriptions, observation_cutoff="2025-01-01", prediction_days=90,
        grace_days=10, recovery_window_days=recovery_window_days, billing_events=billing,
    ).iloc[0]


def test_invoice_recovery_latest_attempt_failed_success_failed() -> None:
    result = _churn_with_attempts([
        ("s1", "inv-1", "2025-02-02", "succeeded"),
        ("s1", "inv-1", "2025-02-03", "failed"),
    ])
    assert result.label == 1


def test_invoice_recovery_latest_attempt_failed_success_failed_success() -> None:
    result = _churn_with_attempts([
        ("s1", "inv-1", "2025-02-02", "succeeded"),
        ("s1", "inv-1", "2025-02-03", "failed"),
        ("s1", "inv-1", "2025-02-04", "succeeded"),
    ])
    assert result.label == 0


def test_invoice_recovery_requires_success_within_recovery_window() -> None:
    result = _churn_with_attempts(
        [("s1", "inv-1", "2025-02-05", "succeeded")], recovery_window_days=2
    )
    assert result.label == 1


def test_invoice_recovery_isolated_by_invoice_and_attempts() -> None:
    cross_invoice = _churn_with_attempts([
        ("s1", "inv-2", "2025-02-02", "succeeded"),
    ])
    repeated_same_invoice = _churn_with_attempts([
        ("s1", "inv-1", "2025-01-31", "failed"),
        ("s1", "inv-1", "2025-02-02", "succeeded"),
    ])
    assert cross_invoice.label == 1
    assert repeated_same_invoice.label == 0


def test_recovery_does_not_infer_missing_invoice_linkage() -> None:
    result = _churn_with_attempts([("s1", "", "2025-02-02", "succeeded")])
    assert result.label == 1


@pytest.mark.parametrize(
    ("first", "second", "expected", "unknown"),
    [
        ("2025-01-05 10:00:00", "2025-01-05 15:00:00", 1.0, 0),
        ("2025-01-05 15:00:00", "2025-01-05 10:00:00", 0.0, 0),
        ("2025-01-05", "2025-01-05", None, 1),
    ],
)
def test_payment_recovery_preserves_time_and_unknown_date_only_order(
    first: str, second: str, expected: float | None, unknown: int
) -> None:
    billing = pd.DataFrame([
        {"subscription_id": "s1", "invoice_id": "inv", "event_date": first,
         "payment_status": "failed"},
        {"subscription_id": "s1", "invoice_id": "inv", "event_date": second,
         "payment_status": "succeeded"},
    ])
    result = calculate_payment_recovery(
        billing, as_of="2025-02-10", recovery_window_days=30
    )
    assert result["rate"] == expected
    assert result["unknown_failed_events"] == unknown


def test_subscription_positional_constructor_preserves_source_and_import_ids() -> None:
    subscription = Subscription(
        "s1", "c1", "p1", date(2024, 1, 1), "active", "monthly", "USD",
        None, None, None, None, "source-old", "import-old",
    )
    assert subscription.source_id == "source-old"
    assert subscription.import_id == "import-old"
    assert subscription.termination_invoice_id is None


def test_subscription_recovery_is_unavailable_with_mixed_linked_failures() -> None:
    subscriptions = sample().iloc[[0]].copy()
    billing = pd.DataFrame([
        {"billing_event_id": "b1", "subscription_id": "s1", "invoice_id": "inv1",
         "event_date": "2024-01-01", "payment_status": "failed"},
        {"billing_event_id": "b2", "subscription_id": "s1", "invoice_id": "inv1",
         "event_date": "2024-01-02", "payment_status": "succeeded"},
        {"billing_event_id": "b3", "subscription_id": "s1", "invoice_id": None,
         "event_date": "2024-01-03", "payment_status": "failed"},
    ])
    feature = build_subscription_features(
        subscriptions, as_of="2025-01-01", billing_events=billing
    ).iloc[0]
    assert pd.isna(feature.payment_recovery_rate)
    assert feature.unknown_matured_failed_attempt_count == 1
    assert feature.payment_recovery_partial_coverage


def test_payment_recovery_compares_timezone_aware_instants_in_utc() -> None:
    billing = pd.DataFrame([
        {"subscription_id": "s1", "invoice_id": "inv", "event_date": "2025-01-05T10:00:00-05:00",
         "payment_status": "failed"},
        {"subscription_id": "s1", "invoice_id": "inv", "event_date": "2025-01-05T14:00:00Z",
         "payment_status": "succeeded"},
    ])
    result = calculate_payment_recovery(
        billing, as_of="2025-02-10", recovery_window_days=30
    )
    assert result["rate"] == 0


@pytest.mark.parametrize(
    ("terminal", "payment", "expected"),
    [
        ("2025-02-01 12:00:00", "2025-02-01 10:00:00", "involuntary"),
        ("2025-02-01 12:00:00", "2025-02-01 15:00:00", "unknown_termination"),
        ("2025-02-01 12:00:00", "2025-02-01 12:00:00", "unknown_termination"),
        ("2025-02-01", "2025-02-01 10:00:00", "unknown_termination"),
    ],
)
def test_same_day_terminal_and_billing_order_is_not_invented(
    terminal: str, payment: str, expected: str
) -> None:
    subscriptions = pd.DataFrame([
        {"customer_id": "c1", "subscription_id": "s1", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01",
         "subscription_end_date": terminal, "termination_invoice_id": "inv",
         "observation_end": "2025-05-01"},
    ])
    billing = pd.DataFrame([
        {"subscription_id": "s1", "invoice_id": "inv", "event_date": payment,
         "payment_status": "failed"},
    ])
    result = build_customer_churn_labels(
        subscriptions, observation_cutoff="2025-01-01", prediction_days=90,
        billing_events=billing,
    ).iloc[0]
    assert result.churn_type == expected


@pytest.mark.parametrize(
    ("new_status", "terminal", "expected"),
    [
        ("active", None, 0),
        ("trial", None, 1),
        ("paused", None, 1),
        ("cancelled", "2025-02-10", 1),
        ("expired", "2025-02-10", 1),
    ],
)
def test_customer_churn_new_subscription_requires_paid_endpoint_state(
    new_status: str, terminal: str | None, expected: int
) -> None:
    data = pd.DataFrame([
        {"customer_id": "c1", "subscription_id": "old", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01",
         "subscription_end_date": "2025-02-01", "observation_end": "2025-05-01"},
        {"customer_id": "c1", "subscription_id": "new", "subscription_start_date": "2025-02-05",
         "current_status": new_status, "status_observed_at": "2025-03-01",
         "subscription_end_date": terminal, "observation_end": "2025-05-01"},
    ])
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert len(labels) == 1
    assert labels.iloc[0].label == expected


def test_customer_churn_censors_unresolved_new_relationship() -> None:
    data = pd.DataFrame([
        {"customer_id": "c1", "subscription_id": "old", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01",
         "subscription_end_date": "2025-02-01", "observation_end": "2025-05-01"},
        {"customer_id": "c1", "subscription_id": "new", "subscription_start_date": "2025-02-05",
         "current_status": "active", "status_observed_at": "2025-05-01",
         "subscription_end_date": None, "observation_end": "2025-05-01"},
    ])
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert labels.empty


def test_customer_churn_censors_future_terminal_concurrent_subscription() -> None:
    data = pd.DataFrame([
        {"customer_id": "c1", "subscription_id": "ending", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01",
         "subscription_end_date": "2025-02-01", "observation_end": "2025-05-01"},
        {"customer_id": "c1", "subscription_id": "unknown", "subscription_start_date": "2024-02-01",
         "current_status": "expired", "status_observed_at": "2025-04-01",
         "subscription_end_date": None, "observation_end": "2025-05-01"},
    ])
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01", prediction_days=90
    )
    assert labels.empty


def test_customer_churn_does_not_use_status_observed_after_timestamp_cutoff() -> None:
    data = pd.DataFrame([
        {"customer_id": "c1", "subscription_id": "s1", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01T15:00:00Z",
         "subscription_end_date": None, "observation_end": "2025-05-01"},
    ])
    labels = build_customer_churn_labels(
        data, observation_cutoff="2025-01-01T12:00:00Z", prediction_days=90
    )
    assert labels.empty


def test_linked_billing_attribution_uses_timestamped_lifecycle_termination() -> None:
    subscriptions = pd.DataFrame([
        {"customer_id": "c1", "subscription_id": "s1", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01",
         "subscription_end_date": None, "termination_invoice_id": "inv",
         "observation_end": "2025-05-01"},
    ])
    lifecycle = pd.DataFrame([
        {"subscription_id": "s1", "event_type": "expired", "event_date": "2025-02-01T12:00:00Z"},
    ])
    billing = pd.DataFrame([
        {"subscription_id": "s1", "invoice_id": "inv", "event_date": "2025-02-01T10:00:00Z",
         "payment_status": "failed"},
    ])
    result = build_customer_churn_labels(
        subscriptions, observation_cutoff="2025-01-01", prediction_days=90,
        billing_events=billing, lifecycle_events=lifecycle,
    ).iloc[0]
    assert result.churn_type == "involuntary"


def _customer_churn_for_cancellation(
    cancellation_date: str | None,
    *,
    cutoff: str = "2025-01-01T12:00:00Z",
    billing: pd.DataFrame | None = None,
    concurrent_end: bool = False,
) -> pd.DataFrame:
    rows = [{
        "customer_id": "c1", "subscription_id": "s1",
        "subscription_start_date": "2024-01-01", "current_status": "active",
        "status_observed_at": "2025-01-01T09:00:00Z",
        "cancellation_date": cancellation_date,
        "termination_invoice_id": "inv-1", "observation_end": "2025-05-01",
    }]
    if concurrent_end:
        rows.append({
            "customer_id": "c1", "subscription_id": "s2",
            "subscription_start_date": "2024-02-01", "current_status": "active",
            "status_observed_at": "2025-01-01T09:00:00Z",
            "subscription_end_date": "2025-02-01", "observation_end": "2025-05-01",
        })
    return build_customer_churn_labels(
        pd.DataFrame(rows), observation_cutoff=cutoff, prediction_days=90,
        billing_events=billing,
    )


@pytest.mark.parametrize(
    ("cancellation", "expected_rows", "expected_at_risk"),
    [
        ("2025-01-01T15:00:00Z", 1, 1),
        ("2025-01-01T10:00:00Z", 0, None),
    ],
)
def test_customer_churn_preserves_cancellation_time_at_explicit_cutoff(
    cancellation: str, expected_rows: int, expected_at_risk: int | None
) -> None:
    labels = _customer_churn_for_cancellation(cancellation)
    assert len(labels) == expected_rows
    if expected_at_risk is not None:
        assert labels.iloc[0].at_risk_subscriptions == expected_at_risk
        assert labels.iloc[0].label == 1


def test_customer_churn_censors_date_only_cancellation_on_timestamp_cutoff_day() -> None:
    labels = _customer_churn_for_cancellation(
        "2025-01-01", concurrent_end=True
    )
    assert labels.empty


def test_date_only_cancellation_and_same_day_payment_do_not_infer_recovery() -> None:
    billing = pd.DataFrame([
        {"subscription_id": "s1", "invoice_id": "inv-1", "event_date": "2025-01-30",
         "payment_status": "failed"},
        {"subscription_id": "s1", "invoice_id": "inv-1", "event_date": "2025-02-01",
         "payment_status": "succeeded"},
    ])
    labels = _customer_churn_for_cancellation(
        "2025-02-01", cutoff="2025-01-01", billing=billing
    )
    assert labels.iloc[0].label == 1
    assert labels.iloc[0].churn_type == "voluntary"


def _customer_event_count(as_of: str, event_date: str) -> int:
    features = build_customer_features(
        sample().iloc[[0]],
        as_of=as_of,
        events=pd.DataFrame([
            {"event_id": "e1", "subscription_id": "s1", "event_date": event_date,
             "event_type": "renewed"},
        ]),
    )
    return int(features.get("renewed_event_count", pd.Series([0])).iloc[0])


@pytest.mark.parametrize(
    ("event_date", "expected"),
    [
        ("2025-01-01T15:00:00Z", 0),
        ("2025-01-01T10:00:00Z", 1),
        ("2025-01-01", 0),
    ],
)
def test_customer_lifecycle_feature_obeys_timestamp_cutoff(
    event_date: str, expected: int
) -> None:
    assert _customer_event_count("2025-01-01T12:00:00Z", event_date) == expected


def test_customer_lifecycle_feature_normalizes_timezone_offsets_to_same_instant() -> None:
    features = build_customer_features(
        sample().iloc[[0]],
        as_of="2025-01-01T11:00:00Z",
        events=pd.DataFrame([
            {"event_id": "e1", "subscription_id": "s1", "event_date": "2025-01-01T10:00:00Z",
             "event_type": "renewed"},
            {"event_id": "e2", "subscription_id": "s1", "event_date": "2025-01-01T12:00:00+02:00",
             "event_type": "renewed"},
            {"event_id": "e3", "subscription_id": "s1", "event_date": "2025-01-01T16:00:00+04:00",
             "event_type": "renewed"},
        ]),
    )
    assert features.loc[0, "renewed_event_count"] == 2


def test_customer_lifecycle_date_only_cutoff_includes_its_calendar_day() -> None:
    assert _customer_event_count("2025-01-01", "2025-01-01") == 1


@pytest.mark.parametrize(
    ("as_of", "renewal", "expected"),
    [
        ("2025-01-01", "2025-01-02", 1),
        ("2025-01-01", "2025-01-01", 0),
        ("2025-01-01", "2024-12-31", None),
        ("2025-01-01T12:00:00Z", "2025-01-01T15:00:00Z", 0),
        ("2025-01-01T12:00:00Z", "2025-01-01T10:00:00Z", None),
        ("2025-01-01T12:00:00Z", "2025-01-01", None),
    ],
)
def test_days_until_next_renewal_respects_calendar_and_timestamp_cutoffs(
    as_of: str, renewal: str, expected: int | None
) -> None:
    subscriptions = sample().iloc[[0]].copy()
    subscriptions["next_renewal_date"] = renewal
    feature = build_subscription_features(subscriptions, as_of=as_of).iloc[0]
    value = feature.days_until_next_renewal
    if expected is None:
        assert pd.isna(value)
    else:
        assert value == expected


def test_invoice_recovery_does_not_cross_subscription_for_shared_invoice_id() -> None:
    subscriptions = pd.DataFrame([
        {"customer_id": "c1", "subscription_id": "s1", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01",
         "subscription_end_date": "2025-02-01", "termination_invoice_id": "shared-invoice",
         "observation_end": "2025-05-01"},
        {"customer_id": "c2", "subscription_id": "s2", "subscription_start_date": "2024-01-01",
         "current_status": "active", "status_observed_at": "2025-01-01",
         "subscription_end_date": None, "observation_end": "2025-05-01"},
    ])
    billing = pd.DataFrame([
        {"subscription_id": "s1", "invoice_id": "shared-invoice", "event_date": "2025-01-30",
         "payment_status": "failed"},
        {"subscription_id": "s2", "invoice_id": "shared-invoice", "event_date": "2025-02-02",
         "payment_status": "succeeded"},
    ])
    labels = build_customer_churn_labels(
        subscriptions, observation_cutoff="2025-01-01", prediction_days=90,
        grace_days=10, billing_events=billing,
    ).set_index("customer_id")
    assert labels.loc["c1", "label"] == 1
    assert labels.loc["c1", "churn_type"] == "involuntary"


def test_cohort_retention_omits_incomplete_periods() -> None:
    data = pd.DataFrame(
        [
            {
                "customer_id": "c1",
                "subscription_start_date": "2024-01-01",
                "subscription_end_date": None,
                "cancellation_date": None,
                "observation_end": "2024-06-30",
            },
            {
                "customer_id": "c2",
                "subscription_start_date": "2024-01-05",
                "subscription_end_date": "2024-02-01",
                "cancellation_date": "2024-02-01",
                "observation_end": "2024-06-30",
            },
        ]
    )
    cohorts = build_retention_cohorts(data, as_of="2024-04-01", periods_months=(1, 3))
    assert set(cohorts["months_since_cohort"]) == {1, 3}
    assert cohorts.set_index("months_since_cohort").loc[1, "retention_rate"] == pytest.approx(0.5)


def test_nrr_reconciles_expansion_and_contraction_per_currency() -> None:
    snapshots = pd.DataFrame(
        [
            {"customer_id": "c1", "snapshot_date": "2024-01-01", "currency": "USD", "mrr": 100},
            {"customer_id": "c2", "snapshot_date": "2024-01-01", "currency": "USD", "mrr": 100},
            {"customer_id": "c1", "snapshot_date": "2024-02-01", "currency": "USD", "mrr": 150},
            {"customer_id": "c2", "snapshot_date": "2024-02-01", "currency": "USD", "mrr": 50},
        ]
    )
    result = calculate_net_revenue_retention(
        snapshots, cohort_start="2024-01-01", cohort_end="2024-02-01"
    ).iloc[0]
    assert result.nrr == pytest.approx(1.0)
    assert result.expansion_mrr == pytest.approx(50)
    assert result.contraction_and_churn_mrr == pytest.approx(50)


def test_nrr_does_not_assume_missing_end_snapshot_means_zero() -> None:
    snapshots = pd.DataFrame(
        [{"customer_id": "c1", "snapshot_date": "2024-01-01", "currency": "USD", "mrr": 100}]
    )
    result = calculate_net_revenue_retention(
        snapshots, cohort_start="2024-01-01", cohort_end="2024-02-01"
    )
    assert result.iloc[0]["status"] == "unavailable: incomplete end snapshot"


def test_model_evaluation_uses_later_time_block_and_prior_baseline() -> None:
    rows = []
    for month in range(10):
        for customer in range(10):
            label = customer % 2
            rows.append(
                {
                    "customer_id": f"c{customer}",
                    "observation_cutoff": pd.Timestamp("2024-01-01") + pd.DateOffset(months=month),
                    "label": label,
                    "payment_failure_rate": float(label),
                    "future_revenue": 10_000 + label,
                }
            )
    evaluation = train_evaluate_subscription_churn(pd.DataFrame(rows))
    assert evaluation.status == "trained"
    assert evaluation.train_end < evaluation.test_start
    assert evaluation.feature_names == ("payment_failure_rate",)
    assert set(evaluation.metrics["model"]) == {"prior_baseline", "logistic_regression"}


def test_model_evaluation_reports_insufficient_temporal_data_without_training() -> None:
    rows = pd.DataFrame(
        {
            "customer_id": ["a", "b"],
            "observation_cutoff": ["2024-01-01", "2024-01-01"],
            "label": [0, 1],
            "active_subscriptions": [1, 0],
        }
    )
    result = train_evaluate_subscription_churn(rows)
    assert result.status == "unavailable"
    assert result.model is None
    assert "distinct observation dates" in result.reason


def test_relationship_quarantine_cascades_and_preserves_evidence() -> None:
    sources = {
        "customers": (
            b"customer_id\nc1\n",
            "customers.csv",
            {"customer_id": "customer_id"},
        ),
        "plans": (
            b"plan_id,plan_name,price,billing_frequency,currency\np1,Monthly,10,monthly,USD\n",
            "plans.csv",
            {
                field: field
                for field in ("plan_id", "plan_name", "price", "billing_frequency", "currency")
            },
        ),
        "subscriptions": (
            b"subscription_id,customer_id,plan_id,subscription_start_date,current_status,currency\n"
            b"s1,c1,p1,2024-01-01,active,USD\n"
            b"s2,missing,p1,2024-01-02,active,USD\n",
            "subscriptions.csv",
            {
                field: field
                for field in (
                    "subscription_id",
                    "customer_id",
                    "plan_id",
                    "subscription_start_date",
                    "current_status",
                    "currency",
                )
            },
        ),
        "billing_events": (
            b"billing_event_id,subscription_id,event_date,amount,currency,event_type,payment_status\n"
            b"b1,s1,2024-02-01,10,USD,renewal,succeeded\n"
            b"b2,s2,2024-02-02,10,USD,renewal,failed\n"
            b"b3,missing,2024-02-03,10,USD,renewal,failed\n"
            b"b4,s1,2024-02-04,10,EUR,renewal,failed\n",
            "billing.csv",
            {
                field: field
                for field in (
                    "billing_event_id",
                    "subscription_id",
                    "event_date",
                    "amount",
                    "currency",
                    "event_type",
                    "payment_status",
                )
            },
        ),
        "lifecycle_events": (
            b"event_id,subscription_id,event_date,event_type\n"
            b"e1,s1,2024-02-01,resumed\n"
            b"e2,s2,2024-02-02,cancelled\n"
            b"e3,missing,2024-02-03,created\n",
            "lifecycle.csv",
            {
                field: field
                for field in ("event_id", "subscription_id", "event_date", "event_type")
            },
        ),
        "revenue_snapshots": (
            b"snapshot_id,customer_id,snapshot_date,mrr,currency\n"
            b"r1,c1,2024-02-01,10,USD\n"
            b"r2,missing,2024-02-01,20,USD\n",
            "revenue.csv",
            {
                field: field
                for field in ("snapshot_id", "customer_id", "snapshot_date", "mrr", "currency")
            },
        ),
    }

    bundle = import_subscription_tables(sources)

    # Evidence tables retain all accepted source records, including relationship-invalid rows.
    assert len(bundle.tables["subscriptions"]) == 2
    assert len(bundle.tables["billing_events"]) == 4
    assert len(bundle.tables["lifecycle_events"]) == 3
    assert len(bundle.tables["revenue_snapshots"]) == 2

    # Analytics tables exclude orphan subscriptions and their dependent events.
    assert bundle.analysis_tables["subscriptions"]["subscription_id"].tolist() == ["s1"]
    assert bundle.analysis_tables["billing_events"]["billing_event_id"].tolist() == ["b1"]
    assert bundle.analysis_tables["lifecycle_events"]["event_id"].tolist() == ["e1"]
    assert bundle.analysis_tables["revenue_snapshots"]["snapshot_id"].tolist() == ["r1"]

    reasons = [str(finding.get("reason")) for finding in bundle.findings]
    assert "orphan_customer_reference" in reasons
    assert "orphan_subscription_reference" in reasons
    assert "billing_currency_mismatch" in reasons
    assert "parent_subscription_quarantined" in reasons

    expected_relationships = {
        ("subscriptions", 3, "customer_id", "missing", "orphan_customer_reference"),
        ("billing_events", 4, "subscription_id", "missing", "orphan_subscription_reference"),
        ("billing_events", 5, "currency", "EUR", "billing_currency_mismatch"),
        ("billing_events", 3, "subscription_id", "s2", "parent_subscription_quarantined"),
        ("lifecycle_events", 3, "subscription_id", "s2", "parent_subscription_quarantined"),
        ("lifecycle_events", 4, "subscription_id", "missing", "orphan_subscription_reference"),
        ("revenue_snapshots", 3, "customer_id", "missing", "orphan_customer_reference"),
    }

    actual_relationships = {
        (
            finding["table"],
            finding["source_row"],
            finding["relationship_field"],
            finding["referenced_value"],
            finding["reason"],
        )
        for finding in bundle.findings
        if finding.get("reason") in {
            "orphan_customer_reference",
            "orphan_subscription_reference",
            "billing_currency_mismatch",
            "parent_subscription_quarantined",
        }
    }

    assert actual_relationships == expected_relationships
    assert all(
        finding.get("severity") == "error"
        for finding in bundle.findings
        if finding.get("reason") in {
            "orphan_customer_reference",
            "orphan_subscription_reference",
            "billing_currency_mismatch",
            "parent_subscription_quarantined",
        }
    )

    # Lifecycle sequence anomalies are warnings and do not quarantine valid-parent events.
    warning_findings = [
        finding
        for finding in bundle.findings
        if finding.get("table") == "lifecycle_events"
        and finding.get("severity") == "warning"
    ]
    assert any(
        finding.get("reason") == "resume_without_prior_pause"
        for finding in warning_findings
    )
    assert "e1" in bundle.analysis_tables["lifecycle_events"]["event_id"].tolist()


def test_missing_customer_and_plan_tables_do_not_create_orphan_findings() -> None:
    sources = {
        "subscriptions": (
            b"subscription_id,customer_id,plan_id,subscription_start_date,current_status\n"
            b"s1,c1,p1,2024-01-01,active\n",
            "subscriptions.csv",
            {
                field: field
                for field in (
                    "subscription_id",
                    "customer_id",
                    "plan_id",
                    "subscription_start_date",
                    "current_status",
                )
            },
        ),
    }

    bundle = import_subscription_tables(sources)

    assert bundle.analysis_tables["subscriptions"]["subscription_id"].tolist() == ["s1"]
    assert not any(
        finding.get("reason") in {
            "orphan_customer_reference",
            "orphan_plan_reference",
        }
        for finding in bundle.findings
    )

def test_rejected_parent_subscription_excludes_child_events() -> None:
    sources = {
        "subscriptions": (
            b"subscription_id,customer_id,subscription_start_date,current_status\n"
            b"s-rejected,c1,2024-01-01,suspended\n",
            "subscriptions.csv",
            {
                field: field
                for field in (
                    "subscription_id",
                    "customer_id",
                    "subscription_start_date",
                    "current_status",
                )
            },
        ),
        "billing_events": (
            b"billing_event_id,subscription_id,event_date,amount,event_type,payment_status\n"
            b"b1,s-rejected,2024-02-01,10,renewal,succeeded\n",
            "billing.csv",
            {
                field: field
                for field in (
                    "billing_event_id",
                    "subscription_id",
                    "event_date",
                    "amount",
                    "event_type",
                    "payment_status",
                )
            },
        ),
        "lifecycle_events": (
            b"event_id,subscription_id,event_date,event_type\n"
            b"e1,s-rejected,2024-02-01,created\n",
            "lifecycle.csv",
            {
                field: field
                for field in ("event_id", "subscription_id", "event_date", "event_type")
            },
        ),
    }

    bundle = import_subscription_tables(sources)

    assert bundle.imports["subscriptions"].rejected_rows == 1
    assert "invalid_current_status" in bundle.imports["subscriptions"].findings[0]["reasons"]
    assert bundle.tables["subscriptions"].empty
    assert bundle.analysis_tables["subscriptions"].empty
    assert bundle.analysis_tables["billing_events"].empty
    assert bundle.analysis_tables["lifecycle_events"].empty

    orphan_findings = [
        finding
        for finding in bundle.findings
        if finding.get("reason") == "orphan_subscription_reference"
    ]
    assert {
        (
            finding["table"],
            finding["source_row"],
            finding["relationship_field"],
            finding["referenced_value"],
            finding["severity"],
            finding["reason"],
        )
        for finding in orphan_findings
    } == {
        (
            "billing_events",
            2,
            "subscription_id",
            "s-rejected",
            "error",
            "orphan_subscription_reference",
        ),
        (
            "lifecycle_events",
            2,
            "subscription_id",
            "s-rejected",
            "error",
            "orphan_subscription_reference",
        ),
    }
