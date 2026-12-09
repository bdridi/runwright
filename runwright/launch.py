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
from datetime import UTC, datetime

from runwright import actions, capacity, escalations, instructions, machine, quota, routing, scope, triggers, trust as trusting, workflow as workflows, workspace
from runwright.config import dock_state, merge, migrated_capacity, plugin_version, project_config, registered_dir, upgrade_lock
from runwright.engine import Ports, RunState

ORDERS_BLOCK = re.compile(r"```toml[ \t]+#[ \t]*(?:runwright|adze)[ \t]*\n(.*?)```", re.DOTALL)  # also accepts the adze tag
RESUMED = ("This run was parked and is resumed: the worktree already holds the previous attempt's work; "
           "read git log and git status, then continue")


class LaunchRefused(Exception):
    """Un lancement (ou une mission) refusé ; le message est la raison, en anglais."""


# ---------- lancer un run ----------

def launch(ports: Ports, config: dict, workflow: str, project: str, issue: int | None = None,
           request: str | None = None, trust: str | None = None, caller: str = "first-mate",
           gates: dict | None = None, instruction: str | None = None) -> str:
    """Vérifie tout, crée le run, l'ouvre dans un terminal ; rend l'id du run.

    `trust` et `gates` (le lanceur) ne peuvent que serrer ce que disent la config, la mission et l'issue ;
    `instruction` va au premier worker du workflow."""
    _check_not_upgrading()
    _check_not_docked()
    flow = known_workflow(config, workflow)
    _check_input(flow, issue, request)
    item = _read_issue(ports, project, issue)
    request = request or _request_of(flow, item)
    _check_not_already_played(ports, project, issue)
    _check_not_parked(ports, config, project, issue)
    _check_not_blocked(ports, project, item)
    owner = _check_owner(ports, project, item, caller)
    mission = ports.store.active_mission(project) if owner.startswith("captain:") else None
    _check_workflow_allowed(flow, mission, caller)
    _check_budget(mission)
    config = _config_of(config, mission)
    check_triggers(config, mission)
    _check_capacity(ports, config, flow, project, mission)
    state = _new_state(ports, config, flow, project, item, request, mission, trust, gates, owner)
    _brief_first_workers(state, flow, instruction)
    _start(ports, config, state, flow)
    _open_terminal(ports, config, state)
    return state.id


def resume(ports: Ports, config: dict, run_id: str, instruction: str | None = None) -> str:
    """Reprend un run parqué ou `failed` : le remet en vie sur son nœud, puis l'ouvre dans un terminal ; rend l'id.

    `instruction` va au worker du nœud repris."""
    _check_not_upgrading()
    _check_not_docked()
    check_triggers(config)
    return _resume(ports, config, _known_run(ports, run_id), instruction)


def check_playable(ports: Ports, project: str, issue: int, caller: str) -> None:
    """Les gardes de `launch` sur l'issue elle-même, pour `next` qui reprend : ouverte, et à `caller`."""
    _check_owner(ports, project, _read_issue(ports, project, issue), caller)


def relaunch_parked(ports: Ports, config: dict, run_id: str) -> str:
    """La reprise de `sail` : un run que `dock --park-gated` a parqué, dans le dossier de son projet ; rend l'id."""
    _check_not_upgrading()
    state = _known_run(ports, run_id)
    if state.status != "parked":
        raise LaunchRefused(f"run {run_id} is {state.status}, not parked")
    folder = registered_dir(state.project, config) or state.context.get("repo_path") or _project_dir(config)
    settings = {**project_config(state.project, config), "project_dir": folder}
    check_triggers(settings)
    return _resume(ports, settings, state)


def abandon(ports: Ports, run_id: str, by: str) -> list[str]:
    """Renonce à un run parqué ou `failed`, ou à un shaping interactif ouvert : retire ses worktrees, le marque ; rend
    le rapport, en anglais.

    La branche distante et la PR restent : elles sont nommées, pas touchées."""
    state = _known_run(ports, run_id)
    _check_abandonable(state)
    removed, left_over = _remove_worktrees(ports, state)
    state.context["abandoned"] = {"by": by, "at": datetime.now(UTC).isoformat(timespec="seconds")}
    if state.status == "running":  # un shaping interactif : aucun moteur ne le terminera
        state.status = "parked"
    ports.store.save_run(asdict(state))
    ports.store.append(state.id, "run_abandoned", state.node, {"by": by, "removed": removed})
    return [f"Abandoned run {state.id}: removed {len(removed)} worktree(s)", *left_over, *_branches_kept(state),
            *_prs_left_open(ports, state)]


