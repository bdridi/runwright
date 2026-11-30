"""La livraison d'une escalade : un envoi qui échoue ne tue pas le run, il reste à relivrer (architecture §4, §6)."""

from adze import routing
from adze.messages import Escalation

DELIVERY_FIELDS = ("to", "undelivered", "error", "resent")


def send(orchestrator, owner: str, body: dict, sender: str) -> dict:
    """Envoie l'escalade au propriétaire ; rend les champs à journaliser (`undelivered`, `error`) si l'envoi échoue."""
    try:
        orchestrator.send(owner, "escalation", body, sender)
    except Exception as error:
        return {"undelivered": True, "error": str(error)}
    return {}


def pending(store, run_id: str) -> dict | None:
    """Les données de la dernière escalade du run si elle n'a pas été livrée depuis, sinon None."""
    events = [e for e in store.events(run_id) if e["kind"] in ("escalation", "escalation_delivered")]
    last = events[-1] if events else None
    if last and last["kind"] == "escalation" and last["data"].get("undelivered"):
        return last["data"]
    return None


def redeliver(ports, run_id: str) -> list[str]:
    """Renvoie l'escalade non livrée du run dès que l'envoi passe, une fois ; rend ce qui a été fait."""
    data = pending(ports.store, run_id)
    if data is None:
        return []
    body = {key: value for key, value in data.items() if key not in DELIVERY_FIELDS}
    try:
        ports.orchestrator.send(data["to"], "escalation", body, f"run:{run_id}")
    except Exception:
        return []  # toujours injoignable : le prochain tour réessaie
    ports.store.append(run_id, "escalation_delivered", body.get("node"), {"to": data["to"]})
    return [f"delivered the escalation of run:{run_id} to {data['to']}"]


def requeue(ports, state) -> None:
    """Remet l'escalade d'un run repris à livrer : la dernière du journal (ou une neuve), puis tente de la livrer."""
    previous = ports.store.events(state.id, "escalation")
    data = previous[-1]["data"] if previous else _crash_escalation(ports, state)
    ports.store.append(state.id, "escalation", state.node, {**data, "undelivered": True, "resent": True})
    redeliver(ports, state.id)


def _crash_escalation(ports, state) -> dict:
    """L'escalade d'un run mort avant d'avoir pu la journaliser."""
    cause = (state.waiting or {}).get("escalation", {}).get("cause", "unknown")
    item = f"{state.project}#{state.issue}" if state.issue is not None else f"run:{state.id}"
    body = Escalation(item, state.id, state.node, cause, "the run crashed while escalating; resumed").body()
    owner = routing.owner_of(ports.store, ports.code_host, state.project, state.issue)
    return {**body, "to": owner}
