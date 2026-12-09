"""Le format des issues que le shaping publie (ADR 0005) : leurs drafts, leur ordre, leur corps et leur valeur de file.

Logique pure : `publish_issues` et le shape light d'une session cloud écrivent ainsi la même issue.
"""

import json
import re

from runwright import issue_block
from runwright.config import field_names, queue_settings

# la fin du bloc est en début de ligne : un ``` dans une chaîne JSON, qui tient sur sa ligne, ne le ferme pas
_BLOCK = re.compile(r"^```json # runwright-drafts[ \t]*\r?\n(.*?)^```", re.DOTALL | re.MULTILINE)
NO_BLOCK = "no runwright-drafts block"


def read(text: str) -> list[dict]:
    """Les drafts d'un JSON (`{"drafts": [...]}` ou la liste) ou du bloc d'une description de pull request."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = _read_block(text)
    found = data.get("drafts") if isinstance(data, dict) else data
    if not isinstance(found, list):
        raise ValueError(NO_BLOCK)
    return found


def issues(drafts: list[dict], config: dict | None, repo: str) -> list[dict]:
    """Les issues à créer, dépendances d'abord ; sans config de projet, ni type, ni milestone, ni champ."""
    base = spec_base(repo)
    return [_issue(draft, config, base) for draft in in_dependency_order(drafts)]


def spec_base(repo: str) -> str:
    """Là où une issue du repo `owner/name` lit sa spec."""
    return f"https://github.com/{repo}/blob/main"


def in_dependency_order(drafts: list[dict]) -> list[dict]:
    """Tri topologique : un draft passe après les drafts dont il dépend (les numéros n'imposent rien)."""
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
    """Le corps du draft, avec le lien vers sa spec et le bloc `toml # runwright` de ses repos s'il en porte."""
    text = draft.get("body", "")
    if draft.get("spec"):
        text = f"{text}\n\nSpec: {spec_base}/{draft['spec']}".strip()
    return issue_block.write(text, {"repos": draft["repos"]}) if draft.get("repos") else text


def published_state(queue: dict) -> str:
    """La valeur de file des issues publiées : `publish_as` (`proposed` ou `ready`) donne la clé, sinon la valeur telle quelle."""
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
    """Les champs d'issue à poser : le statut est `proposed`, jamais `publish_as` (le director valide)."""
    names = field_names(config)
    size = {"field": names["size"], "value": draft["size"]} if draft.get("size") else None
    return {"status": {"field": names["status"], "value": queue_settings(config)["proposed"]}, "size": size}
