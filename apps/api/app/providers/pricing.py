"""Provider price table (FR-L2). Stdlib only: app.core.settings imports it."""

from decimal import Decimal

# (provider, model) -> USD per 1M input tokens, per 1M output tokens (OpenAI list prices).
PRICES: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("openai", "gpt-4o-mini"): (Decimal("0.15"), Decimal("0.60")),
    ("openai", "gpt-4o"): (Decimal("2.50"), Decimal("10.00")),
    ("openai", "gpt-4.1-mini"): (Decimal("0.40"), Decimal("1.60")),
    ("openai", "gpt-4.1"): (Decimal("2.00"), Decimal("8.00")),
    ("fake", "fake"): (Decimal("0"), Decimal("0")),
}

# Image models apart, so an image model never passes as a text model: USD per 1M input text
# tokens, per 1M output image tokens.
IMAGE_PRICES: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("openai", "gpt-image-1"): (Decimal("5.00"), Decimal("40.00")),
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
