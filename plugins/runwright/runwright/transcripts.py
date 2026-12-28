"""Claude Code's logs: what a session said and what each answer consumed.

Claude Code writes each session in `~/.claude/projects/<folder>/<session>.jsonl`, the folder being the path where the
session was launched, every character other than letters and digits turned into `-`; its subagents are written beside,
in `<session>/subagents/*.jsonl`. A same answer is written on several lines: we keep the last one per `message.id`.

The module only reads; an unreadable log or a malformed line are skipped.
"""

import json
import re
from pathlib import Path

ROOT = Path.home() / ".claude" / "projects"
SYNTHETIC = "<synthetic>"  # the answers made up by Claude Code itself: no call to the model


def folder_name(path: str) -> str:
    """The name of the log folder of a session launched in `path`."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def journals(root: Path, since: float) -> list[Path]:
    """The session logs (not the subagents') written since instant `since` (epoch seconds)."""
    found = []
    for path in sorted(Path(root).glob("*/*.jsonl")):
        try:
            if path.stat().st_mtime >= since:
                found.append(path)
        except OSError:
            continue
    return found


def first_prompt(path: Path) -> str | None:
    """The text of the user's first message; None as long as the session has written none."""
    for record in _records(path):
        if record.get("type") == "user":
            return _text_of(record["message"].get("content"))
    return None


def responses(path: Path) -> list[dict]:
    """The model answers of the session and its subagents, one per message, in time order."""
    found = {}
    for journal in [path, *sorted(path.with_suffix("").glob("subagents/*.jsonl"))]:
        for record in _records(journal):
            response = _response_of(record)
            if response:
                found[response["id"]] = response
    return sorted(found.values(), key=lambda response: response["at"])


def marks(path: Path, pattern: str) -> list[tuple[str, str]]:
    """Where the pattern appears in the user's messages (tool results included): (instant, first group)."""
    found = []
    for record in _records(path):
        if record.get("type") == "user":
            found += [(record.get("timestamp", ""), match.group(1))
                      for match in re.finditer(pattern, _text_of(record["message"].get("content")))]
    return found


# ---------- the details ----------

def _records(path: Path):
    try:
        with open(path, encoding="utf-8") as lines:
            for line in lines:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict) and isinstance(record.get("message"), dict):
                    yield record
    except OSError:
        return


def _response_of(record: dict) -> dict | None:
    message = record["message"]
    if record.get("type") != "assistant" or not message.get("usage") or message.get("model") in (None, SYNTHETIC):
        return None
    return {"id": message.get("id") or record.get("uuid"), "model": message["model"], "at": record.get("timestamp", ""),
            "usage": message["usage"], "speed": message["usage"].get("speed")}


def _text_of(content) -> str:
    """The text of a message content: a string, or the texts of its blocks (tool results included)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(_text_of(block.get("text", block.get("content"))) for block in content if isinstance(block, dict))
    return ""
