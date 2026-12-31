"""The workspace of an interactive shaping: a branch, its worktree, a run recorded in the database, without an engine.

The director's session frames live in this worktree; `runwright publish` (runwright/publish.py) then publishes it.
"""

import secrets
from dataclasses import asdict

from runwright import actions, instructions, scope, specs, trust as trusting
from runwright.engine import ActionContext, RunState

WORKFLOW = "shape"
MODE = trusting.INTERACTIVE
OWNER = "director"
NODE = "workspace"


class WorkspaceError(Exception):
    """A workspace that cannot open; the message is in English."""


def is_interactive(run: dict) -> bool:
    """The director's session, recorded like a run: no engine plays it."""
    return run.get("trust") == MODE


def engine_runs(store, project: str | None = None) -> list[dict]:
    """The live runs an engine plays: the only ones the machine waits for (lanes, dock, upgrade)."""
    return [run for run in store.runs(project, live_only=True) if not is_interactive(run)]


def open_workspace(ports, config: dict, subject: str) -> RunState:
    """Create the branch and its worktree on the home repo, record the run `running` (without a process), return it."""
    _check_ready(config, subject)
    state = _new_run(config, subject)
    result = actions.worktree(ActionContext(state, ports, config, scope.home_repo(config["repos"])))
    _record(ports, config, state, result.data)
    return state


def _check_ready(config: dict, subject: str) -> None:
    if not config.get("project"):
        raise WorkspaceError("no `project` (owner/repo) in .runwright/config.toml: run /runwright:init-project first")
    if not subject.strip():
        raise WorkspaceError("the subject is empty: say what to shape")
    if refusal := specs.refusal(config):
        raise WorkspaceError(refusal)


def _new_run(config: dict, subject: str) -> RunState:
    run_id = f"{WORKFLOW}-req-{secrets.token_hex(2)}"
    return RunState(id=run_id, workflow=WORKFLOW, family="shaping", project=config["project"], request=subject.strip(),
                    owner=OWNER, trust=MODE, node=NODE, context={"repo_path": config.get("project_dir")})


def _record(ports, config: dict, state: RunState, worktree: dict) -> None:
    """Record the run and its journal as a run would, so that the dashboard displays it."""
    store = ports.store
    fingerprint = instructions.fingerprint(store, config)
    store.save_run(asdict(state))
    store.append(state.id, "run_started", None, {"workflow": state.workflow, "trust": state.trust,
                                                 "instructions": fingerprint})
    store.append(state.id, "node_started", NODE, {"passage": 1})
    store.append(state.id, "action_done", NODE, {"key": f"{state.id}:{NODE}:1", "result": "ok", "data": worktree})
    store.append(state.id, "node_result", NODE, {"result": "ok"})
