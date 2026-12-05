"""Le fait `run.done` : un run qui finit le dit à son propriétaire (architecture §4 « Du shaping au building »)."""

from functools import partial

from runwright import routing


def announce(ports, state, sender: str) -> bool:
    """Envoie `run.done` au propriétaire et dit s'il est parti ; raté, il est journalisé (`run_done_undelivered`) avec
    son message, que le monitor relivre. L'issue du run n'en dépend pas."""
    body = {"fact": "run.done", "subject": f"run:{state.id}", "detail": _detail(state)}
    address = partial(routing.owner_of, ports.store, ports.code_host, state.project, state.issue, state.mission)
    delivery = routing.deliver(ports.orchestrator, address, "fact", body, sender)
    if "undelivered" in delivery:
        ports.store.append(state.id, "run_done_undelivered", state.node, {**delivery, "body": body})
    return "undelivered" not in delivery


def _detail(state) -> dict:
    return {"run": state.id, "workflow": state.workflow, "family": state.family, "status": state.status,
            "project": state.project, "issue": state.issue, "published": dict(state.context.get("published") or {})}