def resume_refusal(state: RunState, config: dict) -> str | None:
    """Pourquoi ce run ne se reprend pas, quel que soit l'instant (en anglais) ; None s'il se reprend.

    `config` est celle de son projet. La capacité, qui change d'un instant à l'autre, n'en fait pas partie."""
    if state.status not in ("parked", "failed"):
        return f"run {state.id} is {state.status}: only a parked or failed run can be resumed"
    if state.context.get("abandoned"):
        return _abandoned(state)
    if state.workflow in workflows.REMOVED:
        return (f"run {state.id} plays {state.workflow}, which was removed: "
                f"launch {workflows.REMOVED[state.workflow]} on #{state.issue}")
    try:
        flow = known_workflow(config, state.workflow)
    except LaunchRefused as error:
        return str(error)
    if state.node not in flow.nodes:
        return (f"run {state.id} is at node {state.node}, which is no longer in workflow {state.workflow}: "
                f"nothing to resume; abandon it")
    return _parked_by_workflow(state, flow) if state.status == "parked" else None


def _abandoned(state: RunState) -> str:
    return f"run {state.id} was abandoned: launch the issue again"


def _parked_by_workflow(state: RunState, flow) -> str | None:
    """Le refus d'un run que son workflow a terminé : le dernier nœud fini est celui où il est, et mène à `park`.

    Un `park` de gate ou de remède n'écrit rien dans l'historique pour le nœud en cours."""
    last = state.history[-1] if state.history else {}
    if last.get("node") != state.node:
        return None
    transition = flow.nodes[state.node].on.get(last["result"])
    if transition is None or transition.next != "park":
        return None
    return (f"run {state.id} was parked by its workflow after node {state.node} "
            f"({state.node}.{last['result']} -> park): nothing to resume; abandon it")


def _check_abandonable(state: RunState) -> None:
    open_shaping = state.status == "running" and workspace.is_interactive(asdict(state))
    if state.status not in ("parked", "failed") and not open_shaping:
        raise LaunchRefused(f"run {state.id} is {state.status}: only a parked or failed run can be abandoned")
    if state.context.get("abandoned"):
        raise LaunchRefused(f"run {state.id} is already abandoned")


def _remove_worktrees(ports: Ports, state: RunState) -> tuple[list[str], list[str]]:
    """Retire le worktree de chaque repo du run ; rend les chemins retirés et une ligne de rapport par chemin resté.

    L'état est écrit après chaque retrait ; un échec n'arrête pas les suivants et laisse son chemin dans l'état."""
    removed, left_over = [], []
    for slot in (state.context.get("repos") or {}).values():
        if path := slot.get("worktree"):
            try:
                ports.orchestrator.remove_worktree(path)
            except Exception as error:
                left_over.append(f"worktree {path} not removed: {error}")
                continue
            del slot["worktree"]
            ports.store.save_run(asdict(state))
            removed.append(path)
    return removed, left_over


def _branches_kept(state: RunState) -> list[str]:
    return [f"branch {slot['branch']} kept in {name}: delete it if it is not wanted"
            for name, slot in (state.context.get("repos") or {}).items() if slot.get("branch")]


def _prs_left_open(ports: Ports, state: RunState) -> list[str]:
    configured = scope.repos_for_run(ports.config.get("repos") or [], state.context)
    projects = {repo["name"]: repo.get("project") for repo in configured}
    lines = []
    for name, slot in (state.context.get("repos") or {}).items():
        project, number = projects.get(name) or state.project, slot.get("pr")
        if number is not None and _may_be_open(ports, project, number):
            lines.append(f"PR {project}#{number} left open: close it on GitHub if it is not wanted")
    return lines


