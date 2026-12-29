import importlib
from decimal import Decimal
from typing import Any

import pytest


def pricing() -> Any:
    """app.providers.pricing, imported at call time (the module does not exist before the build)."""
    return importlib.import_module("app.providers.pricing")


class TestFR_L2:
    def test_fr_l2_1_cost_usd_computes_from_the_price_table(self) -> None:
        cost = pricing().cost_usd("openai", "gpt-6-luna", 1000, 500)
        assert isinstance(cost, Decimal)
        assert cost == Decimal("0.00035")

    def test_fr_l2_1_fake_model_is_free(self) -> None:
        assert pricing().cost_usd("fake", "fake", 10**6, 10**6) == 0

    def test_fr_l2_1_unpriced_pair_raises_key_error(self) -> None:
        with pytest.raises(KeyError):
            pricing().cost_usd("openai", "nope", 1, 1)

    def test_fr_l2_1_price_table_has_exactly_the_current_models(self) -> None:
        prices = pricing().PRICES
        assert prices == {
            ("openai", "gpt-6-luna"): (Decimal("0.10"), Decimal("0.50")),
            ("openai", "gpt-6.1-terra"): (Decimal("1.00"), Decimal("5.00")),
            ("anthropic", "claude-haiku-5-5"): (Decimal("0.10"), Decimal("0.50")),
            ("anthropic", "claude-sonnet-5-6"): (Decimal("2.00"), Decimal("10.00")),
            ("anthropic", "claude-opus-5-6"): (Decimal("4.00"), Decimal("20.00")),
            ("fake", "fake"): (Decimal("0"), Decimal("0")),
        }

    def test_fr_l2_1_cost_is_quantized_to_8_places(self) -> None:
        # gpt-6-luna: 1 input token is 0.10 / 1e6 = 0.0000001 USD.
        assert str(pricing().cost_usd("openai", "gpt-6-luna", 1, 0)) == "1.0E-7"
        # gpt-6.1-terra: 3 input tokens (3e-6) + 1 output token (5e-6).
        assert pricing().cost_usd("openai", "gpt-6.1-terra", 3, 1) == Decimal("0.00000800")
