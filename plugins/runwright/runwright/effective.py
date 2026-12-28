"""`runwright config --effective`: the effective config, layer by layer. Read-only.

A reader for the CLI, outside the run. It displays every value: the config holds no secret today, a future key that
held one (a token) should be masked here.

    layered(project_dir, mission) -> list[Entry]
    render(entries) -> list[str]
    launch_view(ports, config, project, number) -> list[str]
"""

import json
from dataclasses import dataclass, field

from runwright import capacity, config as configs, launch as launching, routing, triggers, trust as trusting

TIGHTEN_NOTE = "A launcher's --trust/--gate can only tighten these."
NOT_LISTED = ("projects", "project_dir")  # the machine's plumbing, and the folder already said in the title


class LaunchViewError(Exception):
    """A launch view that stops; `lines` holds what could be resolved, the message is in English."""

    def __init__(self, message: str, lines: list[str] | None = None):
        super().__init__(message)
        self.lines = lines or []


@dataclass
class Entry:
    key: str
    value: object
    layer: str
    overridden: list = field(default_factory=list)  # (layer, value), from strongest to weakest


def layered(project_dir: str, mission: dict | None) -> list[Entry]:
    """Each leaf key of the effective config, sorted, with the layer that gives it and those it covers."""
    files = configs.layers(project_dir)
    stack = files + [("derived", _derived(files, project_dir))] + _mission_layer(mission)
    effective = _with_director_statuses(_merged(stack), files)
    leaves = _leaves({key: value for key, value in effective.items() if key not in NOT_LISTED})
    return sorted((_entry(path, value, stack) for path, value in leaves), key=lambda entry: entry.key)


def render(entries: list[Entry]) -> list[str]:
    """One line per key, in columns: key, value, layer, then the covered values."""
    rows = [(entry.key, _shown(entry.value), entry.layer, _overrides(entry)) for entry in entries]
    widths = [max((len(row[column]) for row in rows), default=0) for column in range(3)]
    return ["  ".join([*(cell.ljust(width) for cell, width in zip(row, widths)), row[3]]).rstrip() for row in rows]


def launch_view(ports, config: dict, project: str, number: int) -> list[str]:
    """What a launch of the issue would resolve (workflow, trust, gates) and why; if a run plays it, what that run has
    frozen, recomputing nothing."""
    live = ports.store.live_run_for_issue(project, number)
    if live:
        return _frozen_lines(live)
    issue = _read_issue(ports, project, number)
    mission = routing.mission_of(ports.store, project, issue)
    layers = capacity.layers_of(config, mission)
    config = launching.config_of_mission(config, mission)
    try:
        triggers.check(config, layers)
        route = triggers.route_for(issue, config, layers)
        level, level_reason = trusting.level_and_reason(config, issue, mission)
    except ValueError as error:  # wrong table (TriggerError), unreadable block, unknown level
        raise LaunchViewError(str(error)) from error
    head = [f"Launch of {project}#{number}", _workflow_line(route),
            f"trust  {level}  {_with_layer(level_reason, config, mission)}"]
    if not route.workflow:  # no cell starts anything: neither workflow nor gates
        return head
    try:
        flow = launching.known_workflow(config, route.workflow)
        gates = _gate_lines(config, flow, level, issue)
    except (launching.LaunchRefused, ValueError) as error:  # unknown or invalid workflow, unknown policy
        raise LaunchViewError(str(error), head) from error
    return head + gates + [TIGHTEN_NOTE]


# ---------- details ----------

def _merged(stack: list) -> dict:
    merged = {}
    for _, values in stack:
        merged = configs.merge(merged, values)
    return merged


def _with_director_statuses(effective: dict, files: list) -> dict:
    """The `queue.director` list one reads is that of the director's statuses: each layer adds to it, none replaces."""
    if isinstance(effective.get("queue"), dict):
        effective["queue"]["director"] = configs.director_statuses(effective, files)
    return effective


def _derived(files: list, project_dir: str) -> dict:
    """What `load_config` completes from the project's folder: the keys the files do not give."""
    given = _merged(files)
    completed = configs.with_project_defaults(given, project_dir)
    return {key: value for key, value in completed.items() if value != given.get(key)}


def _mission_layer(mission: dict | None) -> list[tuple[str, dict]]:
    """The `[config]` of the mission's orders, as `launch` applies it."""
    overrides = ((mission or {}).get("orders") or {}).get("config")
    if not isinstance(overrides, dict):
        return []
    return [(f"mission {mission['id']}", configs.migrated_capacity(overrides))]


def _read_issue(ports, project: str, number: int):
    try:
        return ports.code_host.get_issue(project, number)
    except Exception as error:  # each adapter has its errors
        raise LaunchViewError(f"cannot read {project}#{number}: {error}") from error


def _frozen_lines(run: dict) -> list[str]:
    gates = [f"gate {gate}  {policy}  frozen" for gate, policy in run["gates"].items()]
    return [f"Run {run['id']} ({run['status']}) froze at its launch:", f"workflow  {run['workflow']}  frozen",
            f"trust  {run['trust']}  frozen", *gates]


def _workflow_line(route) -> str:
    """`workflow  <wf>  (<reason>[; <fallback>])`; `none` when nothing starts."""
    detail = route.reason + (f"; {route.fallback}" if route.fallback else "")
    return f"workflow  {route.workflow or 'none'}  ({detail})"


def _with_layer(reason: str, config: dict, mission: dict | None) -> str:
    """`trust.default` also says which layer it comes from."""
    if reason != "trust.default":
        return reason
    entries = layered(config["project_dir"], mission)
    return f"{reason} ({next(entry.layer for entry in entries if entry.key == reason)})"


def _gate_lines(config: dict, flow, level: str, issue) -> list[str]:
    gates = trusting.gates_for(flow, level, config, issue)
    overridden = trusting.issue_overrides(issue, gates)
    return [f"gate {gate}  {policy}  {'issue block gates' if gate in overridden else f'trust.{level}'}"
            for gate, policy in gates.items()]


def _leaves(table: dict, prefix: tuple = ()):
    """The (path, value) of a table: tables are walked, everything else is a leaf."""
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _leaves(value, (*prefix, key))
        else:
            yield (*prefix, key), value


def _entry(path: tuple, value, stack: list) -> Entry:
    holders = [(name, held[0]) for name, values in reversed(stack) if (held := _held(values, path))]
    return Entry(".".join(path), value, holders[0][0], holders[1:])


def _held(values: dict, path: tuple) -> tuple:
    """What a layer says of a path, as a one-element tuple; empty if it says nothing.

    A simple value set higher on the path counts: a stronger layer replaced it with a table."""
    for key in path:
        if not isinstance(values, dict):
            break
        if key not in values:
            return ()
        values = values[key]
    return (values,)


def _shown(value) -> str:
    """The value the TOML way (JSON agrees with it on strings, numbers, booleans, lists)."""
    return json.dumps(value, ensure_ascii=False, default=str)


def _overrides(entry: Entry) -> str:
    if not entry.overridden:
        return ""
    covered = ", ".join(f"{layer}: {_shown(value)}" for layer, value in entry.overridden)
    return f"(overrides {covered})"