def _may_be_open(ports: Ports, project: str, number: int) -> bool:
    """Une PR qu'on ne peut pas lire est nommée : mieux vaut la signaler à tort que l'oublier."""
    try:
        return ports.code_host.pull_request(project, number).state == "open"
    except Exception:
        return True


def _resume(ports: Ports, config: dict, state: RunState, instruction: str | None = None) -> str:
    refusal = resume_refusal(state, config)
    if refusal:
        raise LaunchRefused(refusal)
    _check_not_already_played(ports, state.project, state.issue)
    flow = known_workflow(config, state.workflow)
    mission = ports.store.mission(state.mission) if state.mission else None
    _check_capacity(ports, _config_of(config, mission), flow, state.project, mission)
    _prepare(ports, config, state, flow, instruction)
    revive(ports, state)
    _open_terminal(ports, config, state)
    return state.id


def _prepare(ports: Ports, config: dict, state: RunState, flow, instruction: str | None) -> None:
    """Ce qu'il faut changer à l'état avant de le remettre en vie."""
    node = flow.nodes[state.node]
    _leave_a_taken_slot(ports, config, state)
    _ask_instead_of_parking(ports, state, node)
    _fresh_exchanges(state)
    _brief_workers(state, node, [RESUMED if state.status == "parked" else None, instruction])


def _leave_a_taken_slot(ports: Ports, config: dict, state: RunState) -> None:
    """Un run vivant a pu prendre le slot que ce run avait libéré : il prend alors le plus petit libre."""
    live = ports.store.runs(state.project, live_only=True)
    if state.context.get("slot") in {run["context"].get("slot") for run in live}:
        state.context.update(_port_range(ports, config, state.project))


def _ask_instead_of_parking(ports: Ports, state: RunState, node) -> None:
    """Un gate à `park` reparquerait aussitôt le run repris : sa politique est serrée à `ask`."""
    if node.kind != "gate" or (state.gates.get(node.target) or state.gates.get("*", "ask")) != "park":
        return
    state.gates = trusting.tighten(state.gates, {node.target: "ask"})
    ports.store.append(state.id, "gates", node.name, {"gates": state.gates})


def _fresh_exchanges(state: RunState) -> None:
    """Une reprise est un nouveau départ du nœud : chaque unité en cours retrouve tous ses tours de questions."""
    for unit in (state.waiting or {}).get("units", []):
        unit["rounds"] = 0


def _brief_workers(state: RunState, node, parts: list[str]) -> None:
    """Range la consigne pour les workers du nœud (ses branches s'il est parallèle), après celle qui attend déjà."""
    names = node.target if node.kind == "parallel" else [node.name] if node.kind == "role" else []
    given = [part for part in parts if part]
    for name in names if given else []:
        pending = state.context.setdefault("instructions", {})
        pending[name] = "\n".join(part for part in [pending.get(name), *given] if part)


def _brief_first_workers(state: RunState, flow, instruction: str | None) -> None:
    """Range la consigne pour le premier worker du workflow : on suit le `ok` des actions depuis le départ jusqu'à un rôle ou
    des branches ; un workflow qui n'en atteint aucun ne la garde pas."""
    node = flow.nodes[flow.start]
    for _ in flow.nodes:
        if node.kind != "action":
            _brief_workers(state, node, [instruction])
            return
        node = flow.nodes.get(node.on["ok"].next) if "ok" in node.on else None
        if node is None:
            return


def resumable_run(store, config: dict, project: str, issue: int) -> dict | None:
    """Le dernier run de l'issue quand il est parqué et se reprend ; `config` est celle du projet."""
    runs = [run for run in store.runs(project) if run.get("issue") == issue]
    if not runs or runs[-1]["status"] != "parked":
        return None
    return None if resume_refusal(RunState(**store.load_run(runs[-1]["id"])), config) else runs[-1]


