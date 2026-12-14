"""The format of the issues shaping publishes (ADR 0005): their drafts, their order, their body and their queue value.

Pure logic: `publish_issues` and the shape light of a cloud session write the same issue this way.
"""

import json
import re

from runwright import issue_block
from runwright.config import field_names, queue_settings

# the end of the block is at the start of a line: a ``` in a JSON string, which holds on its line, does not close it
_BLOCK = re.compile(r"^```json # runwright-drafts[ \t]*\r?\n(.*?)^```", re.DOTALL | re.MULTILINE)
NO_BLOCK = "no runwright-drafts block"


def read(text: str) -> list[dict]:
    """The drafts of a JSON (`{"drafts": [...]}` or the list) or of the block of a pull request description."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = _read_block(text)
    found = data.get("drafts") if isinstance(data, dict) else data
    if not isinstance(found, list):
        raise ValueError(NO_BLOCK)
    return found


def issues(drafts: list[dict], config: dict | None, repo: str) -> list[dict]:
    """The issues to create, dependencies first; without a project config, no type, no milestone, no field."""
    base = spec_base(repo)
    return [_issue(draft, config, base) for draft in in_dependency_order(drafts)]


def spec_base(repo: str) -> str:
    """Where an issue of the repo `owner/name` reads its spec."""
    return f"https://github.com/{repo}/blob/main"


def in_dependency_order(drafts: list[dict]) -> list[dict]:
    """Topological sort: a draft goes after the drafts it depends on (the numbers impose nothing)."""
    keys = {d["key"] for d in drafts}
    ordered, placed = [], set()
    pending = list(drafts)
    while pending:
        ready = [d for d in pending if all(b not in keys or b in placed for b in d.get("blocked_by") or [])]
        if not ready:
            raise ValueError("circular dependency between drafts: " + ", ".join(d["key"] for d in pending))
        for draft in ready:
            ordered.append(draft)
            placed.add(draft["key"])
            pending.remove(draft)
    return ordered


def body(draft: dict, spec_base: str) -> str:
    """The draft's body, with the link to its spec and the `toml # runwright` block of its repos if it holds any."""
    text = draft.get("body", "")
    if draft.get("spec"):
        text = f"{text}\n\nSpec: {spec_base}/{draft['spec']}".strip()
    return issue_block.write(text, {"repos": draft["repos"]}) if draft.get("repos") else text


def answered(draft: dict, fallback: int | None) -> list[int]:
    """The issues a draft answers: its `answers`, else the issue the run is on (none for a run without one)."""
    if "answers" not in draft:
        return [] if fallback is None else [fallback]
    found = draft["answers"]
    valid = isinstance(found, list) and all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in found)
    if not valid:
        raise ValueError(f"draft {draft.get('key')}: answers must list issue numbers, got {found!r}")
    return found


def published_state(queue: dict) -> str:
    """The queue value of the published issues: `publish_as` (`proposed` or `ready`) gives the key, else the value as
    it is."""
    return queue.get(queue["publish_as"], queue["publish_as"])


def _read_block(text: str):
    match = _BLOCK.search(text)
    if not match:
        raise ValueError(NO_BLOCK)
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError as error:
        raise ValueError(f"unreadable runwright-drafts block: {error}") from error


def _issue(draft: dict, config: dict | None, base: str) -> dict:
    plain = {"key": draft["key"], "title": draft["title"], "body": body(draft, base),
             "blocked_by": list(draft.get("blocked_by") or [])}
    if config is None:
        return {**plain, "type": None, "milestone": None, "status": None, "size": None}
    return {**plain, "type": draft.get("type"), "milestone": draft.get("milestone"), **_fields(draft, config)}


def _fields(draft: dict, config: dict) -> dict:
    """The issue fields to set: the status is `proposed`, never `publish_as` (the director validates)."""
    names = field_names(config)
    size = {"field": names["size"], "value": draft["size"]} if draft.get("size") else None
    return {"status": {"field": names["status"], "value": queue_settings(config)["proposed"]}, "size": size}
