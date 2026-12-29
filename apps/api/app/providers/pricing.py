"""Provider price table (FR-L2). Stdlib only: app.core.settings imports it."""

from decimal import Decimal

# (provider, model) -> USD per 1M input tokens, per 1M output tokens (list prices).
PRICES: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("openai", "gpt-6-luna"): (Decimal("0.10"), Decimal("0.50")),
    ("openai", "gpt-6.1-terra"): (Decimal("1.00"), Decimal("5.00")),
    # For prompts up to 100K tokens; the longest one here, a crawled site, has about 15K.
    ("anthropic", "claude-haiku-5-5"): (Decimal("0.10"), Decimal("0.50")),
    ("anthropic", "claude-sonnet-5-6"): (Decimal("2.00"), Decimal("10.00")),
    ("anthropic", "claude-opus-5-6"): (Decimal("4.00"), Decimal("20.00")),
    ("fake", "fake"): (Decimal("0"), Decimal("0")),
}

# Image models apart, so an image model never passes as a text model: USD per 1M input text
# tokens, per 1M output image tokens.
IMAGE_PRICES: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("openai", "gpt-image-2.6-flare"): (Decimal("5.00"), Decimal("30.00")),
    # Sold per image ($0.03 and $0.08), and counted as one output token each.
    ("stability", "stable-image-core"): (Decimal("0"), Decimal("30000")),
    ("stability", "stable-image-ultra"): (Decimal("0"), Decimal("80000")),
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
