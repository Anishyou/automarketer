import importlib
from decimal import Decimal
from typing import Any

import pytest


def pricing() -> Any:
    """app.providers.pricing, imported at call time (the module does not exist before the build)."""
    return importlib.import_module("app.providers.pricing")


class TestFR_L2:
    def test_fr_l2_1_cost_usd_computes_from_the_price_table(self) -> None:
        cost = pricing().cost_usd("openai", "gpt-4o-mini", 1000, 500)
        assert isinstance(cost, Decimal)
        assert cost == Decimal("0.00045")

    def test_fr_l2_1_fake_model_is_free(self) -> None:
        assert pricing().cost_usd("fake", "fake", 10**6, 10**6) == 0

    def test_fr_l2_1_unpriced_pair_raises_key_error(self) -> None:
        with pytest.raises(KeyError):
            pricing().cost_usd("openai", "nope", 1, 1)

    def test_fr_l2_1_price_table_has_exactly_the_five_pairs(self) -> None:
        prices = pricing().PRICES
        assert prices == {
            ("openai", "gpt-4o-mini"): (Decimal("0.15"), Decimal("0.60")),
            ("openai", "gpt-4o"): (Decimal("2.50"), Decimal("10.00")),
            ("openai", "gpt-4.1-mini"): (Decimal("0.40"), Decimal("1.60")),
            ("openai", "gpt-4.1"): (Decimal("2.00"), Decimal("8.00")),
            ("fake", "fake"): (Decimal("0"), Decimal("0")),
        }

    def test_fr_l2_1_cost_is_quantized_to_8_places(self) -> None:
        # 1 input token of gpt-4o-mini is 0.15 / 1e6 = 0.00000015 USD exactly.
        assert pricing().cost_usd("openai", "gpt-4o-mini", 1, 0) == Decimal("0.00000015")
        # gpt-4.1-mini: 3 input tokens (1.2e-6) + 1 output token (1.6e-6).
        assert pricing().cost_usd("openai", "gpt-4.1-mini", 3, 1) == Decimal("0.00000280")
