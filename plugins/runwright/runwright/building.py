"""The issues a queue status triggers, and the launch of what follows (`runwright next`).

The director's status (`proposed`, `ready`, or those `[queue] director` adds) triggers the issue when the `[triggers]`
table names a workflow for it. Deterministic: it picks the workflow by the trigger table (`triggers.route_for`) and
leaves `launch` to guard the capacity.
"""

from typing import NamedTuple

from runwright import (capacity, defects, issue_block, launch as launching, rework, routing, triggers, trust as trusting,
                       writers)
from runwright.blocking_order import in_blocking_order
from runwright.config import REWORK, director_statuses, dock_state, field_names, queue_settings
from runwright.ports.code_host import has_field_value
from runwright.workflow import LAST


def start_next(ports, config: dict, project: str, issues: list[int] | None, caller: str) -> list[str]:
    """Launch or resume what can be; return one line per issue: `resumed <run> at <node>`, `launched <run> (<workflow>:
    <reason>[; <fallback>])`
    (the cell that decided, its layer, and the fallback when the catch-all decided) or `waiting: <reason>`."""
    launching.check_triggers(config)
    numbers = issues if issues else _discovered(ports, config, project, caller)
    return [_start_one(ports, config, project, number, caller) for number in numbers]


class Triggered(NamedTuple):
    """An issue a queue status starts: its status, its route (None if its block is unreadable) and the family of the
    workflow (`building` when it is unknown or the route is: `next` will say why)."""
    issue: object
    status: str
    route: object
    family: str


def triggered_issues(ports, config: dict, project: str) -> list[Triggered]:
    """The open issues in a director's status (`proposed`, `ready`, `[queue] director`) for which the `[triggers]`
    table names a workflow, without a live run. Never raises for an issue: an unreadable block or an unknown workflow
    keeps it.

    Nothing else hides it: an issue that comes back to a director's status (a finished run, a return from the director)
    is a new entry, which the monitor's key (`issue.triggered:<project>#<n>:<status>:<runs of the issue>`) signals
    only once (ADR 0001, decision 3)."""
    families: dict[str, str] = {}
    found = []
    for status in director_statuses(config, capacity.layers_of(config, None)):
        for issue in ports.code_host.issues_with_field(project, queue_settings(config)["field"], status):
            route = _route_or_none(ports, config, project, issue)
            if (route is None or route.workflow) and not ports.store.live_run_for_issue(project, issue.number):
                found.append(Triggered(issue, status, route, _family_of(config, route, families)))
    return found


def waiting_rows(ports, config: dict, project: str, triggered: list[Triggered]) -> list[dict]:
    """Among the triggered issues, those waiting to start, in blocking order (`blocking_order`): `ready`, blocked or
    not, each with the run `next` will give it (`workflow`, `family`, `trust`) and its open `blockers`. A blocker is
    open when the list of open issues holds it: no extra read in a monitor round."""
    ready = queue_settings(config)["ready"]
    still_open = {issue.number: issue for issue in ports.code_host.open_issues(project)}
    started_by_status = {found.issue.number for found in triggered
                         if found.status != queue_settings(config)["proposed"]}
    rows = []
    for found in triggered:
        if found.status != ready:
            continue
        if run := _next_run(ports, config, project, found):
            rows.append({"project": project, "issue": found.issue.number, "title": found.issue.title,
                         "url": found.issue.url, **run,
                         "blockers": [_blocker(ports, config, project, still_open[number], started_by_status)
                                      for number in found.issue.blocked_by if number in still_open]})
    return in_blocking_order(rows)


def _blocker(ports, config: dict, project: str, issue, started_by_status: set) -> dict:
    """An open blocker; `not_ready` when only the director can move it."""
    moves = (issue.number in started_by_status or ports.store.live_run_for_issue(project, issue.number)
             or _in_a_run_s_status(config, issue))
    return {"issue": issue.number, "title": issue.title, "not_ready": not moves}


def _in_a_run_s_status(config: dict, issue) -> bool:
    """`ready`, or a status that follows a run."""
    queue = queue_settings(config)
    return any(queue[name] and has_field_value(issue, queue["field"], queue[name])
               for name in ("ready", "in_progress", "to_approve", "approved", "blocked"))


def _next_run(ports, config: dict, project: str, found: Triggered) -> dict | None:
    """The workflow, family and trust of the parked run `next` will resume, else of the run it will launch; None when
    `next` would start nothing (unreadable block, `rework` without a run to replay)."""
    if parked := launching.resumable_run(ports.store, config, project, found.issue.number):
        return {"workflow": parked["workflow"], "family": parked["family"],
                "trust": _kept_trust(ports, config, project, found.issue, parked)}
    if found.route is None or found.route.workflow == LAST:
        return None
    return {"workflow": found.route.workflow, "family": found.family,
            "trust": _launch_trust(ports, config, project, found.issue)}