def revive(ports: Ports, state: RunState) -> None:
    """Remet un run `failed` ou parqué sur le nœud où il était, sans rejouer les nœuds passés ; renvoie l'escalade d'un gate.

    Un run abandonné n'a plus ses worktrees : il est refusé."""
    if state.context.get("abandoned"):
        raise LaunchRefused(_abandoned(state))
    _check_not_already_played(ports, state.project, state.issue)
    left = state.status
    escalated = bool((state.waiting or {}).get("escalation"))
    state.status = "escalated" if escalated else "running"
    ports.store.save_run(asdict(state))
    ports.store.append(state.id, "run_resumed", state.node, {"status": state.status, "from": left})
    if escalated:
        escalations.requeue(ports, state)


def config_of_mission(config: dict, mission: dict | None) -> dict:
    """La config d'une mission : la config courante, couverte par le bloc `[config]` de ses ordres."""
    return _config_of(config, mission)


# ---------- les missions ----------

def start_mission(ports: Ports, config: dict, project: str, milestone: str) -> str:
    """Lit les ordres du milestone, lance le captain, enregistre la mission ; rend l'id de la mission."""
    _check_no_active_mission(ports, project)
    orders = _read_orders(ports, project, milestone)
    mission = _new_mission(ports, project, milestone, orders)
    _open_captain_or_refuse(ports, config, mission)
    ports.store.save_mission(mission)
    return mission["id"]


def mission_report(ports: Ports, project: str, milestone: str, text: str) -> None:
    """Range le rapport du captain dans la base (le dashboard l'affiche)."""
    mission = _known_mission(ports, project, milestone)
    mission["report"] = text
    ports.store.save_mission(mission)


def reload_mission(ports: Ports, project: str, milestone: str, caller: str) -> list[str]:
    """Relit les ordres du milestone dans la mission active et prévient son captain ; rend les clés changées."""
    mission = _known_mission(ports, project, milestone)
    _check_active(mission)
    orders = _read_orders(ports, project, milestone)
    changed = _changed_keys(mission["orders"], orders)
    issues = _milestone_issues(ports, project, milestone)
    ports.store.save_mission({**mission, "orders": orders, "budget_usd": orders.get("budget_usd"), "issues": issues})
    if changed and caller != mission["captain"]:
        _notify_captain(ports, mission, changed, caller)
    return changed


def record_milestone_issues(ports: Ports, mission: dict) -> bool:
    """Relit les issues du milestone de la mission ; ne la sauvegarde (et ne rend vrai) que si la liste a changé.

    La mission est relue après GitHub : seule sa liste change, pas ce qu'une commande a écrit entre-temps."""
    issues = _milestone_issues(ports, mission["project"], mission["milestone"])
    current = ports.store.mission(mission["id"])
    mission["issues"] = issues
    if issues == current.get("issues"):
        return False
    ports.store.save_mission({**current, "issues": issues})
    return True


def close_mission(ports: Ports, project: str, milestone: str, announce=lambda: None) -> None:
    """Clôt la mission active et retire son captain : le projet peut en accueillir une autre. `announce` dit la clôture
    avant que le terminal du captain ne se ferme (le captain peut l'appeler depuis ce terminal)."""
    mission = _known_mission(ports, project, milestone)
    if mission["status"] != "active":
        raise LaunchRefused(f"mission {mission['id']} is already {mission['status']}")
    mission["status"] = "closed"
    ports.store.save_mission(mission)
    machine.retire_agent(ports, mission["captain"], announce)


def mission_id(project: str, milestone: str) -> str:
    return f"{project}:{milestone}"


def captain_address(project: str, milestone: str) -> str:
    return f"captain:{project}:{milestone}"


# ---------- les vérifications d'un lancement ----------

def check_triggers(config: dict, mission: dict | None = None) -> None:
    """Refuse une table `[triggers]` fausse (ou un reste de `[launch.by_type]`) dans une couche de la config."""
    try:
        triggers.check(config, capacity.layers_of(config, mission))
    except triggers.TriggerError as error:
        raise LaunchRefused(str(error)) from error


def known_workflow(config: dict, name: str):
    """Le workflow du projet de ce nom, chargé et validé ; refuse un nom inconnu ou un workflow invalide."""
    found = workflows.discover(_project_dir(config))
    if name not in found:
        raise LaunchRefused(f"unknown workflow {name!r}; known workflows: {', '.join(sorted(found))}"
                            f"{workflows.removed_note(name)}")
    try:
        return workflows.load(found[name], roles=set(config.get("roles", {})), actions=set(actions.registry(config)))
    except workflows.WorkflowError as error:
        raise LaunchRefused(f"workflow {name!r} is invalid: {error}") from error


