"""Le bloc ```toml # runwright``` d'une issue (ou d'un milestone) : les descripteurs qu'un humain lit et qu'un run relit.

    read(body) -> dict          # {} sans bloc
    write(body, data) -> str    # le corps avec le bloc remplacé, ou ajouté à la fin

Un bloc ```toml # adze``` (le nom du plugin avant 0.6.0, encore dans les issues déjà publiées) est relu, et réécrit
en ```toml # runwright```.

Valeurs permises : chaînes, entiers, booléens, listes de chaînes ou d'entiers (pas de tables).
"""

import json
import re
import tomllib

_BLOCK = re.compile(r"```toml # (?:runwright|adze)\n(.*?)```", re.DOTALL)  # `adze` : le nom d'avant 0.6.0, relu


def read(body: str) -> dict:
    """Les descripteurs du bloc ; une erreur de syntaxe est dite en anglais."""
    match = _BLOCK.search(body or "")
    if not match:
        return {}
    try:
        return tomllib.loads(match.group(1))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"unreadable ```toml # runwright block: {error}") from error


def write(body: str, data: dict) -> str:
    """Le corps avec son bloc remplacé par `data` (ajouté à la fin s'il n'y en avait pas) ; sans donnée, retiré."""
    if not data:
        return _BLOCK.sub("", body or "", count=1).rstrip() + "\n"
    block = "```toml # runwright\n" + "".join(f"{key} = {_value(value)}\n" for key, value in data.items()) + "```"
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
    raise ValueError(f"unsupported value in the runwright block: {value!r}")
