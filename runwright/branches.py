"""Le préfixe d'une branche : la table `[branches]`, un préfixe par type d'issue, `"*"` pour les autres.

    prefix(config, issue_type) -> str
    errors(config) -> list[str]
"""

import re

from runwright import config as configs

SHAPING_PREFIX = "shape"  # une branche de shaping porte des specs, pas le travail de l'issue : la table n'y change rien
FALLBACK_KEY = "*"
FALLBACK_PREFIX = "chore"  # une config sans `[branches]` : celle du plugin le dit toujours
COMPONENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")  # ce qu'il y a entre deux `/`


class InvalidPrefix(ValueError):
    """Un préfixe dont git ne ferait pas une branche ; le message est en anglais."""


def prefix(config: dict, issue_type: str | None) -> str:
    """Le préfixe du type d'issue, sinon celui de `"*"` ; lève `InvalidPrefix` s'il n'est pas valide."""
    table = _table(config)
    key = issue_type if issue_type in table else FALLBACK_KEY
    if not _is_valid(table[key]):
        raise InvalidPrefix(_refusal(config, key, table[key]))
    return table[key]


def errors(config: dict) -> list[str]:
    """Le refus de chaque préfixe invalide de la table."""
    return [_refusal(config, key, value) for key, value in _table(config).items() if not _is_valid(value)]


# ---------- détails ----------

def _table(config: dict) -> dict:
    return {FALLBACK_KEY: FALLBACK_PREFIX, **(config.get("branches") or {})}


def _is_valid(value) -> bool:
    if not isinstance(value, str) or ".." in value or value.startswith("-") or value.endswith("."):
        return False
    return all(COMPONENT.fullmatch(part) and not part.endswith(".lock") for part in value.split("/"))


def _refusal(config: dict, key: str, value) -> str:
    layer = _layer_of(config, key, value)
    return (f'invalid branch prefix "{value}" for branches.{key}' + (f" ({layer})" if layer else "")
            + ": use letters, digits, '.', '_', '-' or an inner '/'")


def _layer_of(config: dict, key: str, value) -> str | None:
    """La couche la plus forte qui donne cette valeur ; None quand aucun fichier ne la donne (ordres d'une mission)."""
    holders = [name for name, values in configs.layers(config.get("project_dir"))
               if (values.get("branches") or {}).get(key) == value]
    return holders[-1] if holders else None
