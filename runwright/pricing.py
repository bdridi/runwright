"""The price of a Claude answer at the API rate, in dollars, and its tokens per type.

The dollar is an equivalent: the director is on a subscription, whose real limit is the quota; the tokens are therefore
kept alongside. A model without a known price returns `None` (its tokens are still counted).
"""

# Source: https://platform.claude.com/docs/en/about-claude/pricing (recorded on 2026-12-23).
# Dollars per million tokens. A written cache costs 1.25 × the input for 5 min, 2 × for 1 h; a read cache, 0.05 ×
# (0.025 × for Fable 5.2, 0.1 × for Haiku 5.5).
KINDS = ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read")
PRICES = {
    "claude-fable-5-2": (8.00, 40.00, 10.000, 16.00, 0.20),
    "claude-opus-5-6": (4.00, 20.00, 5.000, 8.00, 0.20),
    "claude-opus-5-5": (4.00, 20.00, 5.000, 8.00, 0.20),
    "claude-sonnet-5-6": (2.00, 10.00, 2.500, 4.00, 0.10),
    "claude-sonnet-5-5": (2.00, 10.00, 2.500, 4.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.20, 0.01),
}
# Haiku 5.5: a request whose prompt (cache included) exceeds 100,000 tokens is billed at this rate.
LONG_PROMPT = {"claude-haiku-5-5": (100_000, (0.50, 2.50, 0.625, 1.00, 0.05))}
# Fast mode (`usage.speed == "fast"`) doubles the price of Fable 5.2 and of Opus, cache included; Sonnet and Haiku
# have no fast mode.
FAST_MULTIPLIER = {"claude-fable-5-2": 2, "claude-opus-5-6": 2, "claude-opus-5-5": 2}


def tokens_of(usage: dict) -> dict:
    """The tokens of an answer per type; a written cache without detail counts as 5 minutes."""
    detail = usage.get("cache_creation") or {}
    written = usage.get("cache_creation_input_tokens") or 0
    one_hour = detail.get("ephemeral_1h_input_tokens") or 0
    five_minutes = detail.get("ephemeral_5m_input_tokens", written - one_hour) or 0
    return {"input": usage.get("input_tokens") or 0, "output": usage.get("output_tokens") or 0,
            "cache_write_5m": five_minutes, "cache_write_1h": one_hour,
            "cache_read": usage.get("cache_read_input_tokens") or 0}


def has_price(model: str) -> bool:
    """True if the price of the model is known."""
    return model in PRICES


def dollars(model: str, tokens: dict, speed: str | None) -> float | None:
    """What the answer is worth at the API rate; None if the model has no known price."""
    prices = _prices(model, tokens)
    if prices is None:
        return None
    amount = sum(tokens[kind] * price for kind, price in zip(KINDS, prices)) / 1_000_000
    return amount * (FAST_MULTIPLIER.get(model, 1) if speed == "fast" else 1)


def _prices(model: str, tokens: dict):
    long_prompt = LONG_PROMPT.get(model)
    prompt = tokens["input"] + tokens["cache_write_5m"] + tokens["cache_write_1h"] + tokens["cache_read"]
    if long_prompt and prompt > long_prompt[0]:
        return long_prompt[1]
    return PRICES.get(model)
