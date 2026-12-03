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
    found = configs.layers(config.get("project_dir"))
    overrides = ((mission or {}).get("orders") or {}).get("config")
    if isinstance(overrides, dict):
        found.append(("mission", configs.migrated_capacity(overrides)))
    return found


def lanes_of(config: dict, layers: list, family: str) -> Lanes:
    """Les valeurs viennent de la config déjà fusionnée ; les couches ne disent que leur origine."""
    values = config["capacity"][family]
    setting = [name for name, layer in layers if "lanes" in _table(layer, family)]
    return Lanes(family, values["lanes"], setting[-1] if setting else "plugin", values["machine_lanes"])


def live_runs(store, project: str | None, family: str) -> list[dict]:
    """Les runs vivants de la famille, d'un projet ou de toute la machine (`project` à None).

    L'espace d'un shaping en direct est inscrit `running`, mais c'est la session du director : il ne prend aucun couloir."""
    return [run for run in store.runs(project, live_only=True)
            if run.get("family") == family and run.get("trust") != workspace.MODE]


def refusal(store, config: dict, mission: dict | None, family: str, project: str) -> str | None:
    """Pourquoi aucun run de la famille ne peut partir dans le projet (en anglais) ; None s'il y a un couloir."""
    lanes = lanes_of(config, layers_of(config, mission), family)
    return _project_full(store, lanes, project) or _machine_full(store, lanes)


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