def _kept_trust(ports, config: dict, project: str, issue, parked: dict) -> dict | None:
    """The trust a parked run keeps: the level frozen at its launch; None if that level no longer exists."""
    policy = launching.config_of_mission(config, routing.mission_of(ports.store, project, issue))
    try:
        return {"level": trusting.known_level(policy, parked["trust"]), "source": "run"}
    except trusting.TrustError:
        return None


def _launch_trust(ports, config: dict, project: str, issue) -> dict | None:
    """The trust a new run of the issue would start with; None if the level it names does not exist."""
    mission = routing.mission_of(ports.store, project, issue)
    try:
        level, source = trusting.level_and_source(launching.config_of_mission(config, mission), issue, mission)
    except trusting.TrustError:
        return None
    return {"level": level, "source": source}


def attempts(store, project: str, number: int) -> int:
    """How many runs the issue has already had: the key that allows signalling again an issue relaunched after a
    failure."""
    return sum(1 for run in store.runs(project) if run.get("issue") == number)


def _discovered(ports, config: dict, project: str, caller: str) -> list[int]:
    issues = [triggered.issue for triggered in triggered_issues(ports, config, project)]
    mission = ports.store.active_mission(project)
    if mission and caller == mission["captain"]:
        issues = [issue for issue in issues if routing.in_mission(mission, issue)]
    return [issue.number for issue in issues]


def _route_of(ports, config: dict, project: str, issue) -> tuple:
    """The issue's route, where `last` is already the workflow of its last run, and the config that judges it (its
    mission's); raises `ValueError` for an unreadable block."""
    mission = routing.mission_of(ports.store, project, issue)
    policy = launching.config_of_mission(config, mission)
    route = triggers.route_for(issue, policy, capacity.layers_of(config, mission))
    return rework.replayed(ports.store, project, issue.number, route), policy


def _route_or_none(ports, config: dict, project: str, issue):
    try:
        return _route_of(ports, config, project, issue)[0]
    except ValueError:  # unreadable block: the issue is kept, `next` will say why
        return None


def _family_of(config: dict, route, families: dict) -> str:
    """The family of the route's workflow, each name loaded once; `building` when it is unknown or invalid."""
    if route is None or not route.workflow:
        return "building"
    if route.workflow not in families:
        try:
            families[route.workflow] = launching.known_workflow(config, route.workflow).family
        except launching.LaunchRefused:
            families[route.workflow] = "building"
    return families[route.workflow]


def _start_one(ports, config: dict, project: str, number: int, caller: str) -> str:
    try:
        issue = ports.code_host.get_issue(project, number)
        returned = _rework_of(ports, config, project, issue)
        if parked := launching.resumable_run(ports.store, config, project, number):
            return _resume_one(ports, config, parked, caller, returned)
        route, policy = _route_of(ports, config, project, issue)
        if not route.workflow:
            return f"waiting: {project}#{number} {_status_of(policy, issue)}: no trigger starts a workflow ({route.reason})"
        if route.workflow == LAST:
            raise launching.LaunchRefused(f"rework on #{number}: no previous run to rework")
        _check_fallback(route, policy, project, number)
        run_id = launching.launch(ports, config, route.workflow, project, number, caller=caller,
                                  instruction=returned.instruction)
        writers.journal(ports.store, run_id, None, returned.left_out)
        _note_fallback(ports, run_id, route)
        note = _mark_in_progress(ports, config, project, number)
    except launching.LaunchRefused as error:
        return f"waiting: {error}"
    except Exception as error:  # unreadable issue, malformed block
        return f"waiting: cannot start {project}#{number}: {error}"
    warnings = "".join(f"\n  {line}" for line in launching.unread_warnings(ports.store, run_id))
    return f"launched {run_id} ({_label(route)}){note}{warnings}"


def _rework_of(ports, config: dict, project: str, issue) -> rework.Rework:
    """What the director said since the last run, when the issue is in `rework` (whatever the cell); computed before
    the launch, since the new run becomes the last one."""
    if str(issue.fields.get(field_names(config)["status"]) or "").lower() != REWORK:
        return rework.Rework()
    return rework.instruction_after_last_run(ports, project, issue.number)


def _resume_one(ports, config: dict, parked: dict, caller: str, returned: rework.Rework) -> str:
    """The parked run starts again on its node instead of a new run, under the guards of the issue."""
    launching.check_playable(ports, parked["project"], parked["issue"], caller)
    launching.resume(ports, config, parked["id"], returned.instruction)
    writers.journal(ports.store, parked["id"], parked["node"], returned.left_out)
    note = _mark_in_progress(ports, config, parked["project"], parked["issue"])
    return f"resumed {parked['id']} at {parked['node']}{note}"


def _status_of(config: dict, issue) -> str:
    """The issue's status, said as a sentence ("is 'ready'" or "has no status")."""
    status = issue.fields.get(field_names(config)["status"])
    return f"is {status!r}" if status else "has no status"


