"""Le bloc ```toml # adze``` d'une issue (ou d'un milestone) : les descripteurs qu'un humain lit et qu'un run relit.

    read(body) -> dict          # {} sans bloc
    write(body, data) -> str    # le corps avec le bloc remplacé, ou ajouté à la fin

Valeurs permises : chaînes, entiers, booléens, listes de chaînes ou d'entiers (pas de tables).
"""

import json
import re
import tomllib

_BLOCK = re.compile(r"```toml # adze\n(.*?)```", re.DOTALL)


def read(body: str) -> dict:
    """Les descripteurs du bloc ; une erreur de syntaxe est dite en anglais."""
    match = _BLOCK.search(body or "")
    if not match:
        return {}
    try:
        return tomllib.loads(match.group(1))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"unreadable ```toml # adze block: {error}") from error


def write(body: str, data: dict) -> str:
    """Le corps avec son bloc remplacé par `data` (ajouté à la fin s'il n'y en avait pas)."""
    block = "```toml # adze\n" + "".join(f"{key} = {_value(value)}\n" for key, value in data.items()) + "```"
    if _BLOCK.search(body or ""):
        return _BLOCK.sub(lambda _: block, body, count=1)
    return f"{(body or '').rstrip()}\n\n{block}\n".lstrip()


def _value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, str)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    raise ValueError(f"unsupported value in the adze block: {value!r}")
