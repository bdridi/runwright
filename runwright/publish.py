"""Publier un shaping interactif : push, PR des specs, merge, issues `proposed`, nettoyage, sans moteur.

Les étapes sont les actions existantes, journalisées comme le ferait un run (le dashboard les affiche) et notées
par `action_done` : relancer après une erreur reprend où l'on s'était arrêté, sans repousser ni rouvrir la PR.
"""

from dataclasses import asdict

from runwright import scope
from runwright.actions import plain_registry
from runwright.engine import ActionContext, RunState

STEPS = ("push", "open_pull_request", "merge", "publish_issues", "cleanup")
REASON_TAIL = 600


class PublishError(Exception):
    """Une publication qui s'arrête ; le message est en anglais et dit quoi faire."""


def publish(ports, config: dict, run_id: str, drafts: list[dict], publish_as: str | None = None) -> dict:
    """Joue les étapes sur l'état du run, rend `published` (clé -> numéro d'issue) ; échec : le run est `failed`, relançable."""
    state = _load_publishable(ports, run_id)
    state.context["drafts"] = drafts
    if publish_as:
        state.context["publish_as"] = publish_as  # lu par `publish_issues` : `ready` ou `proposed`
    _set_status(ports, state, "running")
    try:
        for step in STEPS:
            _play(ports, config, state, step)
    except PublishError as error:
        _finish(ports, state, "failed", error=str(error))
        raise
    _finish(ports, state, "done")
    return state.context.get("published", {})


def _load_publishable(ports, run_id: str) -> RunState:
    saved = ports.store.load_run(run_id)
    if saved is None:
        raise PublishError(f"unknown run {run_id!r}")
    state = RunState(**saved)
    if state.trust != "interactive":
        raise PublishError(f"run {run_id} is not an interactive shaping: only `runwright workspace` runs are published here")
    if state.context.get("abandoned"):
        raise PublishError(f"run {run_id} was abandoned: open a new shaping with runwright workspace")
    if state.status not in ("running", "failed"):
        raise PublishError(f"run {run_id} is already {state.status}")
    return state


def _play(ports, config: dict, state: RunState, step: str) -> None:
    key = f"{state.id}:{step}:1"
    if ports.store.action_done(key):
        return
    state.node = step
    ports.store.append(state.id, "node_started", step, {"passage": 1})
    result, data = _run_action(ports, config, state, step)
    ports.store.append(state.id, "action_result", step, {"action": step, "result": result})
    if result == "ok":
        ports.store.append(state.id, "action_done", step, {"key": key, "result": result, "data": data})
    ports.store.append(state.id, "node_result", step, {"result": result})
    if result != "ok":
        raise PublishError(_refusal(step, result, data, state))
    ports.store.save_run(asdict(state))


def _run_action(ports, config: dict, state: RunState, step: str) -> tuple[str, dict]:
    repos = scope.repos_for_run(config["repos"], state.context)
    context = ActionContext(state, ports, config, scope.home_repo(repos))
    try:
        outcome = plain_registry(config)[step](context)
    except Exception as error:  # une action qui plante arrête la publication, elle ne la perd pas
        return "error", {"reason": str(error)}
    return outcome.result, outcome.data


def _refusal(step: str, result: str, data: dict, state: RunState) -> str:
    if result == "conflict":
        return (f"{step} hit a conflict with the default branch: merge the default branch into the branch "
                f"in the worktree and resolve it, then run `runwright publish {state.id}` again")
    reason = data.get("reason") or (data.get("output") or "").strip()[-REASON_TAIL:] or "no detail"
    return f"{step} failed ({result}): {reason}. Fix it, then run `runwright publish {state.id}` again"


def _set_status(ports, state: RunState, status: str) -> None:
    state.status = status
    ports.store.save_run(asdict(state))


def _finish(ports, state: RunState, status: str, **detail) -> None:
    _set_status(ports, state, status)
    ports.store.append(state.id, "run_finished", state.node, {"status": status, **detail})
