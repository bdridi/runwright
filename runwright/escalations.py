"""The escalation of a run: its delivery to the owner, and its redelivery when the send failed (architecture §4, §6)."""

from functools import partial

from runwright import routing
from runwright.messages import Escalation

DELIVERY_FIELDS = ("to", "undelivered", "error", "resent")


def owner(ports, state) -> str:
    """Who gets the run's escalations: the captain of its mission (of the issue, or of the shaping), else the
    first-mate."""
    return routing.owner_of(ports.store, ports.code_host, state.project, state.issue, state.mission)


def escalate(ports, state, cause: str, context: str, sender: str) -> None:
    """Send the escalation to the owner and journal it; without a readable owner or send, the monitor redelivers."""
    body = _body(state, cause, context)
    delivery = routing.deliver(ports.orchestrator, partial(owner, ports, state), "escalation", body, sender)
    ports.store.append(state.id, "escalation", state.node, {**body, **delivery})


def redeliver(ports, run_id: str) -> list[str]:
    """Send again the run's undelivered escalation as soon as the send goes through, once; return what was done."""
    events = [e for e in ports.store.events(run_id) if e["kind"] in ("escalation", "escalation_delivered")]
    if not events or events[-1]["kind"] != "escalation" or not events[-1]["data"].get("undelivered"):
        return []
    data = events[-1]["data"]
    body = {key: value for key, value in data.items() if key not in DELIVERY_FIELDS}
    address = partial(routing.address_of_saved_run, ports.store, ports.code_host, run_id, data.get("to"))
    delivery = routing.deliver(ports.orchestrator, address, "escalation", body, f"run:{run_id}")
    if "undelivered" in delivery:
        return []  # still unreachable: the next round tries again
    ports.store.append(run_id, "escalation_delivered", body.get("node"), delivery)
    return [f"delivered the escalation of run:{run_id} to {delivery['to']}"]


def requeue(ports, state) -> None:
    """Put the escalation of a resumed run back for delivery: the last of the journal (or a new one), then try to
    deliver it."""
    previous = ports.store.events(state.id, "escalation")
    cause = (state.waiting or {}).get("escalation", {}).get("cause", "unknown")
    data = previous[-1]["data"] if previous else _body(state, cause, "the run crashed while escalating; resumed")
    ports.store.append(state.id, "escalation", state.node, {**data, "undelivered": True, "resent": True})
    redeliver(ports, state.id)


def _body(state, cause: str, context: str) -> dict:
    item = f"{state.project}#{state.issue}" if state.issue is not None else f"run:{state.id}"
    return Escalation(item, state.id, state.node, cause, context, {"passes": state.passes.get(state.node, 1)}).body()
