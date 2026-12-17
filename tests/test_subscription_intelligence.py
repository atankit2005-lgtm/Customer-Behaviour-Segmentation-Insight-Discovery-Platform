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
                "observation_end": "2025-04-15",
            }
        ]
    )
    billing = pd.DataFrame(
        [
            {
                "subscription_id": "s1",
                "event_date": "2025-02-05",
                "payment_status": "succeeded",
            }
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
                "event_date": "2024-02-01",
                "payment_status": "failed",
                "amount": 20,
                "currency": "USD",
            },
            {
                "billing_event_id": "b2",
                "subscription_id": "s1",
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
            {"subscription_id": "s1", "event_date": "2025-01-01", "payment_status": "failed"},
            {"subscription_id": "s1", "event_date": "2025-01-05", "payment_status": "succeeded"},
            {"subscription_id": "s2", "event_date": "2025-02-25", "payment_status": "failed"},
        ]
    )
    recovery = calculate_payment_recovery(bills, as_of="2025-03-01", recovery_window_days=30)
    assert recovery["failed_events"] == 1
    assert recovery["recovered_events"] == 1
    assert recovery["rate"] == 1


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
