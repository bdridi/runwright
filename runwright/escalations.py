"""L'escalade d'un run : son envoi au propriétaire, et sa relivraison quand l'envoi a échoué (architecture §4, §6)."""

from runwright import routing
from runwright.messages import Escalation

DELIVERY_FIELDS = ("to", "undelivered", "error", "resent")


def owner(ports, state) -> str:
    """À qui vont les escalades du run : le captain de sa mission (de l'issue, ou du shaping), sinon le first-mate."""
    return routing.owner_of(ports.store, ports.code_host, state.project, state.issue, state.mission)


def escalate(ports, state, cause: str, context: str, sender: str) -> None:
    """Envoie l'escalade au propriétaire et la journalise ; un envoi qui échoue reste à relivrer par le monitor."""
    body, to = _body(state, cause, context), owner(ports, state)
    failure = _send(ports.orchestrator, to, body, sender)
    ports.store.append(state.id, "escalation", state.node, {**body, "to": to, **failure})


def redeliver(ports, run_id: str) -> list[str]:
    """Renvoie l'escalade non livrée du run dès que l'envoi passe, une fois ; rend ce qui a été fait."""
    events = [e for e in ports.store.events(run_id) if e["kind"] in ("escalation", "escalation_delivered")]
    if not events or events[-1]["kind"] != "escalation" or not events[-1]["data"].get("undelivered"):
        return []
    data = events[-1]["data"]
    body = {key: value for key, value in data.items() if key not in DELIVERY_FIELDS}
    if _send(ports.orchestrator, data["to"], body, f"run:{run_id}"):
        return []  # toujours injoignable : le prochain tour réessaie
    ports.store.append(run_id, "escalation_delivered", body.get("node"), {"to": data["to"]})
    return [f"delivered the escalation of run:{run_id} to {data['to']}"]


def requeue(ports, state) -> None:
    """Remet l'escalade d'un run repris à livrer : la dernière du journal (ou une neuve), puis tente de la livrer."""
    previous = ports.store.events(state.id, "escalation")
    cause = (state.waiting or {}).get("escalation", {}).get("cause", "unknown")
    data = previous[-1]["data"] if previous else {**_body(state, cause, "the run crashed while escalating; resumed"),
                                                  "to": owner(ports, state)}
    ports.store.append(state.id, "escalation", state.node, {**data, "undelivered": True, "resent": True})
    redeliver(ports, state.id)


def _body(state, cause: str, context: str) -> dict:
    item = f"{state.project}#{state.issue}" if state.issue is not None else f"run:{state.id}"
    return Escalation(item, state.id, state.node, cause, context, {"passes": state.passes.get(state.node, 1)}).body()


def _send(orchestrator, to: str, body: dict, sender: str) -> dict:
    """Les champs à journaliser si l'envoi échoue (un envoi raté ne tue pas le run), sinon rien."""
    try:
        orchestrator.send(to, "escalation", body, sender)
    except Exception as error:
        return {"undelivered": True, "error": str(error)}
    return {}
