"""Provider price table (FR-L2). Stdlib only: app.core.settings imports it."""

from decimal import Decimal

# (provider, model) -> USD per 1M input tokens, per 1M output tokens (OpenAI list prices).
PRICES: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("openai", "gpt-6-luna"): (Decimal("0.10"), Decimal("0.50")),
    ("openai", "gpt-6.1-terra"): (Decimal("1.00"), Decimal("5.00")),
    ("fake", "fake"): (Decimal("0"), Decimal("0")),
}

# Image models apart, so an image model never passes as a text model: USD per 1M input text
# tokens, per 1M output image tokens.
IMAGE_PRICES: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("openai", "gpt-image-2.6-flare"): (Decimal("5.00"), Decimal("30.00")),
    ("fake", "fake"): (Decimal("0"), Decimal("0")),
}


def cost_usd(
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    *,
    prices: dict[tuple[str, str], tuple[Decimal, Decimal]] = PRICES,
) -> Decimal:
    """Raises KeyError for an unpriced pair."""
    per_input, per_output = prices[(provider, model)]
    cost = (per_input * input_tokens + per_output * output_tokens) / 1_000_000
    return cost.quantize(Decimal("0.00000001"))
