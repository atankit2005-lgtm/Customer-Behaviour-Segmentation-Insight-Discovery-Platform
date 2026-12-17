"""Subscription domain and customer intelligence, independent of commerce transactions."""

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
    validate_relationships,
)
from cbsi.subscription.domain import (
    BillingEvent,
    Customer,
    Subscription,
    SubscriptionEvent,
    SubscriptionPlan,
)
from cbsi.subscription.ingestion import (
    SubscriptionImportBundle,
    SubscriptionImportResult,
    import_subscription_file,
    import_subscription_tables,
)
from cbsi.subscription.model import ChurnModelEvaluation, train_evaluate_subscription_churn

__all__ = (
    "BillingEvent",
    "Customer",
    "Subscription",
    "SubscriptionEvent",
    "SubscriptionPlan",
    "SubscriptionImportBundle",
    "SubscriptionImportResult",
    "ChurnModelEvaluation",
    "assign_segments",
    "build_churn_labels",
    "build_customer_churn_labels",
    "build_customer_features",
    "build_subscription_features",
    "build_subscription_kpis",
    "build_retention_cohorts",
    "calculate_net_revenue_retention",
    "calculate_payment_recovery",
    "calculate_renewal_rate",
    "calculate_trial_conversion",
    "import_subscription_file",
    "import_subscription_tables",
    "train_evaluate_subscription_churn",
    "validate_relationships",
)
