"""The launch command: capacity, owner, *Blocked by*, then the run in its terminal; the missions.

Refusals raise `LaunchRefused` with the reason, in English: an agent reads it and waits, it does not work around it
(docs/architecture.md §8, vision §2 and §4).
"""

import os
import re
import secrets
import shlex
import sys
import tomllib
from dataclasses import asdict
from datetime import UTC, datetime

from runwright import actions, capacity, escalations, instructions, machine, named, quota, routing, scope, specs, tool_trust, triggers, trust as trusting, workflow as workflows, workspace, writers
from runwright.config import dock_state, merge, migrated_capacity, plugin_version, project_config, project_name, registered_dir, registry_aliases, upgrade_lock
from runwright.engine import Ports, RunState

# also accepts the adze tag
ORDERS_BLOCK = re.compile(r"```toml[ \t]+#[ \t]*(?:runwright|adze)[ \t]*\n(.*?)```", re.DOTALL)
MISSION_TYPE = "Mission"  # the issue type of a mission (ADR 0008)
RESUMED = ("This run was parked and is resumed: the worktree already holds the previous attempt's work; "
           "read git log and git status, then continue")


class LaunchRefused(Exception):
    """A refused launch (or mission); the message is the reason, in English."""


# ---------- launch a run ----------

def launch(ports: Ports, config: dict, workflow: str, project: str, issue: int | None = None,
           request: str | None = None, trust: str | None = None, caller: str = "first-mate",
           gates: dict | None = None, instruction: str | None = None, more_issues: tuple[int, ...] = ()) -> str:
    """Check everything, create the run, open it in a terminal; return the run id.

    `trust` and `gates` (the launcher) may only tighten what the config, the mission and the issue say;
    `instruction` goes to the workflow's first worker; `more_issues` are the other issues of a shaping on several."""
    _check_not_upgrading()
    _check_not_docked()
    flow = known_workflow(config, workflow)
    _check_input(flow, issue, request, more_issues)
    item = _read_issue(ports, project, issue)
    others = _read_more_issues(ports, project, more_issues)
    request, left_out = _request_of(ports, project, flow, [item, *others], request)
    _check_not_already_played(ports, project, issue)
    _check_not_parked(ports, config, project, issue)
    _check_not_blocked(ports, project, item)
    owner = _check_owner(ports, project, item, caller)
    mission = ports.store.active_mission(project) if owner.startswith("captain:") else None
    _check_workflow_allowed(flow, mission, caller)
    _check_budget(mission)
    config = _config_of(config, mission)
    check_triggers(config, mission)
    _check_trusted(ports, config, project)
    _check_capacity(ports, config, flow, project, mission)
    state = _new_state(ports, config, flow, project, item, request, mission, trust, gates, owner)
    _brief_first_workers(state, flow, instruction)
    _start(ports, config, state, flow)
    writers.journal(ports.store, state.id, None, left_out)
    _open_terminal(ports, config, state)
    return state.id


def resume(ports: Ports, config: dict, run_id: str, instruction: str | None = None) -> str:
    """Resume a parked or `failed` run: bring it back to life on its node, then open it in a terminal; return the id.

    `instruction` goes to the worker of the resumed node."""
    _check_not_upgrading()
    _check_not_docked()
    check_triggers(config)
    return _resume(ports, config, _known_run(ports, run_id), instruction)


def check_playable(ports: Ports, project: str, issue: int, caller: str) -> None:
    """The guards of `launch` on the issue itself, for `next` when it resumes: open, and `caller`'s."""
    _check_owner(ports, project, _read_issue(ports, project, issue), caller)


def relaunch_parked(ports: Ports, config: dict, run_id: str) -> str:
    """The resume of `sail`: a run that `dock --park-gated` parked, in its project's folder; return the id."""
    _check_not_upgrading()
    state = _known_run(ports, run_id)
    if state.status != "parked":
        raise LaunchRefused(f"run {run_id} is {state.status}, not parked")
    folder = registered_dir(state.project, config) or state.context.get("repo_path") or _project_dir(config)
    settings = {**project_config(state.project, config), "project_dir": folder}
    check_triggers(settings)
    return _resume(ports, settings, state)


