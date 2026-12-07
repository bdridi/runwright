"""L'espace de travail d'un shaping interactif : une branche, son worktree, un run inscrit en base, sans moteur.

La session du director cadre en direct dans ce worktree ; `runwright publish` (runwright/publish.py) le publie ensuite.
"""

import secrets
from dataclasses import asdict

from runwright import actions, instructions, scope
from runwright.engine import ActionContext, RunState

WORKFLOW = "shape"
MODE = "interactive"
OWNER = "director"
NODE = "workspace"


class WorkspaceError(Exception):
    """Un espace qui ne peut pas s'ouvrir ; le message est en anglais."""


def is_interactive(run: dict) -> bool:
    """La session du director, inscrite comme un run : aucun moteur ne la joue."""
    return run.get("trust") == MODE


def engine_runs(store, project: str | None = None) -> list[dict]:
    """Les runs vivants qu'un moteur joue : les seuls que la machine attend (couloirs, quai, upgrade)."""
    return [run for run in store.runs(project, live_only=True) if not is_interactive(run)]


def open_workspace(ports, config: dict, subject: str) -> RunState:
    """Crée la branche et son worktree sur le repo home, inscrit le run `running` (sans processus), le rend."""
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


def _new_run(config: dict, subject: str) -> RunState:
    run_id = f"{WORKFLOW}-req-{secrets.token_hex(2)}"
    return RunState(id=run_id, workflow=WORKFLOW, family="shaping", project=config["project"], request=subject.strip(),
                    owner=OWNER, trust=MODE, node=NODE, context={"repo_path": config.get("project_dir")})


def _record(ports, config: dict, state: RunState, worktree: dict) -> None:
    """Inscrit le run et son journal comme le ferait un run, pour que le dashboard l'affiche."""
    store = ports.store
    fingerprint = instructions.fingerprint(store, config)
    store.save_run(asdict(state))
    store.append(state.id, "run_started", None, {"workflow": state.workflow, "trust": state.trust,
                                                 "instructions": fingerprint})
    store.append(state.id, "node_started", NODE, {"passage": 1})
    store.append(state.id, "action_done", NODE, {"key": f"{state.id}:{NODE}:1", "result": "ok", "data": worktree})
    store.append(state.id, "node_result", NODE, {"result": "ok"})
