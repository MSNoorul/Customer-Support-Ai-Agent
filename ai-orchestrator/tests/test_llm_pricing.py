from decimal import Decimal

from app.llm.base import Usage
from app.llm.pricing import cost_usd


def test_cost_computed_from_usage_and_price_table():
    # Sonnet 5.5: 2500 in x $2/M + 200 out x $10/M = $0.005 + $0.002
    assert cost_usd(Usage("claude-sonnet-5-5", 2500, 200)) == Decimal("0.007000")
    # Haiku 5.5: 1200 x $0.10/M + 60 x $0.50/M
    assert cost_usd(Usage("claude-haiku-5-5", 1200, 60)) == Decimal("0.000150")


def test_default_gemini_models_have_prices():
    # Gemini 3.8 Flash at $1.50/M in + $7.50/M out (the 2027 list price; see pricing.py)
    assert cost_usd(Usage("gemini-3.8-flash", 2000, 200)) == Decimal("0.004500")
    # Gemini 3.5 Flash-Lite at $0.30/M in + $2.50/M out
    assert cost_usd(Usage("gemini-3.5-flash-lite", 1000, 40)) == Decimal("0.000400")


def test_cache_reads_are_cheaper_than_input():
    fresh = cost_usd(Usage("claude-sonnet-5-5", input_tokens=10_000))
    cached = cost_usd(Usage("claude-sonnet-5-5", cache_read_tokens=10_000))
    assert cached < fresh


def test_unknown_model_costs_zero_instead_of_failing_the_run():
    assert cost_usd(Usage("fake", 100, 100)) == Decimal(0)
