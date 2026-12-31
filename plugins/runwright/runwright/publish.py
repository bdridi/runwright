"""Publish an interactive shaping: push, specs PR, merge, `proposed` issues, cleanup, without an engine.

The steps are the existing actions, journaled as a run would (the dashboard displays them) and noted by
`action_done`: rerunning after an error resumes where it stopped, without pushing or reopening the PR again.
"""

from dataclasses import asdict

from runwright import scope, trust as trusting
from runwright.actions import plain_registry
from runwright.engine import ActionContext, RunState

STEPS = ("push", "open_pull_request", "merge", "publish_issues", "cleanup")
REASON_TAIL = 600


class PublishError(Exception):
    """A publication that stops; the message is in English and says what to do."""


def publish(ports, config: dict, run_id: str, drafts: list[dict], publish_as: str | None = None,
            trust: str | None = None, director_present: bool = False) -> dict:
    """Play the steps on the run's state, return `published` (key -> issue number); failure: the run is `failed`,
    rerunnable.

    `trust` is the level of every issue, a draft's own `trust` replacing it; without the director, a level looser than
    the project's default publishes nothing."""
    state = _load_publishable(ports, run_id)
    batch_level = trust or state.context.get("publish_trust")  # a replay keeps the level first given
    levelled = [{**draft, "trust": draft.get("trust") or batch_level} if batch_level else draft for draft in drafts]
    _check_levels(config, run_id, levelled, batch_level, director_present)
    state.context["drafts"] = levelled
    if batch_level:
        state.context["publish_trust"] = batch_level
    if publish_as:
        state.context["publish_as"] = publish_as  # read by `publish_issues`: `ready` or `proposed`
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
    if state.trust != trusting.INTERACTIVE:
        raise PublishError(f"run {run_id} is not an interactive shaping: only `runwright workspace` runs are published here")
    if state.context.get("abandoned"):
        raise PublishError(f"run {run_id} was abandoned: open a new shaping with runwright workspace")
    if state.status not in ("running", "failed"):
        raise PublishError(f"run {run_id} is already {state.status}")
    return state


def _check_levels(config: dict, run_id: str, drafts: list[dict], batch_level: str | None,
                  director_present: bool) -> None:
    """Refuse the whole batch on its first level refused, the run's state untouched."""
    for draft in drafts:
        if draft.get("trust"):
            _check_level(config, run_id, draft["trust"], f"draft {draft.get('key')!r}", director_present)
    if batch_level:  # it may be replaced on every draft, it must still be a level that could be asked for
        _check_level(config, run_id, batch_level, "--trust", director_present)


def _check_level(config: dict, run_id: str, level: str, asked_by: str, director_present: bool) -> None:
    try:
        trusting.known_level(config, level)
    except trusting.TrustError as error:
        raise PublishError(f"nothing published, {asked_by}: {error}") from error
    if director_present:
        return
    try:
        trusting.not_looser_than_default(config, level)
    except trusting.TrustError as error:
        raise PublishError(f"nothing published, {asked_by}: {error}. The director can also run "
                           f"`runwright publish {run_id}` with this level from their own session") from error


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
    except Exception as error:  # an action that crashes stops the publication, it does not lose it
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
