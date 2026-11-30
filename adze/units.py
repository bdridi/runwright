"""Les unités d'un nœud (une par worker : par repo pour `for_each`, par branche pour `parallel`) et leur combinaison."""

from adze.messages import SUCCESS


def comes_from(message, key: str, worker: str) -> bool:
    return message.body.get("unit") == key or (not message.body.get("unit") and message.sender == worker)


def new_unit(node: str, repo: dict | None, key: str) -> dict:
    return {"key": key, "node": node, "repo": repo, "result": None, "worker": None, "relay": None, "rounds": 0,
            "nudges": 0, "active_at": 0}


def combine(node, units: list[dict], sequential: bool) -> str | None:
    """Le résultat du nœud, ou None s'il reste des unités à attendre."""
    done = [u["result"] for u in units if u["result"] is not None]
    failed = [r for r in done if r not in SUCCESS]
    if len(done) < len(units) and not (sequential and failed):
        return None
    if failed:
        return failed[0]
    return done[0] if node.kind != "parallel" and len(set(done)) == 1 else "ok"  # `for_each` garde le résultat commun
