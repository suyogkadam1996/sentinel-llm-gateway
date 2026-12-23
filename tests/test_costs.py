"""Tests for the price calculation."""

from datetime import date
from decimal import Decimal

import pytest

from sentinel.config import load_settings
from sentinel.costs import cost_of, count_tokens

SETTINGS = load_settings(env={"GROQ_API_KEY": "a", "LLM_API_KEY": "b"})


def test_every_model_in_the_routing_table_has_a_price():
    for targets in SETTINGS.routes.values():
        for target in targets:
            assert SETTINGS.prices.get(target.name), f"{target.name} has no price"


def test_new_price_starts_on_its_date():
    prices = SETTINGS.prices["gemini/gemini-3.8-flash"]
    before = cost_of(prices, date(2026, 12, 31), 1_000_000, 1_000_000)
    after = cost_of(prices, date(2027, 1, 1), 1_000_000, 1_000_000)
    assert (before, after) == (Decimal("4.50"), Decimal("9.00"))


def test_unknown_cost_is_none():
    prices = SETTINGS.prices["groq/openai/gpt-oss-20b"]
    assert cost_of(prices, date(2020, 1, 1), 10, 10) is None      # before the first price
    assert cost_of(prices, date(2027, 1, 1), None, None) is None  # no token count


@pytest.mark.parametrize("usage, expected", [
    ({"prompt_tokens": 81, "completion_tokens": 180, "total_tokens": 261}, (81, 180)),
    # Thinking counted only in the total: 100 - 11 = 89 output tokens are charged.
    ({"prompt_tokens": 11, "completion_tokens": 50, "total_tokens": 100}, (11, 89)),
    ({"prompt_tokens": 11}, (None, None)),
    (None, (None, None)),
])
def test_token_counting(usage, expected):
    assert count_tokens({"usage": usage}) == expected
