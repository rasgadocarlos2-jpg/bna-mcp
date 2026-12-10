"""Unit tests for input validation, BNA response parsing and pure tools."""
from decimal import Decimal

import pytest

import server


# ---------------------------------------------------------------- Helpers

def test_positive_decimal_accepts_zero_and_finite_values():
    assert server._positive_decimal(0) == 0
    assert server._positive_decimal("12.50") == Decimal("12.50")


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), "not-a-number"])
def test_positive_decimal_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        server._positive_decimal(value)


def test_strict_positive_decimal_rejects_zero():
    assert server._strict_positive_decimal("1", "x") == Decimal("1")
    with pytest.raises(ValueError):
        server._strict_positive_decimal(0, "x")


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
    with pytest.raises(server.BNAUnavailable):
        server._unwrap({"success": False, "genericResponse": []})
    with pytest.raises(RuntimeError):
        server._unwrap({"success": True, "genericResponse": ["bad"]})


def test_rounding_uses_half_up():
    assert server._rounded(Decimal("1.235")) == 1.24
    assert server._rounded(Decimal("1.245")) == 1.25
    assert server._rounded(Decimal("1.00005"), "0.0001") == 1.0001


def test_meta_contains_source_and_fetched_at():
    meta = server._meta()
    assert meta["source"] == "bna.ao"
    assert "fetched_at" in meta
    assert "as_of" not in meta
    meta_with_as_of = server._meta(as_of="2026-12-09")
    assert meta_with_as_of["as_of"] == "2026-12-09"


# ---------------------------------------------------------------- Spread tool

def test_calculate_spread_basic():
    result = server.bna_calculate_spread(900, 920)
    assert result["buy"] == 900
    assert result["sell"] == 920
    assert result["spread_absoluto"] == 20
    assert result["ponto_medio"] == 910
    # spread_percentual = 20 / 910 * 100 ≈ 2.1978
    assert abs(result["spread_percentual"] - 2.1978) < 0.001
    assert result["_meta"]["source"] == "bna.ao"


def test_calculate_spread_zero_when_buy_equals_sell():
    result = server.bna_calculate_spread(913, 913)
    assert result["spread_absoluto"] == 0
    assert result["spread_percentual"] == 0


def test_calculate_spread_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        server.bna_calculate_spread(0, 10)
    with pytest.raises(ValueError):
        server.bna_calculate_spread(-1, 10)
    with pytest.raises(ValueError):
        server.bna_calculate_spread(100, 50)  # sell < buy
    with pytest.raises(ValueError):
        server.bna_calculate_spread("abc", 10)
