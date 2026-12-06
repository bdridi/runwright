"""`runwright config --effective` : la config effective, couche par couche. En lecture seule.

Un lecteur pour la CLI, hors du run. Il affiche toutes les valeurs : la config ne porte aucun secret aujourd'hui, une
future clé qui en porterait un (un jeton) devrait être masquée ici.

    layered(project_dir, mission) -> list[Entry]
    render(entries) -> list[str]
    launch_view(ports, config, project, number) -> list[str]
"""

import json
from dataclasses import dataclass, field

from runwright import capacity, config as configs, launch as launching, routing, triggers, trust as trusting

TIGHTEN_NOTE = "A launcher's --trust/--gate can only tighten these."
NOT_LISTED = ("projects", "project_dir")  # la tuyauterie de la machine, et le dossier déjà dit dans le titre


class LaunchViewError(Exception):
    """Une vue de lancement qui s'arrête ; `lines` porte ce qui a pu être résolu, le message est en anglais."""

    def __init__(self, message: str, lines: list[str] | None = None):
        super().__init__(message)
        self.lines = lines or []


@dataclass
class Entry:
    key: str
    value: object
    layer: str
    overridden: list = field(default_factory=list)  # (couche, valeur), de la plus forte à la plus faible


def layered(project_dir: str, mission: dict | None) -> list[Entry]:
    """Chaque clé feuille de la config effective, triée, avec la couche qui la donne et celles qu'elle couvre."""
    files = configs.layers(project_dir)
    stack = files + [("derived", _derived(files, project_dir))] + _mission_layer(mission)
    effective = _with_director_statuses(_merged(stack), files)
    leaves = _leaves({key: value for key, value in effective.items() if key not in NOT_LISTED})
    return sorted((_entry(path, value, stack) for path, value in leaves), key=lambda entry: entry.key)


def render(entries: list[Entry]) -> list[str]:
    """Une ligne par clé, en colonnes : clé, valeur, couche, puis les valeurs couvertes."""
    rows = [(entry.key, _shown(entry.value), entry.layer, _overrides(entry)) for entry in entries]
    widths = [max((len(row[column]) for row in rows), default=0) for column in range(3)]
    return ["  ".join([*(cell.ljust(width) for cell, width in zip(row, widths)), row[3]]).rstrip() for row in rows]


def launch_view(ports, config: dict, project: str, number: int) -> list[str]:
    """Ce qu'un lancement de l'issue résoudrait (workflow, confiance, gates) et pourquoi ; si un run la joue, ce que
    ce run a figé, sans rien recalculer."""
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
    except ValueError as error:  # table fausse (TriggerError), bloc illisible, niveau inconnu
        raise LaunchViewError(str(error)) from error
    head = [f"Launch of {project}#{number}", _workflow_line(route),
            f"trust  {level}  {_with_layer(level_reason, config, mission)}"]
    if not route.workflow:  # aucune cellule ne démarre rien : ni workflow, ni gates
        return head
    try:
        flow = launching.known_workflow(config, route.workflow)
        gates = _gate_lines(config, flow, level, issue)
    except (launching.LaunchRefused, ValueError) as error:  # workflow inconnu ou invalide, politique inconnue
        raise LaunchViewError(str(error), head) from error
    return head + gates + [TIGHTEN_NOTE]


# ---------- détails ----------

def _merged(stack: list) -> dict:
    merged = {}
    for _, values in stack:
        merged = configs.merge(merged, values)
    return merged


def _with_director_statuses(effective: dict, files: list) -> dict:
    """La liste `queue.director` qu'on lit est celle des statuts du director : chaque couche y ajoute, aucune ne remplace."""
    if isinstance(effective.get("queue"), dict):
        effective["queue"]["director"] = configs.director_statuses(effective, files)
    return effective


def _derived(files: list, project_dir: str) -> dict:
    """Ce que `load_config` complète à partir du dossier du projet : les clés que les fichiers ne donnent pas."""
    given = _merged(files)
    completed = configs.with_project_defaults(given, project_dir)
    return {key: value for key, value in completed.items() if value != given.get(key)}


def _mission_layer(mission: dict | None) -> list[tuple[str, dict]]:
    """Le `[config]` des ordres de la mission, comme `launch` l'applique."""
    overrides = ((mission or {}).get("orders") or {}).get("config")
    if not isinstance(overrides, dict):
        return []
    return [(f"mission {mission['id']}", configs.migrated_capacity(overrides))]


def _read_issue(ports, project: str, number: int):
    try:
        return ports.code_host.get_issue(project, number)
    except Exception as error:  # chaque adapter a ses erreurs
        raise LaunchViewError(f"cannot read {project}#{number}: {error}") from error


def _frozen_lines(run: dict) -> list[str]:
    gates = [f"gate {gate}  {policy}  frozen" for gate, policy in run["gates"].items()]
    return [f"Run {run['id']} ({run['status']}) froze at its launch:", f"workflow  {run['workflow']}  frozen",
            f"trust  {run['trust']}  frozen", *gates]


def _workflow_line(route) -> str:
    """`workflow  <wf>  (<raison>[; <repli>])` ; `none` quand rien ne démarre."""
    detail = route.reason + (f"; {route.fallback}" if route.fallback else "")
    return f"workflow  {route.workflow or 'none'}  ({detail})"


def _with_layer(reason: str, config: dict, mission: dict | None) -> str:
    """`trust.default` dit aussi de quelle couche il vient."""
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
    """Les (chemin, valeur) d'une table : les tables se parcourent, tout le reste est une feuille."""
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _leaves(value, (*prefix, key))
        else:
            yield (*prefix, key), value


def _entry(path: tuple, value, stack: list) -> Entry:
    holders = [(name, held[0]) for name, values in reversed(stack) if (held := _held(values, path))]
    return Entry(".".join(path), value, holders[0][0], holders[1:])


def _held(values: dict, path: tuple) -> tuple:
    """Ce qu'une couche dit d'un chemin, en tuple d'un élément ; vide si elle n'en dit rien.

    Une valeur simple posée plus haut sur le chemin compte : une couche plus forte l'a remplacée par une table."""
    for key in path:
        if not isinstance(values, dict):
            break
        if key not in values:
            return ()
        values = values[key]
    return (values,)


def _shown(value) -> str:
    """La valeur à la façon de TOML (JSON s'accorde avec lui sur les chaînes, les nombres, les booléens, les listes)."""
    return json.dumps(value, ensure_ascii=False, default=str)


def _overrides(entry: Entry) -> str:
    if not entry.overridden:
        return ""
    covered = ", ".join(f"{layer}: {_shown(value)}" for layer, value in entry.overridden)
    return f"(overrides {covered})"