def abandon(ports: Ports, run_id: str, by: str) -> list[str]:
    """Give up a parked or `failed` run, or an open interactive shaping: stop its workers, remove its worktrees, close
    its window, mark it; return the report, in English.

    The remote branch and the PR stay: they are named, not touched."""
    state = _known_run(ports, run_id)
    _check_abandonable(state)
    _, still_there = stop_workers(ports, state.id)  # first: a crashed run left them at work in the worktrees
    removed, left_over = _remove_worktrees(ports, state)
    _close_terminal(ports, state)
    state.context["abandoned"] = {"by": by, "at": datetime.now(UTC).isoformat(timespec="seconds")}
    if state.status == "running":  # an interactive shaping: no engine will finish it
        state.status = "parked"
    ports.store.save_run(asdict(state))
    ports.store.append(state.id, "run_abandoned", state.node, {"by": by, "removed": removed})
    return [f"Abandoned run {state.id}: removed {len(removed)} worktree(s)",
            *(f"worker {worker} not stopped: {error}" for worker, error in still_there.items()), *left_over, *_branches_kept(state),
            *_prs_left_open(ports, state)]


def stop_workers(ports: Ports, run_id: str, awaited: set[str] = frozenset()) -> tuple[list[str], dict[str, str]]:
    """Stop all the workers the run ever started, report given or not, but the `awaited` ones; return those stopped, and
    why each other one could not be: it does not keep the rest from being stopped."""
    stopped, failed = [], {}
    for worker in dict.fromkeys(event["data"]["worker"] for event in ports.store.events(run_id, "worker_started")):
        if worker in awaited:
            continue
        try:
            ports.sessions.stop_worker(worker)
            stopped.append(worker)
        except Exception as error:
            failed[worker] = str(error)
    return stopped, failed


def stop_lost_workers(ports: Ports, state: RunState) -> None:
    """Before a run plays again: a worker it started and no longer awaits (its process died before noting it) would go on
    in the same worktree beside the next one."""
    waiting = state.waiting or {}
    awaited = [*waiting.get("units", []), waiting.get("consult")]
    awaited += [unit.get("relay") for unit in waiting.get("units", [])]
    _, still_there = stop_workers(ports, state.id, {each["worker"] for each in awaited if each})
    for worker, error in still_there.items():
        print(f"warning: worker {worker} not stopped: {error}", file=sys.stderr)


def resume_refusal(state: RunState, config: dict) -> str | None:
    """Why this run cannot be resumed, whatever the moment (in English); None if it can.

    `config` is its project's. The capacity, which changes from one moment to another, is not part of it."""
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
    """The refusal of a run its workflow has ended: the last finished node is the one it is on, and leads to `park`.

    A `park` from a gate or a remedy writes nothing in the history for the current node."""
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
    """Remove the worktree of each repo of the run; return the removed paths and one report line per path that stayed.

    The state is written after each one; a failure does not stop the following ones and leaves its path in the state."""
    removed, left_over = [], []
    for slot in (state.context.get("repos") or {}).values():
        path = slot.get("worktree")
        if not path:
            continue
        if kept := actions.why_kept(ports, state, path):
            left_over.append(f"worktree {path} kept: {kept}")
        elif error := _try_to_remove(ports, path):
            left_over.append(f"worktree {path} not removed: {error}")
            continue
        else:
            removed.append(path)
        del slot["worktree"]
        ports.store.save_run(asdict(state))
    return removed, left_over


def _try_to_remove(ports: Ports, path: str) -> str | None:
    """Remove the worktree; the reason when it cannot be."""
    try:
        ports.worktrees.remove(path)
    except Exception as error:
        return str(error) or type(error).__name__
    return None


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
    """A PR we cannot read is named: better to report it wrongly than to forget it."""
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
    _check_trusted(ports, config, state.project)
    _check_capacity(ports, _config_of(config, mission), flow, state.project, mission)
    _prepare(ports, config, state, flow, instruction)
    revive(ports, state)
    _open_terminal(ports, config, state)
    return state.id


def _prepare(ports: Ports, config: dict, state: RunState, flow, instruction: str | None) -> None:
    """What to change in the state before bringing it back to life."""
    node = flow.nodes[state.node]
    _leave_a_taken_slot(ports, config, state)
    _ask_instead_of_parking(ports, state, node)
    _fresh_exchanges(state)
    _brief_workers(state, node, [RESUMED if state.status == "parked" else None, instruction])


