"""The lanes of a workflow family: how many, where the value comes from, who occupies them, and why it is refused.

A family (the workflow's `family:`) has its lanes per project (`capacity.<family>.lanes`) and a ceiling for the
machine (`capacity.<family>.machine_lanes`).
"""

from dataclasses import dataclass

from runwright import config as configs, workspace

FAMILIES = ("building", "shaping")


@dataclass
class Lanes:
    family: str
    lanes: int  # per project
    layer: str  # the strongest layer that gives `lanes`: plugin | machine | project | mission
    machine_lanes: int


def layers_of(config: dict, mission: dict | None) -> list[tuple[str, dict]]:
    """The layers of a project's config, from weakest to strongest, the mission's orders last."""
    return configs.layers(config.get("project_dir")) + mission_layers(mission)


def mission_layers(mission: dict | None) -> list[tuple[str, dict]]:
    """The `[config]` layer of a mission's orders, if they have one."""
    overrides = ((mission or {}).get("orders") or {}).get("config")
    return [("mission", configs.migrated_capacity(overrides))] if isinstance(overrides, dict) else []


def lanes_of(config: dict, layers: list, family: str) -> Lanes:
    """The values come from the already merged config; the layers only say their origin."""
    values = config["capacity"][family]
    return Lanes(family, values["lanes"], _layer_of(layers, family, "lanes"), values["machine_lanes"])


def live_runs(store, project: str | None, family: str) -> list[dict]:
    """The live runs of the family, of one project or of the whole machine (`project` at None).

    The workspace of a live shaping is recorded `running`, but it is the director's session: it takes no lane."""
    return [run for run in workspace.engine_runs(store, project) if run.get("family") == family]


def ended_runs(store, family: str) -> int:
    """How many runs of the family have given back their lane, on the whole machine."""
    alive = {run["id"] for run in workspace.engine_runs(store)}
    return sum(1 for run in store.runs()
               if run.get("family") == family and not workspace.is_interactive(run) and run["id"] not in alive)


def refusal(store, config: dict, mission: dict | None, family: str, project: str) -> str | None:
    """Why no run of the family can leave in the project (in English); None if there is a lane.

    A config in error refuses every launch, whatever the family."""
    layers = layers_of(config, mission)
    wrong = errors(config, layers)
    if wrong:
        return wrong[0]
    lanes = lanes_of(config, layers, family)
    return _project_full(store, lanes, project) or _machine_full(store, lanes)


def errors(config: dict, layers: list) -> list[str]:
    """What makes the lanes config unusable, in English."""
    return misplaced_ceilings(layers) + _above_ceiling(config, layers)


def misplaced_ceilings(layers: list) -> list[str]:
    """The `machine_lanes` given elsewhere than by the plugin or the machine."""
    return [f"capacity.{family}.machine_lanes is set in the {name} config: it is machine-only, "
            f"set it in ~/.runwright/config.toml"
            for family in FAMILIES for name, layer in layers
            if name in ("project", "mission") and "machine_lanes" in _table(layer, family)]


def warnings(config: dict, layers: list) -> list[str]:
    """The families, without errors, where a single project can take half of the machine or more."""
    found = [lanes_of(config, layers, family) for family in FAMILIES if not _in_error(config, layers, family)]
    return [f"capacity.{each.family}.lanes is {each.lanes} ({each.layer}), "
            f"{each.lanes * 100 // each.machine_lanes}% of capacity.{each.family}.machine_lanes {each.machine_lanes}: "
            f"one project can take half the machine"
            for each in found if each.lanes and each.lanes * 2 >= each.machine_lanes]


def _in_error(config: dict, layers: list, family: str) -> bool:
    return any(reason.startswith(f"capacity.{family}.") for reason in errors(config, layers))


def _above_ceiling(config: dict, layers: list) -> list[str]:
    found = [lanes_of(config, layers, family) for family in FAMILIES]
    return [f"capacity.{each.family}.lanes is {each.lanes} ({each.layer}), "
            f"above capacity.{each.family}.machine_lanes {each.machine_lanes}"
            for each in found if each.lanes > each.machine_lanes]


def view(store, machine_config: dict) -> dict:
    """The "config" share of the capacity, for the dashboard: the machine's ceiling, the lanes of each registered
    project (active mission included) and the findings; the usage comes from the database."""
    machine_layers = configs.layers(None)
    shown = {"machine": {family: machine_config["capacity"][family]["machine_lanes"] for family in FAMILIES},
             "machine_layer": {family: _layer_of(machine_layers, family, "machine_lanes") for family in FAMILIES},
             "projects": {}, "findings": []}
    for project in configs.registered_projects(machine_config):
        try:
            row, findings = _project_view(store, machine_config, project)
        except Exception as error:  # an unreadable project has no row, and does not stop the others
            shown["findings"].append(_finding("failing", project, str(error)))
            continue
        shown["projects"][project] = row
        shown["findings"] += findings
    return shown


def _project_view(store, machine_config: dict, project: str) -> tuple[dict, list[dict]]:
    mission = store.active_mission(project)
    settings = configs.project_config(project, machine_config)
    for _, overrides in mission_layers(mission):
        settings = configs.merge(settings, overrides)
    layers = layers_of(settings, mission)
    row = {"mission": mission["id"] if mission else None}
    for family in FAMILIES:
        lanes = lanes_of(settings, layers, family)
        row[family] = {"lanes": lanes.lanes, "layer": lanes.layer}
    findings = [_finding("failing", project, detail) for detail in errors(settings, layers)]
    findings += [_finding("warning", project, detail) for detail in warnings(settings, layers)]
    return row, findings


def _layer_of(layers: list, family: str, key: str) -> str:
    """The last layer that sets `key` for the family, or the plugin when none does."""
    setting = [name for name, layer in layers if key in _table(layer, family)]
    return setting[-1] if setting else "plugin"


def _finding(status: str, project: str, detail: str) -> dict:
    return {"status": status, "project": project, "detail": detail}


def _table(layer: dict, family: str) -> dict:
    return (layer.get("capacity") or {}).get(family) or {}


def _project_full(store, lanes: Lanes, project: str) -> str | None:
    alive = len(live_runs(store, project, lanes.family))
    if alive < lanes.lanes:
        return None
    return (f"{project} has no free {lanes.family} lane: {alive} {lanes.family} runs alive, "
            f"capacity.{lanes.family}.lanes is {lanes.lanes} ({lanes.layer})")


def _machine_full(store, lanes: Lanes) -> str | None:
    alive = len(live_runs(store, None, lanes.family))
    if alive < lanes.machine_lanes:
        return None
    return (f"the machine has no free {lanes.family} lane: {alive} {lanes.family} runs alive, "
            f"capacity.{lanes.family}.machine_lanes is {lanes.machine_lanes}")