def _check_not_upgrading() -> None:
    """Pendant `runwright upgrade`, le code change sous les pieds : aucun run ne part avant la fin."""
    if upgrade_lock().exists():
        raise LaunchRefused(f"runwright is being upgraded ({upgrade_lock()} exists): launch again once it is done")


def _check_not_docked() -> None:
    """À quai (`runwright dock`) : rien de neuf ne part, les runs vivants finissent."""
    dock = dock_state()
    if dock:
        raise LaunchRefused(f"docking: upgrade pending (machine {dock['state']} since {dock['at']}, by {dock['by']}): "
                            f"launch again once it sails (runwright sail, or after runwright upgrade)")


def _check_input(flow, issue: int | None, request: str | None) -> None:
    if flow.input == "issue_or_request" and issue is None and not request:
        raise LaunchRefused(f"workflow {flow.name!r} plays an issue or a request: pass --issue N or --request \"...\"")
    if flow.input == "issue" and issue is None:
        raise LaunchRefused(f"workflow {flow.name!r} plays an issue: pass --issue N")
    if flow.input == "request" and not request:
        raise LaunchRefused(f"workflow {flow.name!r} plays a request: pass --request \"...\"")


def _request_of(flow, item) -> str | None:
    """Un workflow qui joue une issue ou une demande part, sur une issue, de son titre et de son corps."""
    if flow.input != "issue_or_request" or item is None:
        return None
    return f"{item.title}\n\n{item.body}".strip()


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


def _check_not_parked(ports: Ports, config: dict, project: str, issue: int | None) -> None:
    parked = resumable_run(ports.store, config, project, issue) if issue is not None else None
    if parked:
        run_id = parked["id"]
        raise LaunchRefused(f"{project}#{issue} has the parked run {run_id} (at node {parked['node']}): resume it with "
                            f"runwright resume {run_id}, or runwright abandon {run_id} to start over")


def _check_not_blocked(ports: Ports, project: str, item) -> None:
    for number in (item.blocked_by if item else []):
        blocker = ports.code_host.get_issue(project, number)
        if blocker.state == "open":
            raise LaunchRefused(f"{project}#{item.number} is blocked by the open issue #{number}")


def _check_owner(ports: Ports, project: str, item, caller: str) -> str:
    """Rend le propriétaire ; refuse un autre appelant que lui (vision §4 : une issue, un seul propriétaire)."""
    mission = ports.store.active_mission(project)
    owner = _owner(ports, project, item, caller, mission)
    if item is not None and owner != caller:
        raise LaunchRefused(f"{project}#{item.number} belongs to {owner}, not to {caller}")
    if mission and caller == routing.FIRST_MATE and capacity.live_runs(ports.store, project, "building"):
        raise LaunchRefused(f"mission {mission['id']} is active in {project} and its captain holds the lanes: "
                            f"the first-mate launches nothing there while a lane is taken")
    if mission and caller.startswith("captain:") and caller != mission["captain"]:
        raise LaunchRefused(f"{caller} is not the captain of the active mission {mission['id']} of {project}")
    return owner


def _owner(ports: Ports, project: str, item, caller: str, mission: dict | None) -> str:
    """Une issue a le propriétaire de sa mission ; un run sans issue lancé par le captain actif entre dans sa mission."""
    if item is None:
        return caller if mission and caller == mission["captain"] else routing.FIRST_MATE
    return routing.owner_of(ports.store, ports.code_host, project, item.number)


def _check_workflow_allowed(flow, mission: dict | None, caller: str) -> None:
    allowed = _allowed_workflows(mission)
    if caller.startswith("captain:") and allowed and flow.name not in allowed:
        raise LaunchRefused(f"workflow {flow.name!r} is not allowed by the mission's orders "
                            f"(allowed: {', '.join(allowed)})")


