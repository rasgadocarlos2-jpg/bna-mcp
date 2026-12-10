"""Unit tests for input validation and BNA response parsing."""
from decimal import Decimal

import pytest

import server


def test_positive_decimal_accepts_zero_and_finite_values():
    assert server._positive_decimal(0) == 0
    assert server._positive_decimal("12.50") == Decimal("12.50")


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), "not-a-number"])
def test_positive_decimal_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        server._positive_decimal(value)


def test_decimal_rate_must_be_positive():
    assert server._decimal_rate("123.45") == Decimal("123.45")
    with pytest.raises(RuntimeError):
        server._decimal_rate("0")
    with pytest.raises(RuntimeError):
        server._decimal_rate("NaN")


def test_unwrap_accepts_list_and_object():
    assert server._unwrap({"success": True, "genericResponse": [{"x": 1}]}) == [{"x": 1}]
    assert server._unwrap({"success": True, "genericResponse": {"x": 1}}) == [{"x": 1}]
    assert server._unwrap({"success": True, "genericResponse": None}) == []


def test_unwrap_rejects_failure_or_invalid_data():
    with pytest.raises(RuntimeError):
        server._unwrap({"success": False, "genericResponse": []})
    with pytest.raises(RuntimeError):
        server._unwrap({"success": True, "genericResponse": ["bad"]})


def test_rounding_uses_half_up():
    assert server._rounded(Decimal("1.235")) == 1.24
    assert server._rounded(Decimal("1.245")) == 1.25
    assert server._rounded(Decimal("1.00005"), "0.0001") == 1.0001