def _leave_a_taken_slot(ports: Ports, config: dict, state: RunState) -> None:
    """A live run may have taken the slot this run had freed: it then takes the smallest free one."""
    live = ports.store.runs(state.project, live_only=True)
    if state.context.get("slot") in {run["context"].get("slot") for run in live}:
        state.context.update(_port_range(ports, config, state.project))


def _ask_instead_of_parking(ports: Ports, state: RunState, node) -> None:
    """A gate at `park` would park the resumed run again at once: its policy is tightened to `ask`."""
    if node.kind != "gate" or (state.gates.get(node.target) or state.gates.get("*", "ask")) != "park":
        return
    state.gates = trusting.tighten(state.gates, {node.target: "ask"})
    ports.store.append(state.id, "gates", node.name, {"gates": state.gates})


def _fresh_exchanges(state: RunState) -> None:
    """A resume is a new start of the node: each current unit gets all its question rounds back."""
    for unit in (state.waiting or {}).get("units", []):
        unit["rounds"] = 0


def _brief_workers(state: RunState, node, parts: list[str]) -> None:
    """File the instruction for the workers of the node (its branches if it is parallel), after the one already
    waiting."""
    names = node.target if node.kind == "parallel" else [node.name] if node.kind == "role" else []
    given = [part for part in parts if part]
    for name in names if given else []:
        pending = state.context.setdefault("instructions", {})
        pending[name] = "\n".join(part for part in [pending.get(name), *given] if part)


def _brief_first_workers(state: RunState, flow, instruction: str | None) -> None:
    """File the instruction for the workflow's first worker: we follow the `ok` of the actions from the start up to a
    role or branches; a workflow that reaches none does not keep it."""
    node = flow.nodes[flow.start]
    for _ in flow.nodes:
        if node.kind != "action":
            _brief_workers(state, node, [instruction])
            return
        node = flow.nodes.get(node.on["ok"].next) if "ok" in node.on else None
        if node is None:
            return


def resumable_run(store, config: dict, project: str, issue: int) -> dict | None:
    """The issue's last run when it is parked and can be resumed; `config` is the project's."""
    runs = [run for run in store.runs(project) if run.get("issue") == issue]
    if not runs or runs[-1]["status"] != "parked":
        return None
    return None if resume_refusal(RunState(**store.load_run(runs[-1]["id"])), config) else runs[-1]


def revive(ports: Ports, state: RunState) -> None:
    """Put a `failed` or parked run back on the node it was on, without replaying past nodes; send a gate's escalation
    again.

    An abandoned run no longer has its worktrees: it is refused."""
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
    """The config of a mission: the current config, covered by the `[config]` block of its orders."""
    return _config_of(config, mission)


# ---------- the missions ----------

def start_mission(ports: Ports, config: dict, project: str, issue: int) -> str:
    """Read the orders of the Mission issue, launch the captain, record the mission; return the mission id."""
    _check_no_active_mission(ports, project)
    found, orders = _read_orders(ports, project, issue)
    mission = _new_mission(ports, project, found, orders)
    _open_captain_or_refuse(ports, config, mission)
    ports.store.save_mission(mission)
    return mission["id"]


def mission_report(ports: Ports, project: str, issue: int | None, text: str) -> str:
    """File the captain's report in the database (the dashboard displays it); return the mission id.
    Without `issue`: the project's active mission."""
    mission = _known_mission(ports, project, issue)
    mission["report"] = text
    ports.store.save_mission(mission)
    return mission["id"]


def reload_mission(ports: Ports, project: str, issue: int, caller: str) -> list[str]:
    """Read the orders of the Mission issue again into the active mission and tell its captain; return the changed keys."""
    mission = _known_mission(ports, project, issue)
    _check_active(mission)
    found, orders = _read_orders(ports, project, issue)
    changed = _changed_keys(mission["orders"], orders)
    issues = _items(ports, mission)
    ports.store.save_mission({**mission, "title": found.title, "orders": orders,
                              "budget_usd": orders.get("budget_usd"), "issues": issues})
    if changed and caller != mission["captain"]:
        _notify_captain(ports, mission, changed, caller)
    return changed


