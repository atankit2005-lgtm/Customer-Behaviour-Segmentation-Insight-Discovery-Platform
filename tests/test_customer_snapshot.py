from __future__ import annotations

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from cbsi.data.schema import TRANSACTION_COLUMNS
from cbsi.features.customer import (
    CUSTOMER_FEATURE_COLUMNS,
    LIFECYCLE_STAGES,
    build_customer_features,
)


def _purchase(
    customer_id: str = "A",
    invoice_no: str = "I-1",
    day: str = "2021-01-01",
    *,
    quantity: int = 1,
    unit_price: float = 10.0,
    stock_code: str = "S-1",
) -> dict[str, object]:
    return {
        "invoice_no": invoice_no,
        "stock_code": stock_code,
        "description": "Product",
        "quantity": quantity,
        "invoice_date": pd.Timestamp(day),
        "unit_price": unit_price,
        "customer_id": customer_id,
        "country": "United Kingdom",
    }


def _frame(*rows: dict[str, object]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=TRANSACTION_COLUMNS)


def _returns(*rows: tuple[object, str, float]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"customer_id": customer_id, "invoice_date": pd.Timestamp(day), "quantity": quantity}
            for customer_id, day, quantity in rows
        ]
    )


def _customer(features: pd.DataFrame, customer_id: str = "A") -> pd.Series:
    return features.set_index("customer_id").loc[customer_id]


def test_default_cutoff_is_latest_purchase_plus_one_day() -> None:
    features = build_customer_features(
        _frame(
            _purchase(day="2021-01-01"),
            _purchase(invoice_no="I-2", day="2021-01-10"),
        )
    )

    row = _customer(features)
    assert row["recency_days"] == 1
    assert row["tenure_days"] == 10


def test_explicit_as_of_excludes_its_own_date_and_sets_recency() -> None:
    features = build_customer_features(
        _frame(
            _purchase(day="2021-01-01"),
            _purchase(invoice_no="I-2", day="2021-01-05"),
            _purchase(invoice_no="I-3", day="2021-01-10"),
        ),
        as_of="2021-01-10",
    )

    row = _customer(features)
    assert row["frequency"] == 2
    assert row["monetary"] == pytest.approx(20.0)
    assert row["recency_days"] == 5


def test_customers_without_pre_cutoff_purchases_get_no_artificial_row() -> None:
    features = build_customer_features(
        _frame(
            _purchase(customer_id="A", day="2021-01-01"),
            _purchase(customer_id="B", invoice_no="I-9", day="2021-01-20"),
        ),
        as_of="2021-01-15",
    )

    assert features["customer_id"].tolist() == ["A"]


@pytest.mark.parametrize("as_of", ["not-a-date", pd.NaT])
def test_unparseable_as_of_is_rejected(as_of: object) -> None:
    with pytest.raises(ValueError, match="as_of must be a valid timestamp"):
        build_customer_features(_frame(_purchase()), as_of=as_of)


def test_timezone_aware_as_of_is_rejected() -> None:
    with pytest.raises(ValueError, match="as_of must be timezone-naive"):
        build_customer_features(_frame(_purchase()), as_of="2021-01-10T00:00:00+00:00")


def test_as_of_before_every_purchase_is_rejected() -> None:
    with pytest.raises(ValueError, match="as_of must be later than at least one eligible purchase"):
        build_customer_features(_frame(_purchase(day="2021-01-01")), as_of="2020-12-31")


def test_tenure_is_measured_from_the_first_purchase_to_the_cutoff() -> None:
    features = build_customer_features(
        _frame(
            _purchase(day="2021-01-01"),
            _purchase(invoice_no="I-2", day="2021-03-01"),
        ),
        as_of="2021-04-01",
    )

    row = _customer(features)
    assert row["tenure_days"] == 90
    assert row["recency_days"] == 31


@pytest.mark.parametrize(
    ("tenure_days", "recency_days", "expected"),
    [
        (90, 10, "New"),
        (90, 90, "New"),
        (91, 90, "Active"),
        (91, 91, "Lapsing"),
        (200, 180, "Lapsing"),
        (200, 181, "Dormant"),
    ],
)
def test_lifecycle_boundaries_follow_ordered_rules(
    tenure_days: int, recency_days: int, expected: str
) -> None:
    as_of = pd.Timestamp("2021-12-31")
    first = as_of - pd.Timedelta(days=tenure_days)
    last = as_of - pd.Timedelta(days=recency_days)

    features = build_customer_features(
        _frame(
            _purchase(day=first.isoformat()),
            _purchase(invoice_no="I-2", day=last.isoformat()),
        ),
        as_of=as_of,
    )

    row = _customer(features)
    assert row["tenure_days"] == tenure_days
    assert row["recency_days"] == recency_days
    assert row["lifecycle_stage"] == expected
    assert row["lifecycle_stage"] in LIFECYCLE_STAGES


def test_no_return_records_mean_a_zero_return_rate() -> None:
    features = build_customer_features(_frame(_purchase(quantity=10)))

    assert _customer(features)["return_rate"] == pytest.approx(0.0)


def test_return_rate_uses_absolute_returned_units_over_purchased_units() -> None:
    features = build_customer_features(
        _frame(
            _purchase(quantity=4),
            _purchase(invoice_no="I-2", day="2021-01-02", quantity=6),
        ),
        as_of="2021-02-01",
        returns=_returns(("A", "2021-01-05", -2), ("A", "2021-01-06", -3)),
    )

    assert _customer(features)["return_rate"] == pytest.approx(0.5)


