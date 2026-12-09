"""The `run.done` fact: a run that ends tells its owner (architecture §4 "From shaping to building")."""

from functools import partial

from runwright import routing


def announce(ports, state, sender: str) -> bool:
    """Send `run.done` to the owner and say whether it left; failed, it is journaled (`run_done_undelivered`) with its
    message, which the monitor redelivers. The run's outcome does not depend on it."""
    body = {"fact": "run.done", "subject": f"run:{state.id}", "detail": _detail(state)}
    address = partial(routing.owner_of, ports.store, ports.code_host, state.project, state.issue, state.mission)
    delivery = routing.deliver(ports.orchestrator, address, "fact", body, sender)
    if "undelivered" in delivery:
        ports.store.append(state.id, "run_done_undelivered", state.node, {**delivery, "body": body})
    return "undelivered" not in delivery


def _detail(state) -> dict:
    return {"run": state.id, "workflow": state.workflow, "family": state.family, "status": state.status,
            "project": state.project, "issue": state.issue, "published": dict(state.context.get("published") or {})}