def add_to_mission(ports: Ports, project: str, issue: int, numbers: list[int],
                   milestone: str | None = None) -> list[tuple[int, str | None]]:
    """Make each issue (and each open issue of `milestone`, to migrate a legacy mission) a sub-issue of the Mission
    issue; return `(number, error)` for each, the error being None when it went in. An active mission notes its items."""
    found = _mission_issue(ports, project, issue)
    if milestone:
        numbers = [*numbers, *(item.number for item in ports.code_host.milestone_issues(project, milestone)
                               if item.state == "open")]
    added = [(number, _add_sub_issue(ports, project, issue, number)) for number in numbers]
    mission = ports.store.mission(mission_id(project, found.number))
    if mission and mission["status"] == "active":
        record_mission_issues(ports, mission)
    return added


def record_mission_issues(ports: Ports, mission: dict) -> bool:
    """Read again the items of the mission; only save it (and return true) if the list changed.

    The mission is read again after GitHub: only its list changes, not what a command wrote in the meantime."""
    issues = _items(ports, mission)
    current = ports.store.mission(mission["id"])
    mission["issues"] = issues
    if issues == current.get("issues"):
        return False
    ports.store.save_mission({**current, "issues": issues})
    return True


def close_mission(ports: Ports, project: str, issue: int | None, announce=lambda mission_id: None) -> None:
    """Close the active mission and remove its captain: the project can host another. `announce(mission id)` says the
    closing before the captain's terminal closes (the captain may call it from that terminal). Without `issue`: the
    project's active mission, which is how a legacy (milestone) mission is closed."""
    mission = _known_mission(ports, project, issue)
    if mission["status"] != "active":
        raise LaunchRefused(f"mission {mission['id']} is already {mission['status']}")
    mission["status"] = "closed"
    ports.store.save_mission(mission)
    machine.retire_agent(ports, mission["captain"], lambda: announce(mission["id"]))


def mission_id(project: str, issue: int) -> str:
    return f"{project}#{issue}"


def captain_address(project: str, issue: int) -> str:
    return f"captain:{project}:{issue}"


def mission_name(mission: dict) -> str:
    """What names a mission: the title of its issue, else the milestone of a legacy mission."""
    return mission.get("title") or mission.get("milestone") or mission["id"]


# ---------- the checks of a launch ----------

def check_triggers(config: dict, mission: dict | None = None) -> None:
    """Refuse a wrong `[triggers]` table (or a leftover of `[launch.by_type]`) in a layer of the config."""
    try:
        triggers.check(config, capacity.layers_of(config, mission))
    except triggers.TriggerError as error:
        raise LaunchRefused(str(error)) from error


def _check_trusted(ports: Ports, config: dict, project: str) -> None:
    """A worker would stop on its tool's question: each tool must trust each repository; `unknown` refuses nothing."""
    for cli, repo, path in tool_trust.required({**config, "project_dir": _project_dir(config)}):
        if ports.sessions.trusts(cli, path) == tool_trust.UNTRUSTED:
            if not os.path.isdir(path):
                raise LaunchRefused(f"the repository {repo} is not at {path}: clone it there, or correct its `path` in "
                                    ".runwright/config.toml")
            raise LaunchRefused(f"{cli} does not trust {path} yet: run `runwright trust --project "
                                f"{registry_aliases(config).get(project, project)}` and answer its question")


def known_workflow(config: dict, name: str):
    """The project's workflow of that name, loaded and validated; refuse an unknown name or an invalid workflow."""
    found = workflows.discover(_project_dir(config))
    if name not in found:
        raise LaunchRefused(f"unknown workflow {name!r}; known workflows: {', '.join(sorted(found))}"
                            f"{workflows.removed_note(name)}")
    try:
        return workflows.load(found[name], roles=set(config.get("roles", {})), actions=set(actions.registry(config)))
    except workflows.WorkflowError as error:
        raise LaunchRefused(f"workflow {name!r} is invalid: {error}") from error


def _check_not_upgrading() -> None:
    """During `runwright upgrade`, the code changes underfoot: no run leaves before the end."""
    if upgrade_lock().exists():
        raise LaunchRefused(f"runwright is being upgraded ({upgrade_lock()} exists): launch again once it is done")


def _check_not_docked() -> None:
    """At the dock (`runwright dock`): nothing new leaves, the live runs finish."""
    dock = dock_state()
    if dock:
        raise LaunchRefused(f"docking: upgrade pending (machine {dock['state']} since {dock['at']}, by {dock['by']}): "
                            f"launch again once it sails (runwright sail, or after runwright upgrade)")


