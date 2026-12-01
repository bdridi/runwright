"""Le fait `run.done` : un run qui finit le dit à son propriétaire (architecture §4 « Du shaping au building »)."""

from adze import routing


def announce(ports, state, sender: str) -> None:
    """Envoie `run.done` au propriétaire ; un envoi qui échoue est journalisé (`run_done_undelivered`) et ne change pas l'issue du run."""
    try:
        owner = routing.owner_of(ports.store, ports.code_host, state.project, state.issue)
        body = {"fact": "run.done", "subject": f"run:{state.id}", "detail": _detail(state)}
        ports.orchestrator.send(owner, "fact", body, sender)
    except Exception as error:
        ports.store.append(state.id, "run_done_undelivered", state.node, {"undelivered": True, "error": str(error)})


def _detail(state) -> dict:
    return {"run": state.id, "workflow": state.workflow, "family": state.family, "status": state.status,
            "project": state.project, "issue": state.issue, "published": dict(state.context.get("published") or {})}
