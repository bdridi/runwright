"""A branch's prefix: the `[branches]` table, one prefix per issue type, `"*"` for the others.

    prefix(config, issue_type) -> str
    errors(config) -> list[str]
"""

import re

from runwright import config as configs

SHAPING_PREFIX = "shape"  # a shaping branch holds specs, not the work of the issue: the table changes nothing there
FALLBACK_KEY = "*"
FALLBACK_PREFIX = "chore"  # a config without `[branches]`: the plugin's always gives it
COMPONENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")  # what lies between two `/`


class InvalidPrefix(ValueError):
    """A prefix git would not make a branch of; the message is in English."""


def prefix(config: dict, issue_type: str | None) -> str:
    """The prefix of the issue type, else that of `"*"`; raises `InvalidPrefix` if it is not valid."""
    table = _table(config)
    key = issue_type if issue_type in table else FALLBACK_KEY
    if not _is_valid(table[key]):
        raise InvalidPrefix(_refusal(config, key, table[key]))
    return table[key]


def errors(config: dict) -> list[str]:
    """The refusal of each invalid prefix of the table."""
    return [_refusal(config, key, value) for key, value in _table(config).items() if not _is_valid(value)]


# ---------- details ----------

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
    """The strongest layer that gives this value; None when no file gives it (orders of a mission)."""
    holders = [name for name, values in configs.layers(config.get("project_dir"))
               if (values.get("branches") or {}).get(key) == value]
    return holders[-1] if holders else None