def _check_budget(mission: dict | None) -> None:
    """Une mission qui a dépensé son budget ne lance plus rien : son captain le rapporte au director."""
    budget, spent = (mission or {}).get("budget_usd"), (mission or {}).get("spent_usd") or 0
    if budget and spent >= budget:
        raise LaunchRefused(f"mission {mission['id']} spent its budget ({spent:.2f} of {budget:.2f} USD): "
                            f"report to the director")


def _allowed_workflows(mission: dict | None) -> list[str]:
    orders = (mission or {}).get("orders") or {}
    listed = list(orders.get("workflows") or [])
    default = orders.get("workflow")
    return listed + ([default] if default and default not in listed else []) if listed else []


def _check_capacity(ports: Ports, config: dict, flow, project: str, mission: dict | None) -> None:
    reason = capacity.refusal(ports.store, config, mission, flow.family, project)
    if reason:
        raise LaunchRefused(reason)


# ---------- créer et ouvrir le run ----------

def _new_state(ports: Ports, config: dict, flow, project: str, item, request: str | None, mission: dict | None,
               launcher_trust: str | None, launcher_gates: dict | None, owner: str) -> RunState:
    issue = item.number if item else None
    try:
        level = trusting.level_of(config, item, mission)
        gates = trusting.gates_for(flow, level, config, item, launcher_trust, launcher_gates)
    except ValueError as error:  # niveau ou politique inconnus, bloc de l'issue illisible
        raise LaunchRefused(f"{error}" + (f" (in {project}#{issue})" if issue else "")) from error
    return RunState(id=_run_id(flow.name, issue), workflow=flow.name, family=flow.family, project=project,
                    issue=issue, request=request, mission=mission["id"] if mission else None, trust=level,
                    owner=owner, gates=gates, context={"repo_path": _project_dir(config), **_port_range(ports, config, project),
                                          **({"title": item.title} if item else {})})


def _port_range(ports: Ports, config: dict, project: str) -> dict:
    """Le plus petit slot qu'aucun run vivant du projet ne tient, et la plage de ports qui va avec."""
    taken = {run["context"].get("slot") for run in ports.store.runs(project, live_only=True)}
    slot = next(number for number in range(len(taken) + 1) if number not in taken)
    size = config["runs"]["ports_per_run"]
    return {"slot": slot, "port_base": config["runs"]["port_base"] + slot * size, "ports_per_run": size}


def _run_id(workflow: str, issue: int | None) -> str:
    return f"{workflow}-{'req' if issue is None else issue}-{secrets.token_hex(2)}"


def _start(ports: Ports, config: dict, state: RunState, flow) -> None:
    """Ce que le moteur ferait à son premier tour, sauf la boîte : Orca lie une Run à qui la crée, et c'est `runwright run`,
    dans le terminal du run, qui la lit ; il l'ouvre lui-même."""
    state.node = flow.start
    state.passes[flow.start] = 1
    fingerprint = instructions.fingerprint(ports.store, config)
    ports.store.save_run(asdict(state))
    ports.store.append(state.id, "run_started", None, {"workflow": state.workflow, "trust": state.trust,
                                                       "gates": state.gates, "version": plugin_version(),
                                                       "launched": True, "instructions": fingerprint})


def _open_terminal(ports: Ports, config: dict, state: RunState) -> None:
    try:
        terminal = ports.orchestrator.open_terminal(f"run {state.id}", f"runwright run {state.id}", _project_dir(config))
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


def _check_active(mission: dict) -> None:
    if mission["status"] != "active":
        raise LaunchRefused(f"mission {mission['id']} is {mission['status']}, not active")


def _read_orders(ports: Ports, project: str, milestone: str) -> dict:
    found = ports.code_host.get_milestone(project, milestone)
    if found is None:
        raise LaunchRefused(f"milestone {milestone!r} not found in {project}")
    block = ORDERS_BLOCK.search(found.description or "")
    if block is None:
        raise LaunchRefused(f"milestone {milestone!r} has no orders: add a ```toml # runwright block to its description")
    try:
        orders = tomllib.loads(block.group(1))
    except tomllib.TOMLDecodeError as error:
        raise LaunchRefused(f"the orders of milestone {milestone!r} are not valid TOML: {error}") from error
    if not orders.get("objective"):
        raise LaunchRefused(f"the orders of milestone {milestone!r} need an `objective`")
    _check_orders_capacity(orders)
    return orders