def _check_fallback(route, config: dict, project: str, number: int) -> None:
    """With `[launch] fallback = "refuse"`, an issue the rule could not route waits."""
    if not route.fallback:
        return
    policy = config.get("launch", {}).get("fallback", "launch")
    if policy == "refuse":
        raise launching.LaunchRefused(f"{project}#{number} has {route.fallback}: set its type or Size, or "
                                      f'`workflow = "..."` in its runwright block ([launch] fallback = "refuse")')
    if policy != "launch":
        raise launching.LaunchRefused(f'unknown [launch] fallback {policy!r}: "launch" or "refuse"')


def _note_fallback(ports, run_id: str, route) -> None:
    """A default choice also reads in the run's journal."""
    if route.fallback:
        ports.store.append(run_id, "workflow_defaulted", None,
                           {"workflow": route.workflow, "reason": route.fallback})


def _label(route) -> str:
    return f"{route.workflow}: {route.reason}" + (f"; {route.fallback}" if route.fallback else "")


def _mark_in_progress(ports, config: dict, project: str, number: int) -> str:
    """Set the queue's `in_progress` value, if the project defines one; the run leaves even if the field refuses."""
    queue = queue_settings(config)
    if not queue["in_progress"]:
        return ""
    try:
        ports.code_host.set_field(project, number, queue["field"], queue["in_progress"])
    except Exception as error:
        return f" (cannot mark it {queue['in_progress']!r}: {error})"
    return ""


# ---------- migrate to the prefixed fields ----------

LEGACY_TRUST = {"autopilot": "full", "assisted": "supervised"}
LEGACY_STATUS = {"review": "to-approve"}
LEGACY_SIZE = {"s": "small", "m": "medium", "l": "large"}
MIGRATED_KEYS = {"size": ("size",), "trust": ("trust", "mode")}  # the block keys each field replaces


def migrate_fields(ports, config: dict, project: str, status_from: str = "Runwright status",
                   mode_from: str = "Mode") -> list[str]:
    """Copy the old fields (and the size and trust of the block) into the `[fields]` fields, open and closed issues,
    then remove from the block what is copied. A field already filled is not overwritten: replayable.

    Refuses outside the dock, or while a run of the project is live. One line per write or failure, then the end."""
    _check_can_migrate(ports, project)
    names = field_names(config)
    _check_targets_exist(ports, project, names)
    lines = []
    for issue in ports.code_host.all_issues(project):
        lines += _migrate_issue(ports, names, issue, project, status_from, mode_from)
    return lines + ["Done."]


def _check_can_migrate(ports, project: str) -> None:
    if not dock_state():
        raise launching.LaunchRefused("dock the machine first (`runwright dock`): a migrated `ready` must launch nothing")
    live = ports.store.runs(project, live_only=True)
    if live:
        raise launching.LaunchRefused(f"{project} has live runs ({', '.join(r['id'] for r in live)}): "
                                      f"migrate once they are finished")


def _check_targets_exist(ports, project: str, names: dict) -> None:
    missing = defects.missing_custom_fields(ports, project, names.values())
    if missing:
        raise launching.LaunchRefused(f"missing issue field(s) {', '.join(missing)}: create them first, "
                                      f"the block would lose what nothing else keeps")


def _migrate_issue(ports, names: dict, issue, project: str, status_from: str, mode_from: str) -> list[str]:
    block = _readable_block(issue)
    lines, kept = [], set()
    for key, value in _legacy_values(issue, block or {}, status_from, mode_from).items():
        if not value or issue.fields.get(names[key]):
            continue
        try:
            ports.code_host.set_field(project, issue.number, names[key], value)
        except Exception as error:  # the value stays in the block: a replay will take it again
            kept.add(key)
            lines.append(f"#{issue.number}: cannot set {names[key]} = {value}: {error}")
        else:
            lines.append(f"#{issue.number}: {names[key]} = {value}")
    return lines + _lighten_block(ports, project, issue, block, kept)


def _legacy_values(issue, block: dict, status_from: str, mode_from: str) -> dict:
    status = issue.fields.get(status_from)
    size = issue.fields.get("Size") or block.get("size")
    trust = issue.fields.get("Trust") or issue.fields.get(mode_from) or block.get("trust") or block.get("mode")
    return {"status": LEGACY_STATUS.get(status, status),
            "size": LEGACY_SIZE.get(str(size).lower(), str(size).lower()) if size else None,
            "trust": LEGACY_TRUST.get(str(trust).lower(), str(trust).lower()) if trust else None}


def _readable_block(issue) -> dict | None:
    try:
        return issue_block.read(issue.body)
    except ValueError:
        return None


def _lighten_block(ports, project: str, issue, block: dict | None, kept: set) -> list[str]:
    if block is None:
        return [f"#{issue.number}: unreadable runwright block, left as is"]
    dropped = {name for key, names in MIGRATED_KEYS.items() if key not in kept for name in names if name in block}
    if not dropped:
        return []
    rest = {key: value for key, value in block.items() if key not in dropped}
    ports.code_host.edit_body(project, issue.number, issue_block.write(issue.body, rest))
    return [f"#{issue.number}: removed {', '.join(sorted(dropped))} from its block"]
