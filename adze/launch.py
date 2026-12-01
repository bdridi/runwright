"""La commande de lancement : capacité, propriétaire, *Blocked by*, puis le run dans son terminal ; les missions.

Les refus lèvent `LaunchRefused` avec la raison, en anglais : un agent la lit et attend, il ne contourne pas
(docs/architecture.md §8, vision §2 et §4).
"""

import os
import re
import secrets
import shlex
import tomllib
from dataclasses import asdict

from adze import actions, escalations, issue_block, routing, workflow as workflows
from adze.interactive import address as session_address
from adze.config import merge
from adze.engine import Ports, RunState

MODES = ("assisted", "autopilot")
ORDERS_BLOCK = re.compile(r"```toml[ \t]+#[ \t]*adze[ \t]*\n(.*?)```", re.DOTALL)


class LaunchRefused(Exception):
    """Un lancement (ou une mission) refusé ; le message est la raison, en anglais."""


# ---------- lancer un run ----------

def launch(ports: Ports, config: dict, workflow: str, project: str, issue: int | None = None,
           request: str | None = None, mode: str | None = None, caller: str = "first-mate",
           interactive: bool = False) -> str:
    """Vérifie tout, crée le run, l'ouvre dans un terminal ; rend l'id du run. `interactive` : le shaping se joue
    en direct avec le director, dans sa session (propriétaire `session:<run>`, `adze attach`)."""
    flow = _known_workflow(config, workflow)
    _check_input(flow, issue, request)
    _check_interactive(flow, interactive)
    item = _read_issue(ports, project, issue)
    _check_not_already_played(ports, project, issue)
    _check_not_blocked(ports, project, item)
    owner = _check_owner(ports, project, item, caller)
    mission = ports.store.active_mission(project) if owner.startswith("captain:") else None
    _check_workflow_allowed(flow, mission, caller)
    _check_capacity(ports, _config_of(config, mission), flow, project, caller)
    state = _new_state(ports, config, flow, project, item, request, mode, mission, interactive)
    if interactive:
        _open_session_box(ports, state)
    _start(ports, state, flow)
    _open_terminal(ports, config, state)
    return state.id


def resume(ports: Ports, config: dict, run_id: str) -> str:
    """Reprend un run `failed` : le remet en vie sur son dernier état, puis l'ouvre dans un terminal ; rend l'id."""
    state = _known_run(ports, run_id)
    if state.status != "failed":
        raise LaunchRefused(f"run {run_id} is {state.status}: only a failed run can be resumed")
    revive(ports, state)
    _open_terminal(ports, config, state)
    return state.id


def revive(ports: Ports, state: RunState) -> None:
    """Remet un run `failed` sur le nœud où il était, sans rejouer les nœuds passés ; renvoie l'escalade d'un gate."""
    _check_not_already_played(ports, state.project, state.issue)
    escalated = bool((state.waiting or {}).get("escalation"))
    state.status = "escalated" if escalated else "running"
    ports.store.save_run(asdict(state))
    ports.store.append(state.id, "run_resumed", state.node, {"status": state.status})
    if escalated:
        escalations.requeue(ports, state)


def config_of_mission(config: dict, mission: dict | None) -> dict:
    """La config d'une mission : la config courante, couverte par le bloc `[config]` de ses ordres."""
    return _config_of(config, mission)


def workflow_for(issue, config: dict) -> str:
    """Le workflow d'une issue : son bloc (`workflow = ...`), sinon sa Size (champ, sinon bloc) dans `[launch.by_size]`."""
    block = issue_block.read(issue.body)
    if block.get("workflow"):
        return block["workflow"]
    by_size = config.get("launch", {}).get("by_size", {})
    size = str(issue.fields.get("Size") or block.get("size") or "M").upper()
    return by_size.get(size) or by_size.get("M", "build")


# ---------- les missions ----------

def start_mission(ports: Ports, config: dict, project: str, milestone: str) -> str:
    """Lit les ordres du milestone, enregistre la mission, lance son captain ; rend l'id de la mission."""
    _check_no_active_mission(ports, project)
    orders = _read_orders(ports, project, milestone)
    mission = _new_mission(ports, project, milestone, orders)
    _open_captain(ports, config, mission)
    return mission["id"]


