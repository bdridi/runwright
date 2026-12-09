"""Le format des issues que le shaping publie (ADR 0005) : leur ordre, leur corps et leur valeur de file.

Logique pure : `publish_issues` et le shape light d'une session cloud écrivent ainsi la même issue.
"""

from runwright import issue_block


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