def _check_orders_capacity(orders: dict) -> None:
    """Refuse tôt, au `mission start` et au `reload`, des ordres qui touchent au plafond de la machine."""
    wrong = capacity.misplaced_ceilings(capacity.mission_layers({"orders": orders}))
    if wrong:
        raise LaunchRefused(wrong[0])


def _new_mission(ports: Ports, project: str, milestone: str, orders: dict) -> dict:
    return {"id": mission_id(project, milestone), "project": project, "milestone": milestone,
               "captain": captain_address(project, milestone), "status": "active", "orders": orders,
               "budget_usd": orders.get("budget_usd"), "spent_usd": 0.0, "report": None,
               "issues": _first_milestone_issues(ports, project, milestone)}


def _first_milestone_issues(ports: Ports, project: str, milestone: str) -> list[dict]:
    """Au démarrage, une lecture en échec ne refuse rien : la sonde du monitor remplira la liste."""
    try:
        return _milestone_issues(ports, project, milestone)
    except Exception:
        return []


def _milestone_issues(ports: Ports, project: str, milestone: str) -> list[dict]:
    return [{"number": issue.number, "title": issue.title, "state": issue.state, "blocked_by": list(issue.blocked_by)}
            for issue in ports.code_host.milestone_issues(project, milestone)]


def _changed_keys(old: dict, new: dict) -> list[str]:
    """Les clés de premier niveau des ordres ajoutées, retirées ou modifiées."""
    return sorted(key for key in old.keys() | new.keys() if old.get(key) != new.get(key))


def _notify_captain(ports: Ports, mission: dict, changed: list[str], caller: str) -> None:
    body = {"fact": "mission.orders_reloaded", "subject": f"mission {mission['id']}",
            "detail": {"mission": mission["id"], "changed": changed, "by": caller}}
    ports.orchestrator.send(mission["captain"], "fact", body, caller)


def _open_captain_or_refuse(ports: Ports, config: dict, mission: dict) -> None:
    """Une mission n'existe qu'avec son captain : un port qui échoue refuse le démarrage, rien n'est enregistré."""
    try:
        _open_captain(ports, config, mission)
    except Exception as error:
        reason = " ".join(str(error).split())  # le refus tient sur une ligne
        raise LaunchRefused(f"could not open the captain of mission {mission['id']}: {reason}") from error


def _open_captain(ports: Ports, config: dict, mission: dict) -> None:
    address, model = mission["captain"], config.get("agents", {}).get("captain", {}).get("model", "")
    ports.orchestrator.open_box(address, f"captain {mission['milestone']}")
    command = captain_command(mission, model, machine.remote_control(config))
    terminal = ports.orchestrator.open_terminal(f"captain {mission['milestone']}", command, _project_dir(config))
    ports.store.save_agent(address, terminal, "running", model)


def captain_command(mission: dict, model: str, remote: bool = True) -> str:
    prompt = (f"Load the skill /runwright:captain. You are the captain of mission {mission['id']}: "
              f"project {mission['project']}, milestone {mission['milestone']!r}. "
              f"Your mailbox address is {mission['captain']}. Read your orders in the milestone's description, "
              f"then distribute its issues.")
    model_option = f"--model {shlex.quote(model)} " if model else ""
    settings = f"--settings {shlex.quote(quota.SETTINGS)} "  # sa statusline note le quota de Claude
    remote_option = f"--remote-control {shlex.quote(mission['captain'])} " if remote else ""
    return f"RUNWRIGHT_CALLER={shlex.quote(mission['captain'])} claude {model_option}{remote_option}{settings}{shlex.quote(prompt)}"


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


# ---------- petits outils ----------

def _config_of(config: dict, mission: dict | None) -> dict:
    overrides = ((mission or {}).get("orders") or {}).get("config")
    return merge(config, migrated_capacity(overrides)) if isinstance(overrides, dict) else config


def _project_dir(config: dict) -> str:
    """Le dossier du projet : `project_dir` de la config (posé par la CLI), sinon le dossier courant."""
    return config.get("project_dir") or os.getcwd()
