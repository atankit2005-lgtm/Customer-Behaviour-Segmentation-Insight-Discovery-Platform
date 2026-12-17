"""Independent profile contract for subscription datasets, without commerce requirements."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SubscriptionProfile:
    id: str = "subscription"
    version: str = "1.0.0"
    display_name: str = "Subscription Intelligence"
    canonical_schema_version: str = "cbsi-subscription/1.0.0"
    active_modules: tuple[str, ...] = ("subscriptions", "billing", "lifecycle_events")
    prediction_window_days: int = 90
    grace_period_days: int = 0

    def __post_init__(self) -> None:
        for field in (self.id, self.version, self.display_name, self.canonical_schema_version):
            if not field.strip():
                raise ValueError("subscription profile identity fields cannot be empty")
        if self.prediction_window_days <= 0 or self.grace_period_days < 0:
            raise ValueError("prediction window must be positive and grace period non-negative")


SUBSCRIPTION_PROFILE = SubscriptionProfile()
