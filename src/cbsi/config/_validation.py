"""Strict, dependency-free validation helpers for the typed industry profile.

The helpers return the validated value so callers can normalise while constructing
immutable configuration objects, and raise ``ValueError`` with a field-oriented message
when a value is malformed.
"""

from __future__ import annotations

import math
from numbers import Integral, Real


def require_text(name: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def require_optional_text(name: str, value: object) -> str | None:
    if value is None:
        return None
    return require_text(name, value)


def require_bool(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a bool, not {type(value).__name__}")
    return value


def require_int_min(name: str, value: object, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise ValueError(f"{name} must be an integer, not {type(value).__name__}")
    number = int(value)
    if number < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return number


def require_positive_int(name: str, value: object) -> int:
    return require_int_min(name, value, 1)


def require_float(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a number, not {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite, not {value!r}")
    return number


def require_threshold(name: str, value: object) -> float:
    number = require_float(name, value)
    if not 0.0 < number < 1.0:
        raise ValueError(f"{name} must be strictly between 0 and 1")
    return number


def require_unit_interval(
    name: str, value: object, *, include_zero: bool, include_one: bool
) -> float:
    number = require_float(name, value)
    lower_ok = number >= 0.0 if include_zero else number > 0.0
    upper_ok = number <= 1.0 if include_one else number < 1.0
    if not (lower_ok and upper_ok):
        left = "[" if include_zero else "("
        right = "]" if include_one else ")"
        raise ValueError(f"{name} must be inside {left}0, 1{right}")
    return number


def require_unique(name: str, values: tuple[object, ...]) -> None:
    if len(set(values)) != len(values):
        raise ValueError(f"{name} entries must be unique")


def require_text_tuple(
    name: str, values: object, *, allow_empty: bool = False
) -> tuple[str, ...]:
    if not isinstance(values, tuple):
        raise ValueError(f"{name} must be a tuple of strings")
    if not values and not allow_empty:
        raise ValueError(f"{name} must not be empty")
    for item in values:
        require_text(f"{name} entry", item)
    require_unique(name, values)
    return values


def require_int_tuple(name: str, values: object, minimum: int) -> tuple[int, ...]:
    if not isinstance(values, tuple) or not values:
        raise ValueError(f"{name} must be a non-empty tuple of integers")
    for item in values:
        require_int_min(f"{name} entry", item, minimum)
    require_unique(name, values)
    return values


def require_float_tuple(
    name: str, values: object, *, positive: bool
) -> tuple[float, ...]:
    if not isinstance(values, tuple) or not values:
        raise ValueError(f"{name} must be a non-empty tuple of numbers")
    for item in values:
        number = require_float(f"{name} entry", item)
        if positive and number <= 0.0:
            raise ValueError(f"{name} entries must be positive")
    require_unique(name, values)
    return values
