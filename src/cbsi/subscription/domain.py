"""Validated subscription records. Amounts use Decimal and retain explicit currency."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

STATUSES = frozenset(
    {"trial", "active", "paused", "pending_cancellation", "cancelled", "expired", "reactivated"}
)
BILLING_FREQUENCIES = frozenset({"weekly", "monthly", "quarterly", "annual", "one_time", "unknown"})
EVENT_TYPES = frozenset(
    {
        "created",
        "trial_started",
        "trial_converted",
        "renewed",
        "renewal_due",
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
    }
)


def _identifier(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _currency(value: str | None) -> None:
    if value is not None and (len(value) != 3 or not value.isalpha() or value != value.upper()):
        raise ValueError("currency must be an uppercase three-letter code or None")


@dataclass(frozen=True)
class Customer:
    customer_id: str
    attributes: tuple[tuple[str, str], ...] = ()
    acquisition_date: date | None = None

    def __post_init__(self) -> None:
        _identifier("customer_id", self.customer_id)


@dataclass(frozen=True)
class SubscriptionPlan:
    plan_id: str
    plan_name: str
    price: Decimal | None
    billing_frequency: str
    currency: str | None

    def __post_init__(self) -> None:
        _identifier("plan_id", self.plan_id)
        _identifier("plan_name", self.plan_name)
        if self.price is not None and (not self.price.is_finite() or self.price < 0):
            raise ValueError("plan price must be finite and non-negative")
        if self.billing_frequency not in BILLING_FREQUENCIES:
            raise ValueError("unsupported billing frequency")
        _currency(self.currency)


@dataclass(frozen=True)
class Subscription:
    subscription_id: str
    customer_id: str
    plan_id: str | None
    subscription_start_date: date
    current_status: str
    billing_frequency: str = "unknown"
    currency: str | None = None
    trial_start_date: date | None = None
    trial_end_date: date | None = None
    cancellation_date: date | None = None
    subscription_end_date: date | None = None
    source_id: str | None = None
    import_id: str | None = None
    termination_invoice_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("subscription_id", "customer_id"):
            _identifier(name, getattr(self, name))
        if self.plan_id is not None:
            _identifier("plan_id", self.plan_id)
        if self.termination_invoice_id is not None:
            _identifier("termination_invoice_id", self.termination_invoice_id)
        if self.current_status not in STATUSES:
            raise ValueError("unsupported subscription status")
        if self.billing_frequency not in BILLING_FREQUENCIES:
            raise ValueError("unsupported billing frequency")
        _currency(self.currency)
        if (
            self.trial_start_date
            and self.trial_end_date
            and self.trial_end_date < self.trial_start_date
        ):
            raise ValueError("trial_end_date precedes trial_start_date")
        if self.cancellation_date and self.cancellation_date < self.subscription_start_date:
            raise ValueError("cancellation_date precedes subscription start")
        if self.subscription_end_date and self.subscription_end_date < self.subscription_start_date:
            raise ValueError("subscription_end_date precedes subscription start")


@dataclass(frozen=True)
class BillingEvent:
    billing_event_id: str
    subscription_id: str
    event_date: datetime
    amount: Decimal
    currency: str | None
    event_type: str
    payment_status: str
    source_id: str | None = None
    invoice_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("billing_event_id", "subscription_id"):
            _identifier(name, getattr(self, name))
        if self.invoice_id is not None:
            _identifier("invoice_id", self.invoice_id)
        if not self.amount.is_finite():
            raise ValueError("billing amount must be finite")
        _currency(self.currency)
        if self.event_type not in {"charge", "refund", "renewal", "adjustment"}:
            raise ValueError("unsupported billing event type")
        if self.payment_status not in {"succeeded", "failed", "pending", "refunded"}:
            raise ValueError("unsupported payment status")


@dataclass(frozen=True)
class SubscriptionEvent:
    event_id: str
    subscription_id: str
    event_date: datetime
    event_type: str
    previous_value: str | None = None
    new_value: str | None = None
    source_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("event_id", "subscription_id"):
            _identifier(name, getattr(self, name))
        if self.event_type not in EVENT_TYPES:
            raise ValueError("unsupported subscription event type")
