"""The ```toml # runwright``` block of an issue (or a milestone): the descriptors a human reads and a run reads back.

    read(body) -> dict          # {} without a block
    write(body, data) -> str    # the body with the block replaced, or added at the end

A ```toml # adze``` block is read too, and rewritten as ```toml # runwright```.

Allowed values: strings, integers, booleans, lists of strings or integers (no tables).
"""

import json
import re
import tomllib

_BLOCK = re.compile(r"```toml # (?:runwright|adze)\n(.*?)```", re.DOTALL)  # also accepts the adze tag


def read(body: str) -> dict:
    """The descriptors of the block; a syntax error is said in English."""
    match = _BLOCK.search(body or "")
    if not match:
        return {}
    try:
        return tomllib.loads(match.group(1))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"unreadable ```toml # runwright block: {error}") from error


def write(body: str, data: dict) -> str:
    """The body with its block replaced by `data` (added at the end if there was none); without data, removed."""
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