def mission_report(ports: Ports, project: str, milestone: str, text: str) -> None:
    """Range le rapport du captain dans la base (le dashboard l'affiche)."""
    mission = _known_mission(ports, project, milestone)
    mission["report"] = text
    ports.store.save_mission(mission)


def close_mission(ports: Ports, project: str, milestone: str) -> None:
    """Clôt la mission active : le projet peut en accueillir une autre."""
    mission = _known_mission(ports, project, milestone)
    if mission["status"] != "active":
        raise LaunchRefused(f"mission {mission['id']} is already {mission['status']}")
    mission["status"] = "closed"
    ports.store.save_mission(mission)
    ports.store.save_agent(mission["captain"], _terminal_of(ports, mission["captain"]), "closed",
                           _agent_model(mission["captain"], ports))


def mission_id(project: str, milestone: str) -> str:
    return f"{project}:{milestone}"


def captain_address(project: str, milestone: str) -> str:
    return f"captain:{project}:{milestone}"


# ---------- les vérifications d'un lancement ----------

def _known_workflow(config: dict, name: str):
    found = workflows.discover(_project_dir(config))
    if name not in found:
        raise LaunchRefused(f"unknown workflow {name!r}; known workflows: {', '.join(sorted(found))}")
    try:
        return workflows.load(found[name], roles=set(config.get("roles", {})), actions=set(actions.registry(config)))
    except workflows.WorkflowError as error:
        raise LaunchRefused(f"workflow {name!r} is invalid: {error}") from error


def _check_interactive(flow, interactive: bool) -> None:
    if interactive and flow.family != "shaping":
        raise LaunchRefused(f"workflow {flow.name!r} is a {flow.family} workflow: only shaping can be interactive")


def _open_session_box(ports: Ports, state: RunState) -> None:
    try:
        ports.orchestrator.open_box(session_address(state.id), f"session {state.id}")
    except Exception as error:
        raise LaunchRefused(f"could not open the session mailbox of run {state.id}: {error}") from error


def _check_input(flow, issue: int | None, request: str | None) -> None:
    if flow.input == "issue" and issue is None:
        raise LaunchRefused(f"workflow {flow.name!r} plays an issue: pass --issue N")
    if flow.input == "request" and not request:
        raise LaunchRefused(f"workflow {flow.name!r} plays a request: pass --request \"...\"")


def _read_issue(ports: Ports, project: str, number: int | None):
    if number is None:
        return None
    try:
        issue = ports.code_host.get_issue(project, number)
    except Exception as error:
        raise LaunchRefused(f"cannot read {project}#{number}: {error}") from error
    if issue.state != "open":
        raise LaunchRefused(f"{project}#{number} is {issue.state}: nothing to play")
    return issue


def _check_not_already_played(ports: Ports, project: str, issue: int | None) -> None:
    live = ports.store.live_run_for_issue(project, issue) if issue is not None else None
    if live:
        raise LaunchRefused(f"{project}#{issue} is already played by run {live['id']} ({live['status']})")


def _check_not_blocked(ports: Ports, project: str, item) -> None:
    for number in (item.blocked_by if item else []):
        blocker = ports.code_host.get_issue(project, number)
        if blocker.state == "open":
            raise LaunchRefused(f"{project}#{item.number} is blocked by the open issue #{number}")


def _check_owner(ports: Ports, project: str, item, caller: str) -> str:
    """Rend le propriétaire ; refuse un autre appelant que lui (vision §4 : une issue, un seul propriétaire)."""
    mission = ports.store.active_mission(project)
    owner = _owner(ports, project, item)
    if item is not None and owner != caller:
        raise LaunchRefused(f"{project}#{item.number} belongs to {owner}, not to {caller}")
    if mission and caller == routing.FIRST_MATE and _building_runs(ports, project):
        raise LaunchRefused(f"mission {mission['id']} is active in {project} and its captain holds the lanes: "
                            f"the first-mate launches nothing there while a lane is taken")
    if mission and caller.startswith("captain:") and caller != mission["captain"]:
        raise LaunchRefused(f"{caller} is not the captain of the active mission {mission['id']} of {project}")
    return owner


