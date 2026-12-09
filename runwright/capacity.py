"""Les couloirs d'une famille de workflows : combien, d'où vient la valeur, qui les occupe, et pourquoi c'est refusé.

Une famille (`family:` du workflow) a ses couloirs par projet (`capacity.<famille>.lanes`) et un plafond pour la
machine (`capacity.<famille>.machine_lanes`).
"""

from dataclasses import dataclass

from runwright import config as configs, workspace

FAMILIES = ("building", "shaping")


@dataclass
class Lanes:
    family: str
    lanes: int  # par projet
    layer: str  # la couche la plus forte qui donne `lanes` : plugin | machine | project | mission
    machine_lanes: int


def layers_of(config: dict, mission: dict | None) -> list[tuple[str, dict]]:
    """Les couches de la config d'un projet, de la plus faible à la plus forte, les ordres de la mission en dernier."""
    return configs.layers(config.get("project_dir")) + mission_layers(mission)


def mission_layers(mission: dict | None) -> list[tuple[str, dict]]:
    """La couche `[config]` des ordres d'une mission, s'ils en ont une."""
    overrides = ((mission or {}).get("orders") or {}).get("config")
    return [("mission", configs.migrated_capacity(overrides))] if isinstance(overrides, dict) else []


def lanes_of(config: dict, layers: list, family: str) -> Lanes:
    """Les valeurs viennent de la config déjà fusionnée ; les couches ne disent que leur origine."""
    values = config["capacity"][family]
    setting = [name for name, layer in layers if "lanes" in _table(layer, family)]
    return Lanes(family, values["lanes"], setting[-1] if setting else "plugin", values["machine_lanes"])


def live_runs(store, project: str | None, family: str) -> list[dict]:
    """Les runs vivants de la famille, d'un projet ou de toute la machine (`project` à None).

    L'espace d'un shaping en direct est inscrit `running`, mais c'est la session du director : il ne prend aucun couloir."""
    return [run for run in workspace.engine_runs(store, project) if run.get("family") == family]


def ended_runs(store, family: str) -> int:
    """Combien de runs de la famille ont rendu leur couloir, sur toute la machine."""
    alive = {run["id"] for run in workspace.engine_runs(store)}
    return sum(1 for run in store.runs()
               if run.get("family") == family and not workspace.is_interactive(run) and run["id"] not in alive)


def refusal(store, config: dict, mission: dict | None, family: str, project: str) -> str | None:
    """Pourquoi aucun run de la famille ne peut partir dans le projet (en anglais) ; None s'il y a un couloir.

    Une config en erreur refuse tout lancement, quelle que soit la famille."""
    layers = layers_of(config, mission)
    wrong = errors(config, layers)
    if wrong:
        return wrong[0]
    lanes = lanes_of(config, layers, family)
    return _project_full(store, lanes, project) or _machine_full(store, lanes)


def errors(config: dict, layers: list) -> list[str]:
    """Ce qui rend la config des couloirs inutilisable, en anglais."""
    return misplaced_ceilings(layers) + _above_ceiling(config, layers)


def misplaced_ceilings(layers: list) -> list[str]:
    """Les `machine_lanes` donnés ailleurs que par le plugin ou la machine."""
    return [f"capacity.{family}.machine_lanes is set in the {name} config: it is machine-only, "
            f"set it in ~/.runwright/config.toml"
            for family in FAMILIES for name, layer in layers
            if name in ("project", "mission") and "machine_lanes" in _table(layer, family)]


def warnings(config: dict, layers: list) -> list[str]:
    """Les familles, sans erreur, où un seul projet peut prendre la moitié de la machine ou plus."""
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
    """La part « config » de la capacité, pour le dashboard : le plafond de la machine, les couloirs de chaque projet
    inscrit (mission active comprise) et les constats ; l'usage vient de la base."""
    machine_layers = configs.layers(None)
    shown = {"machine": {family: machine_config["capacity"][family]["machine_lanes"] for family in FAMILIES},
             "machine_layer": {family: _ceiling_layer(machine_layers, family) for family in FAMILIES},
             "projects": {}, "findings": []}
    for project in configs.registered_projects(machine_config):
        try:
            row, findings = _project_view(store, machine_config, project)
        except Exception as error:  # un projet illisible n'a pas de ligne, et n'arrête pas les autres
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


def _ceiling_layer(layers: list, family: str) -> str:
    """La couche qui donne `machine_lanes` : le plugin, ou la machine (le plafond n'a pas d'autre origine)."""
    setting = [name for name, layer in layers if "machine_lanes" in _table(layer, family)]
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