def test_return_rate_is_capped_at_one() -> None:
    features = build_customer_features(
        _frame(_purchase(quantity=10)),
        as_of="2021-02-01",
        returns=_returns(("A", "2021-01-05", -15)),
    )

    assert _customer(features)["return_rate"] == pytest.approx(1.0)


def test_returns_at_or_after_the_cutoff_are_excluded() -> None:
    features = build_customer_features(
        _frame(_purchase(quantity=10)),
        as_of="2021-01-10",
        returns=_returns(
            ("A", "2021-01-09", -2),
            ("A", "2021-01-10", -2),
            ("A", "2021-01-11", -2),
        ),
    )

    assert _customer(features)["return_rate"] == pytest.approx(0.2)


def test_missing_customer_ids_and_unknown_return_customers_are_ignored() -> None:
    features = build_customer_features(
        _frame(_purchase(quantity=10)),
        as_of="2021-02-01",
        returns=_returns((None, "2021-01-05", -5), ("B", "2021-01-05", -4)),
    )

    assert features["customer_id"].tolist() == ["A"]
    assert _customer(features)["return_rate"] == pytest.approx(0.0)


@pytest.mark.parametrize("returned_quantity", [-2, 2])
def test_returned_quantity_sign_does_not_change_the_rate(returned_quantity: int) -> None:
    features = build_customer_features(
        _frame(_purchase(quantity=10)),
        as_of="2021-02-01",
        returns=_returns(("A", "2021-01-05", returned_quantity)),
    )

    assert _customer(features)["return_rate"] == pytest.approx(0.2)


def test_returns_do_not_inflate_purchase_metrics() -> None:
    purchases = _frame(
        _purchase(quantity=4, unit_price=5.0),
        _purchase(invoice_no="I-2", day="2021-01-02", quantity=6, unit_price=5.0),
    )
    without = build_customer_features(purchases, as_of="2021-03-01")
    with_returns = build_customer_features(
        purchases,
        as_of="2021-03-01",
        returns=_returns(("A", "2021-02-01", -3)),
    )

    assert_frame_equal(
        without.drop(columns="return_rate"), with_returns.drop(columns="return_rate")
    )
    assert _customer(with_returns)["return_rate"] == pytest.approx(0.3)


def test_default_cutoff_extends_over_return_records() -> None:
    features = build_customer_features(
        _frame(_purchase(quantity=2)),
        returns=_returns(("A", "2021-03-01", -1)),
    )

    assert _customer(features)["return_rate"] == pytest.approx(0.5)


def test_output_keeps_the_documented_schema_and_does_not_mutate_inputs() -> None:
    purchases = _frame(_purchase(quantity=2))
    returns = _returns(("A", "2021-02-01", -1))
    original_purchases = purchases.copy(deep=True)
    original_returns = returns.copy(deep=True)

    features = build_customer_features(purchases, as_of="2021-03-01", returns=returns)

    assert tuple(features.columns) == CUSTOMER_FEATURE_COLUMNS
    assert_frame_equal(purchases, original_purchases)
    assert_frame_equal(returns, original_returns)


def test_same_day_snapshot_accepts_zero_day_recency() -> None:
    features = build_customer_features(
        _frame(
            _purchase(day="2020-12-01 09:00:00"),
            _purchase(invoice_no="I-2", day="2021-03-31 08:00:00"),
        ),
        as_of="2021-03-31 18:00:00",
    )

    row = _customer(features)
    assert row["recency_days"] == 0
    assert row["tenure_days"] == 120
    assert row["lifecycle_stage"] == "Active"


def test_non_midnight_cutoff_is_exclusive_and_uses_calendar_days() -> None:
    features = build_customer_features(
        _frame(
            _purchase(day="2021-01-01 12:00:00"),
            _purchase(invoice_no="I-2", day="2021-01-08 09:00:00"),
            _purchase(invoice_no="I-3", day="2021-01-10 17:59:00"),
            _purchase(invoice_no="I-4", day="2021-01-10 18:00:00"),
            _purchase(invoice_no="I-5", day="2021-01-10 19:30:00"),
            _purchase(invoice_no="I-6", day="2021-01-11 08:00:00"),
        ),
        as_of="2021-01-10 18:00:00",
    )

    row = _customer(features)
    assert row["frequency"] == 3
    assert row["monetary"] == pytest.approx(30.0)
    assert row["recency_days"] == 0
    assert row["tenure_days"] == 9


def test_timezone_aware_purchase_dates_are_rejected() -> None:
    purchases = _frame(_purchase(day="2021-01-01"))
    purchases["invoice_date"] = purchases["invoice_date"].dt.tz_localize("UTC")

    with pytest.raises(ValueError, match="timezone-naive"):
        build_customer_features(purchases, as_of="2021-02-01")


def test_timezone_aware_return_dates_are_rejected() -> None:
    returns = _returns(("A", "2021-01-05", -1))
    returns["invoice_date"] = returns["invoice_date"].dt.tz_localize("UTC")

    with pytest.raises(ValueError, match="timezone-naive"):
        build_customer_features(_frame(_purchase()), as_of="2021-02-01", returns=returns)