def _owner(ports: Ports, project: str, item) -> str:
    if item is None:
        return routing.FIRST_MATE
    return routing.owner_of(ports.store, ports.code_host, project, item.number)


def _check_workflow_allowed(flow, mission: dict | None, caller: str) -> None:
    allowed = _allowed_workflows(mission)
    if caller.startswith("captain:") and allowed and flow.name not in allowed:
        raise LaunchRefused(f"workflow {flow.name!r} is not allowed by the mission's orders "
                            f"(allowed: {', '.join(allowed)})")


def _allowed_workflows(mission: dict | None) -> list[str]:
    orders = (mission or {}).get("orders") or {}
    listed = list(orders.get("workflows") or [])
    default = orders.get("workflow")
    return listed + ([default] if default and default not in listed else []) if listed else []


def _check_capacity(ports: Ports, config: dict, flow, project: str, caller: str) -> None:
    if flow.family != "building":
        return
    capacity = config.get("capacity", {})
    in_project, on_machine = len(_building_runs(ports, project)), len(_building_runs(ports, None))
    if in_project >= capacity.get("lanes", 2):
        raise LaunchRefused(f"{project} has no free lane: {in_project} building runs alive, "
                            f"capacity.lanes is {capacity.get('lanes', 2)}")
    if on_machine >= capacity.get("machine_lanes", 4):
        raise LaunchRefused(f"the machine has no free lane: {on_machine} building runs alive, "
                            f"capacity.machine_lanes is {capacity.get('machine_lanes', 4)}")


def _building_runs(ports: Ports, project: str | None) -> list[dict]:
    live = ports.store.runs(project, live_only=True)
    return [run for run in live if run.get("family") == "building"]


# ---------- créer et ouvrir le run ----------

def _new_state(ports: Ports, config: dict, flow, project: str, item, request: str | None, mode: str | None,
               mission: dict | None, interactive: bool = False) -> RunState:
    issue = item.number if item else None
    chosen = mode or _mode_of(item) or config.get("modes", {}).get("default")
    chosen = (chosen or "autopilot").lower()
    if chosen not in MODES:
        raise LaunchRefused(f"unknown mode {chosen!r}; expected one of {', '.join(MODES)}")
    context = {"repo_path": _project_dir(config), **({"interactive": True} if interactive else {})}
    state = RunState(id=_run_id(flow.name, issue), workflow=flow.name, family=flow.family, project=project,
                     issue=issue, request=request, mission=mission["id"] if mission else None, mode=chosen,
                     context=context)
    state.owner = session_address(state.id) if interactive else None
    return state


def _mode_of(item) -> str | None:
    """Le mode de l'issue : son champ `Mode`, sinon `mode = ...` de son bloc `toml # adze`."""
    if item is None:
        return None
    try:
        return item.fields.get("Mode") or issue_block.read(item.body).get("mode")
    except ValueError as error:
        raise LaunchRefused(f"{error} (in {item.number})") from error


def _run_id(workflow: str, issue: int | None) -> str:
    return f"{workflow}-{'req' if issue is None else issue}-{secrets.token_hex(2)}"


def _start(ports: Ports, state: RunState, flow) -> None:
    """Ce que le moteur ferait à son premier tour, sauf la boîte : Orca lie une Run à qui la crée, et c'est `adze run`,
    dans le terminal du run, qui la lit ; il l'ouvre lui-même."""
    state.node = flow.start
    state.passes[flow.start] = 1
    ports.store.save_run(asdict(state))
    ports.store.append(state.id, "run_started", None, {"workflow": state.workflow, "mode": state.mode,
                                                       "launched": True})