def _check_input(flow, issue: int | None, request: str | None, more_issues: tuple[int, ...] = ()) -> None:
    if more_issues and flow.input != "issue_or_request":
        raise LaunchRefused(f"workflow {flow.name!r} plays one issue: pass a single --issue")
    if flow.input == "issue_or_request" and issue is None and not request:
        raise LaunchRefused(f"workflow {flow.name!r} plays an issue or a request: pass --issue N or --request \"...\"")
    if flow.input == "issue" and issue is None:
        raise LaunchRefused(f"workflow {flow.name!r} plays an issue: pass --issue N")
    if flow.input == "request" and not request:
        raise LaunchRefused(f"workflow {flow.name!r} plays a request: pass --request \"...\"")


def _read_more_issues(ports: Ports, project: str, numbers: tuple[int, ...]) -> list:
    issues = []
    for number in numbers:
        issues.append(_read_issue(ports, project, number))
        _check_not_already_played(ports, project, number)
    return issues


def _request_of(ports: Ports, project: str, flow, items: list, request: str | None) -> tuple[str | None, list]:
    """A workflow that plays an issue or a request starts, on issues, from their titles, bodies and the comments of those
    who can write; the director's words complete them. Also return the comments left out, for the journal."""
    if flow.input != "issue_or_request" or items == [None]:
        return request, []
    parts, left_out = [], []
    for item in items:
        text, refused = _issue_text(ports, project, item)
        parts.append(text)
        left_out += refused
    if request:
        parts.append(f"## Director's words\n\n{request}")
    return "\n\n".join(parts), left_out


def _issue_text(ports: Ports, project: str, item) -> tuple[str, list]:
    kind = f" ({item.type})" if item.type else ""
    parts = [f"## #{item.number} {item.title}{kind}\n\n{item.body}".strip()]
    comments, left_out = writers.split(ports.code_host, project, ports.code_host.issue_comments(project, item.number))
    for comment in comments:
        parts.append(f"### Comment by {comment.author} ({comment.created_at})\n\n{comment.body}".strip())
    return "\n\n".join(parts), left_out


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
    """Return the owner; refuse a caller other than them (vision §4: one issue, a single owner)."""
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
    """An issue has the owner of its mission; a run without an issue launched by the active captain joins their
    mission."""
    if item is None:
        return caller if mission and caller == mission["captain"] else routing.FIRST_MATE
    return routing.owner_of(ports.store, ports.code_host, project, item.number)


def _check_workflow_allowed(flow, mission: dict | None, caller: str) -> None:
    allowed = _allowed_workflows(mission)
    if caller.startswith("captain:") and allowed and flow.name not in allowed:
        raise LaunchRefused(f"workflow {flow.name!r} is not allowed by the mission's orders "
                            f"(allowed: {', '.join(allowed)})")


def _check_budget(mission: dict | None) -> None:
    """A mission that has spent its budget launches nothing more: its captain reports it to the director."""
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


# ---------- create and open the run ----------

def _new_state(ports: Ports, config: dict, flow, project: str, item, request: str | None, mission: dict | None,
               launcher_trust: str | None, launcher_gates: dict | None, owner: str) -> RunState:
    issue = item.number if item else None
    try:
        level = trusting.level_of(config, item, mission)
        gates = trusting.gates_for(flow, level, config, item, launcher_trust, launcher_gates)
        level = trusting.level_in_force(config, level, launcher_trust)
    except ValueError as error:  # unknown level or policy, unreadable issue block
        raise LaunchRefused(f"{error}" + (f" (in {project}#{issue})" if issue else "")) from error
    return RunState(id=_run_id(flow.name, issue), workflow=flow.name, family=flow.family, project=project,
                    issue=issue, request=request, mission=mission["id"] if mission else None, trust=level,
                    owner=owner, gates=gates, context={"repo_path": _project_dir(config), **_port_range(ports, config, project),
                                          **({"title": item.title} if item else {}), **_specs_of(config, flow)})


def _specs_of(config: dict, flow) -> dict:
    """Where a shaping writes its specs, for the prompts of its roles; a building writes none."""
    if flow.family != "shaping":
        return {}
    if refusal := specs.refusal(config):
        raise LaunchRefused(refusal)
    return {"specs": specs.root(config)}


def _port_range(ports: Ports, config: dict, project: str) -> dict:
    """The smallest slot no live run of the project holds, and the port range that goes with it."""
    taken = {run["context"].get("slot") for run in ports.store.runs(project, live_only=True)}
    slot = next(number for number in range(len(taken) + 1) if number not in taken)
    size = config["runs"]["ports_per_run"]
    return {"slot": slot, "port_base": config["runs"]["port_base"] + slot * size, "ports_per_run": size}


