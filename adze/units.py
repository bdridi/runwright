"""Les unités d'un nœud (une par worker : par repo pour `for_each`, par branche pour `parallel`) et leur combinaison."""

from adze import interactive
from adze.messages import SUCCESS

RELAY = ":relay"  # suffixe de la clé d'unité du worker qui répond à la question d'un autre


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


def of_message(units: list[dict], message) -> dict | None:
    """L'unité d'un message : par la clé `unit` de son corps, sinon par son expéditeur, sinon l'unique démarrée."""
    if key := message.body.get("unit"):
        return next((u for u in units if key in (u["key"], u["key"] + RELAY)), None)
    for unit in units:
        if message.sender in (unit["worker"], (unit["relay"] or {}).get("worker")):
            return unit
    started = [u for u in units if u["worker"] and u["result"] is None]
    return started[0] if len(started) == 1 else None


def from_relay(unit: dict, message) -> bool:
    """Le message vient-il du worker qui relaie (et non du demandeur) ?"""
    if message.body.get("unit"):
        return message.body["unit"] == unit["key"] + RELAY
    return bool(unit["relay"]) and message.sender == unit["relay"]["worker"]


def pending_workers(waiting: dict | None) -> list[dict]:
    """Les unités qu'un worker joue encore (ni relayées, ni confiées à la session : celle-ci n'a pas de silence à surveiller)."""
    units = (waiting or {}).get("units", [])
    return [u for u in units if u["worker"] and u["result"] is None and not u["relay"]
            and not interactive.in_session(u["worker"])]