def _open_terminal(ports: Ports, config: dict, state: RunState) -> None:
    try:
        terminal = ports.orchestrator.open_terminal(f"run {state.id}", f"adze run {state.id}", _project_dir(config))
    except Exception as error:
        state.status = "failed"
        ports.store.save_run(asdict(state))
        ports.store.append(state.id, "run_finished", state.node, {"status": "failed", "error": str(error)})
        raise LaunchRefused(f"could not open the terminal of run {state.id}: {error}") from error
    state.context["terminal"] = terminal
    ports.store.save_run(asdict(state))
    ports.store.set_run_process(state.id, None, terminal)


# ---------- les détails d'une mission ----------

def _check_no_active_mission(ports: Ports, project: str) -> None:
    active = ports.store.active_mission(project)
    if active:
        raise LaunchRefused(f"{project} already has the active mission {active['id']}: close it first")


def _read_orders(ports: Ports, project: str, milestone: str) -> dict:
    found = ports.code_host.get_milestone(project, milestone)
    if found is None:
        raise LaunchRefused(f"milestone {milestone!r} not found in {project}")
    block = ORDERS_BLOCK.search(found.description or "")
    if block is None:
        raise LaunchRefused(f"milestone {milestone!r} has no orders: add a ```toml # adze block to its description")
    try:
        orders = tomllib.loads(block.group(1))
    except tomllib.TOMLDecodeError as error:
        raise LaunchRefused(f"the orders of milestone {milestone!r} are not valid TOML: {error}") from error
    if not orders.get("objective"):
        raise LaunchRefused(f"the orders of milestone {milestone!r} need an `objective`")
    return orders


def _new_mission(ports: Ports, project: str, milestone: str, orders: dict) -> dict:
    mission = {"id": mission_id(project, milestone), "project": project, "milestone": milestone,
               "captain": captain_address(project, milestone), "status": "active", "orders": orders,
               "budget_usd": orders.get("budget_usd"), "spent_usd": 0.0, "report": None}
    ports.store.save_mission(mission)
    return mission


def _open_captain(ports: Ports, config: dict, mission: dict) -> None:
    address, model = mission["captain"], config.get("agents", {}).get("captain", {}).get("model", "")
    ports.orchestrator.open_box(address, f"captain {mission['milestone']}")
    command = _captain_command(mission, model)
    terminal = ports.orchestrator.open_terminal(f"captain {mission['milestone']}", command, _project_dir(config))
    ports.store.save_agent(address, terminal, "running", model)


def _captain_command(mission: dict, model: str) -> str:
    prompt = (f"Load the skill /adze:captain. You are the captain of mission {mission['id']}: "
              f"project {mission['project']}, milestone {mission['milestone']!r}. "
              f"Your mailbox address is {mission['captain']}. Read your orders in the milestone's description, "
              f"then distribute its issues.")
    model_option = f"--model {shlex.quote(model)} " if model else ""
    return f"ADZE_CALLER={shlex.quote(mission['captain'])} claude {model_option}{shlex.quote(prompt)}"


def _known_mission(ports: Ports, project: str, milestone: str) -> dict:
    mission = ports.store.mission(mission_id(project, milestone))
    if mission is None:
        raise LaunchRefused(f"no mission {mission_id(project, milestone)}: start it first")
    return mission


def _known_run(ports: Ports, run_id: str) -> RunState:
    saved = ports.store.load_run(run_id)
    if saved is None:
        raise LaunchRefused(f"unknown run {run_id!r}")
    return RunState(**saved)


def _terminal_of(ports: Ports, name: str) -> str:
    return next((agent["terminal"] for agent in ports.store.agents() if agent["name"] == name), "")


def _agent_model(name: str, ports: Ports) -> str:
    return next((agent["model"] for agent in ports.store.agents() if agent["name"] == name), "")


# ---------- petits outils ----------

def _config_of(config: dict, mission: dict | None) -> dict:
    overrides = ((mission or {}).get("orders") or {}).get("config")
    return merge(config, overrides) if isinstance(overrides, dict) else config


def _project_dir(config: dict) -> str:
    """Le dossier du projet : `project_dir` de la config (posé par la CLI), sinon le dossier courant."""
    return config.get("project_dir") or os.getcwd()