def _run_id(workflow: str, issue: int | None) -> str:
    return f"{workflow}-{'req' if issue is None else issue}-{secrets.token_hex(2)}"


def _start(ports: Ports, config: dict, state: RunState, flow) -> None:
    """What the engine would do on its first round: the run is saved on its first node, ready for `runwright run`."""
    state.node = flow.start
    state.passes[flow.start] = 1
    fingerprint = instructions.fingerprint(ports.store, config)
    unread = [finding for finding, _ in named.problems(config, agents=False)]
    ports.store.save_run(asdict(state))
    ports.store.append(state.id, "run_started", None, {"workflow": state.workflow, "trust": state.trust,
                                                       "gates": state.gates, "version": plugin_version(),
                                                       "launched": True, "instructions": fingerprint,
                                                       **({"unread": unread} if unread else {})})


def unread_warnings(store, run_id: str) -> list[str]:
    """What the roles of a run could not read of the rules and skills their config names, as its launch journaled it."""
    started = store.events(run_id, "run_started")
    return [f"warning: {line}" for line in (started[0]["data"].get("unread") or [])] if started else []


def _open_terminal(ports: Ports, config: dict, state: RunState) -> None:
    _close_terminal(ports, state)  # a resumed run: the window of its former attempt kept its last screen
    try:
        terminal = ports.sessions.open_terminal(f"run {state.id}", f"runwright run {state.id}", _project_dir(config),
                                                project_name(state.project, config))
    except Exception as error:
        state.status = "failed"
        ports.store.save_run(asdict(state))
        ports.store.append(state.id, "run_finished", state.node, {"status": "failed", "error": str(error)})
        raise LaunchRefused(f"could not open the terminal of run {state.id}: {error}") from error
    state.context["terminal"] = terminal
    ports.store.save_run(asdict(state))
    ports.store.set_run_process(state.id, None, terminal)


def _close_terminal(ports: Ports, state: RunState) -> None:
    machine.close_terminal_if_any(ports, f"run {state.id}", state.context.get("terminal") or "")


# ---------- the details of a mission ----------

def _check_no_active_mission(ports: Ports, project: str) -> None:
    active = ports.store.active_mission(project)
    if active:
        raise LaunchRefused(f"{project} already has the active mission {active['id']}: close it first")


def _check_active(mission: dict) -> None:
    if mission["status"] != "active":
        raise LaunchRefused(f"mission {mission['id']} is {mission['status']}, not active")


def _mission_issue(ports: Ports, project: str, number: int):
    try:
        found = ports.code_host.get_issue(project, number)
    except Exception as error:
        raise LaunchRefused(f"issue #{number} not found in {project}") from error
    if found.type != MISSION_TYPE:
        raise LaunchRefused(f"issue #{number} is a {found.type}, not a {MISSION_TYPE}")
    return found


def _add_sub_issue(ports: Ports, project: str, parent: int, child: int) -> str | None:
    try:
        ports.code_host.add_sub_issue(project, parent, child)
    except Exception as error:
        return " ".join(str(error).split())
    return None


def _read_orders(ports: Ports, project: str, number: int) -> tuple:
    """The Mission issue and the orders of its block."""
    found = _mission_issue(ports, project, number)
    if found.state != "open":
        raise LaunchRefused(f"issue #{number} is {found.state}: a mission needs an open Mission issue")
    block = ORDERS_BLOCK.search(found.body or "")
    if block is None:
        raise LaunchRefused(f"issue #{number} has no orders: add a ```toml # runwright block to its body")
    try:
        orders = tomllib.loads(block.group(1))
    except tomllib.TOMLDecodeError as error:
        raise LaunchRefused(f"the orders of issue #{number} are not valid TOML: {error}") from error
    if not orders.get("objective"):
        raise LaunchRefused(f"the orders of issue #{number} need an `objective`")
    _check_orders_capacity(orders)
    return found, orders


def _check_orders_capacity(orders: dict) -> None:
    """Refuse early, at `mission start` and at `reload`, orders that touch the machine's ceiling."""
    wrong = capacity.misplaced_ceilings(capacity.mission_layers({"orders": orders}))
    if wrong:
        raise LaunchRefused(wrong[0])


