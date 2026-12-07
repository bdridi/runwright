"""La configuration de runwright : défauts du repo < machine < projet, puis les ordres d'une mission."""

import copy
import json
import os
import tomllib
from pathlib import Path

_DEFAULT = Path(__file__).resolve().parent.parent / "config" / "default.toml"


def runwright_home() -> Path:
    """Le dossier de runwright sur la machine : `RUNWRIGHT_HOME`, sinon `~/.runwright`."""
    return Path(os.environ.get("RUNWRIGHT_HOME") or Path.home() / ".runwright")


def plugin_root() -> Path:
    """Le dossier du plugin qui s'exécute : celui dont Claude Code charge les skills."""
    return _DEFAULT.parent.parent


def plugin_version() -> str:
    """La version du plugin qui s'exécute (`.claude-plugin/plugin.json`) ; vide si on ne la lit pas."""
    try:
        return json.loads((plugin_root() / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return ""


def release_notes() -> str:
    """Les notes de release du plugin qui s'exécute (`release.md`) ; vide si on ne les lit pas."""
    path = plugin_root() / "release.md"
    return path.read_text() if path.is_file() else ""


def upgrade_lock() -> Path:
    """Le verrou que pose `runwright upgrade` le temps de son travail ; `runwright launch` refuse tant qu'il existe."""
    return runwright_home() / "upgrade.lock"


def dock_file() -> Path:
    """L'état du quai (`runwright dock` / `runwright sail`) ; absent, la machine navigue."""
    return runwright_home() / "dock.json"


def dock_state() -> dict:
    """Le contenu de `dock_file()` ; `{}` quand la machine navigue (fichier absent ou illisible)."""
    try:
        return json.loads(dock_file().read_text())
    except (OSError, ValueError):
        return {}


def load_config(project_dir: str | None) -> dict:
    """Fusionne défauts, config de la machine et config du projet (la plus proche gagne)."""
    config = {}
    for _, layer in layers(project_dir):
        config = merge(config, layer)
    return with_project_defaults(config, project_dir) if project_dir else config


def layers(project_dir: str | None) -> list[tuple[str, dict]]:
    """Les couches de la config, lues une à une, de la plus faible à la plus forte : plugin, machine, projet."""
    project = _read(Path(project_dir) / ".runwright" / "config.toml") if project_dir else {}
    files = [("plugin", _read(_DEFAULT)), ("machine", _read(runwright_home() / "config.toml")), ("project", project)]
    return [(name, migrated_capacity(values)) for name, values in files]


def migrated_capacity(layer: dict) -> dict:
    """Une couche dont l'ancien `[capacity]` à plat (`lanes`, `machine_lanes`) est rangé sous `capacity.building`.

    La forme par famille de la même couche gagne. Le fichier n'est jamais réécrit."""
    capacity = layer.get("capacity")
    if not isinstance(capacity, dict):
        return layer
    flat = {key: value for key, value in capacity.items() if key in ("lanes", "machine_lanes")}
    if not flat:
        return layer
    families = {key: value for key, value in capacity.items() if key not in flat}
    families["building"] = {**flat, **(families.get("building") or {})}
    return {**layer, "capacity": families}


def registered_dir(project: str | None, config: dict) -> str | None:
    """Le dossier que le registre de la machine (`[projects.<alias>]`, `project` et `path`) inscrit pour un projet,
    nommé par son repo GitHub ou par son alias ; None s'il n'est pas inscrit."""
    for alias, entry in (config.get("projects") or {}).items():
        if project in (alias, entry.get("project")):
            return entry.get("path")
    return None


def registered_projects(config: dict) -> list[str]:
    """Les repos GitHub des projets que le registre de la machine inscrit."""
    return [entry["project"] for entry in (config.get("projects") or {}).values() if entry.get("project")]


def registry_aliases(config: dict) -> dict:
    """L'alias de chaque projet inscrit, par son repo GitHub : `{owner/repo: alias}`."""
    projects = config.get("projects") or {}
    return {entry["project"]: alias for alias, entry in projects.items() if entry.get("project")}


def captain_never(config: dict, orders: dict) -> list[str]:
    """Ce que le captain d'une mission ne fait jamais (ADR 0003, décision 2) : `[charters.captain] never` de `config` (celle
    de la mission, le `[config]` de ses ordres compris), puis les lignes `charter` de ses ordres, sans redite."""
    charter = ((config.get("charters") or {}).get("captain") or {}).get("never")
    return list(dict.fromkeys(_charter_lines(charter) + _charter_lines(orders.get("charter"))))


def _charter_lines(value) -> list[str]:
    """Les textes non vides d'une liste ; tout le reste est ignoré."""
    return [line for line in value if isinstance(line, str) and line.strip()] if isinstance(value, list) else []


def project_config(project: str, config: dict) -> dict:
    """La config d'un projet inscrit, lue dans son dossier ; sinon la config donnée."""
    path = registered_dir(project, config)
    if not path:
        return config
    return {**load_config(path), "project_dir": path}


FIELD_DEFAULTS = {"status": "Runwright Status", "size": "Runwright Size", "trust": "Runwright Trust"}

# Les valeurs de chaque champ, dans l'ordre de leurs options sur GitHub.
FIELD_VALUES = {"status": ["proposed", "qualified", "ready", "rework", "running", "to-approve", "approved", "blocked"], "size": ["tiny", "small", "medium", "large"],
                "trust": ["full", "review", "supervised"]}


def field_names(config: dict) -> dict:
    """Les noms des champs d'issue de Runwright (`[fields]`), avec les défauts pour ce qui manque."""
    return {**FIELD_DEFAULTS, **(config.get("fields") or {})}


QUEUE_DEFAULTS = {"proposed": "proposed", "ready": "ready", "qualified": "qualified", "publish_as": "proposed",
                  "in_progress": "running", "to_approve": "to-approve",
                  "approved": "approved", "blocked": "blocked", "file_as": {}}


def queue_settings(config: dict) -> dict:
    """La file du projet : les valeurs de `[queue]` avec leurs défauts, et son champ d'issue (`[fields] status`)."""
    return {**QUEUE_DEFAULTS, **(config.get("queue") or {}), "field": field_names(config)["status"]}


REWORK = "rework"  # le statut du director qui renvoie une issue au workflow qui l'a jouée (ADR 0001, décision 5)
INTERNAL_KEYS = ("qualified", "in_progress", "to_approve", "approved", "blocked")


def internal_statuses(config: dict) -> list[str]:
    """Les statuts que les runs posent (jamais le director) : ils ne déclenchent rien. Ils suivent les renommages de `[queue]`."""
    queue = queue_settings(config)
    return [queue[key] for key in INTERNAL_KEYS if queue[key]]


def director_statuses(config: dict, layers: list) -> list[str]:
    """Les statuts que le director pose et que le monitor sonde : `proposed` et `ready` (valeurs fusionnées de `[queue]`),
    puis les `[queue] director` de chaque couche, de la plus faible à la plus forte. Une couche ajoute, jamais ne
    remplace ; une mission n'en ajoute pas. Les doublons tombent (la première place reste), les valeurs invalides sont sautées."""
    queue = queue_settings(config)
    found = [queue["proposed"], queue["ready"]]
    for name, values in layers:
        if not name.startswith("mission"):
            found += _director_items(values)
    return list(dict.fromkeys(found))


def _director_items(layer: dict) -> list[str]:
    items = (layer.get("queue") or {}).get("director")
    return [item for item in items if isinstance(item, str) and item] if isinstance(items, list) else []


def merge(config: dict, overrides: dict) -> dict:
    """Fusion profonde : rend une nouvelle config, les tables fusionnent, le reste est remplacé."""
    result = copy.deepcopy(config)
    for key, value in (overrides or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def with_project_defaults(config: dict, project_dir: str) -> dict:
    """La config complétée : sans `repos`, le projet a un seul repo, son propre dossier, nommé comme le repo GitHub de
    `project` (comme le dossier quand `project` est vide : un clone peut garder un ancien nom)."""
    result = dict(config)
    result.setdefault("project", "")
    if not result.get("repos"):
        name = result["project"].rpartition("/")[2] or Path(project_dir).resolve().name
        result["repos"] = [{"name": name, "path": str(project_dir)}]
    return result


def _read(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)
