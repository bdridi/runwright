"""Le préfixe d'une branche : la table `[branches]`, un préfixe par type d'issue, `"*"` pour les autres."""

FALLBACK_KEY = "*"
FALLBACK_PREFIX = "chore"  # une config sans `[branches]` : celle du plugin le dit toujours


def prefix(config: dict, issue_type: str | None) -> str:
    """Le préfixe du type d'issue, sinon celui de `"*"`."""
    table = {FALLBACK_KEY: FALLBACK_PREFIX, **(config.get("branches") or {})}
    return table[issue_type if issue_type in table else FALLBACK_KEY]