def _new_mission(ports: Ports, project: str, found, orders: dict) -> dict:
    mission = {"id": mission_id(project, found.number), "project": project, "issue": found.number,
               "title": found.title, "captain": captain_address(project, found.number), "status": "active",
               "orders": orders, "budget_usd": orders.get("budget_usd"), "spent_usd": 0.0, "report": None}
    return {**mission, "issues": _first_items(ports, mission)}


def _first_items(ports: Ports, mission: dict) -> list[dict]:
    """At start, a failing read refuses nothing: the monitor's probe will fill the list."""
    try:
        return _items(ports, mission)
    except Exception:
        return []


def _items(ports: Ports, mission: dict) -> list[dict]:
    """The items of a mission: its sub-issues, in GitHub's order."""
    return [{"number": issue.number, "title": issue.title, "state": issue.state, "blocked_by": list(issue.blocked_by)}
            for issue in ports.code_host.sub_issues(mission["project"], mission["issue"])]


def _changed_keys(old: dict, new: dict) -> list[str]:
    """The top-level keys of the orders that were added, removed or changed."""
    return sorted(key for key in old.keys() | new.keys() if old.get(key) != new.get(key))


def _notify_captain(ports: Ports, mission: dict, changed: list[str], caller: str) -> None:
    body = {"fact": "mission.orders_reloaded", "subject": f"mission {mission['id']}",
            "detail": {"mission": mission["id"], "changed": changed, "by": caller}}
    ports.mail.send(mission["captain"], "fact", body, caller)


def _open_captain_or_refuse(ports: Ports, config: dict, mission: dict) -> None:
    """A mission only exists with its captain: a failing port refuses the start, nothing is recorded."""
    try:
        _open_captain(ports, config, mission)
    except Exception as error:
        reason = " ".join(str(error).split())  # the refusal holds on one line
        raise LaunchRefused(f"could not open the captain of mission {mission['id']}: {reason}") from error


def _open_captain(ports: Ports, config: dict, mission: dict) -> None:
    address, model = mission["captain"], config.get("agents", {}).get("captain", {}).get("model", "")
    command = captain_command(mission, model, machine.remote_control(config))
    terminal = ports.sessions.open_terminal(f"captain {mission_name(mission)}", command, _project_dir(config),
                                            project_name(mission["project"], config), cli=machine.AGENT_CLI, model=model)
    ports.store.save_agent(address, terminal, "running", model)


def captain_command(mission: dict, model: str, remote: bool = True) -> str:
    prompt = (f"Load the skill /runwright:captain. You are the captain of mission {mission['id']}: "
              f"project {mission['project']}, Mission issue #{mission['issue']} ({mission['title']!r}). "
              f"Your mailbox address is {mission['captain']}. Read your orders in the block of Mission issue "
              f"#{mission['issue']}, then distribute its sub-issues.")
    model_option = f"--model {shlex.quote(model)} " if model else ""
    settings = f"--settings {shlex.quote(quota.SETTINGS)} "  # its statusline notes Claude's quota
    remote_option = f"--remote-control {shlex.quote(mission['captain'])} " if remote else ""
    return (f"RUNWRIGHT_CALLER={shlex.quote(mission['captain'])} {machine.AGENT_CLI} {model_option}{remote_option}{settings}"
            f"{shlex.quote(prompt)}")


def _known_mission(ports: Ports, project: str, issue: int | None) -> dict:
    if issue is None:
        mission = ports.store.active_mission(project)
        if mission is None:
            raise LaunchRefused(f"{project} has no active mission")
        return mission
    mission = ports.store.mission(mission_id(project, issue))
    if mission is None:
        raise LaunchRefused(f"no mission {mission_id(project, issue)}: start it first")
    return mission


def _known_run(ports: Ports, run_id: str) -> RunState:
    saved = ports.store.load_run(run_id)
    if saved is None:
        raise LaunchRefused(f"unknown run {run_id!r}")
    return RunState(**saved)


# ---------- small tools ----------

def _config_of(config: dict, mission: dict | None) -> dict:
    overrides = ((mission or {}).get("orders") or {}).get("config")
    return merge(config, migrated_capacity(overrides)) if isinstance(overrides, dict) else config


def _project_dir(config: dict) -> str:
    """The project's folder: `project_dir` of the config (set by the CLI), else the current folder."""
    return config.get("project_dir") or os.getcwd()
