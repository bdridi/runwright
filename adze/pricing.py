"""Le prix d'une réponse de Claude au tarif de l'API, en dollars, et ses tokens par type.

Le dollar est un équivalent : le director est sur un abonnement, dont la vraie limite est le quota ; les tokens sont donc
gardés à côté. Un modèle sans prix connu rend `None` (ses tokens restent comptés).
"""

# Source : https://platform.claude.com/docs/en/about-claude/pricing (relevée le 2026-11-23, reprise de la V1).
# Dollars par million de tokens. Le cache écrit coûte 1,25 × l'entrée pour 5 min, 2 × pour 1 h ; le cache lu, 0,05 ×.
KINDS = ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read")
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 5.000, 8.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 2.500, 4.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.20, 0.01),
}
# Haiku 5.5 : une requête dont le prompt (cache compris) dépasse 100 000 tokens est facturée à ce tarif.
LONG_PROMPT = {"claude-haiku-5-5": (100_000, (0.50, 2.50, 0.625, 1.00, 0.05))}
# Le mode rapide (`usage.speed == "fast"`) double le prix d'Opus 5.5.
FAST_MULTIPLIER = {"claude-opus-5-5": 2}


def tokens_of(usage: dict) -> dict:
    """Les tokens d'une réponse par type ; un cache écrit sans détail compte en 5 minutes."""
    detail = usage.get("cache_creation") or {}
    written = usage.get("cache_creation_input_tokens") or 0
    one_hour = detail.get("ephemeral_1h_input_tokens") or 0
    five_minutes = detail.get("ephemeral_5m_input_tokens", written - one_hour) or 0
    return {"input": usage.get("input_tokens") or 0, "output": usage.get("output_tokens") or 0,
            "cache_write_5m": five_minutes, "cache_write_1h": one_hour,
            "cache_read": usage.get("cache_read_input_tokens") or 0}


def dollars(model: str, tokens: dict, speed: str | None) -> float | None:
    """Ce que vaut la réponse au tarif de l'API ; None si le modèle n'a pas de prix connu."""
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
