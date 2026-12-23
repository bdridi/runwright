"""runwright's configuration: repo defaults < machine < project, then the orders of a mission."""

import copy
import json
import os
import tomllib
from pathlib import Path

_DEFAULT = Path(__file__).resolve().parent.parent / "config" / "default.toml"


def runwright_home() -> Path:
    """runwright's folder on the machine: `RUNWRIGHT_HOME`, else `~/.runwright`."""
    return Path(os.environ.get("RUNWRIGHT_HOME") or Path.home() / ".runwright")


def plugin_root() -> Path:
    """The folder of the plugin that is running: the one whose skills Claude Code loads."""
    return _DEFAULT.parent.parent


def plugin_version() -> str:
    """The version of the running plugin (`.claude-plugin/plugin.json`); empty if it cannot be read."""
    try:
        return json.loads((plugin_root() / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return ""


def release_notes() -> str:
    """The release notes of the running plugin (`release.md`); empty if they cannot be read."""
    path = plugin_root() / "release.md"
    return path.read_text() if path.is_file() else ""


def upgrade_lock() -> Path:
    """The lock `runwright upgrade` holds while it works; `runwright launch` refuses as long as it exists."""
    return runwright_home() / "upgrade.lock"


def dock_file() -> Path:
    """The state of the dock (`runwright dock` / `runwright sail`); absent, the machine sails."""
    return runwright_home() / "dock.json"


def dock_state() -> dict:
    """The content of `dock_file()`; `{}` when the machine sails (file absent or unreadable)."""
    try:
        return json.loads(dock_file().read_text())
    except (OSError, ValueError):
        return {}


def load_config(project_dir: str | None) -> dict:
    """Merge the defaults, the machine's config and the project's config (the closest wins)."""
    config = {}
    for _, layer in layers(project_dir):
        config = merge(config, layer)
    return with_project_defaults(config, project_dir) if project_dir else config


def layers(project_dir: str | None) -> list[tuple[str, dict]]:
    """The layers of the config, read one by one, from weakest to strongest: plugin, machine, project."""
    project = _read(Path(project_dir) / ".runwright" / "config.toml") if project_dir else {}
    files = [("plugin", _read(_DEFAULT)), ("machine", _read(runwright_home() / "config.toml")), ("project", project)]
    return [(name, migrated_capacity(values)) for name, values in files]


def migrated_capacity(layer: dict) -> dict:
    """A layer whose old flat `[capacity]` (`lanes`, `machine_lanes`) is filed under `capacity.building`.

    The per-family form of the same layer wins. The file is never rewritten."""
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
    """The folder the machine registry (`[projects.<alias>]`, `project` and `path`) records for a project, named by its
    GitHub repo or by its alias; None if it is not registered."""
    for alias, entry in (config.get("projects") or {}).items():
        if project in (alias, entry.get("project")):
            return entry.get("path")
    return None


def github_repo(project: str, config: dict) -> str:
    """The GitHub repo of a project named by its registry alias; any other name unchanged."""
    entry = (config.get("projects") or {}).get(project) or {}
    return entry.get("project") or project


def registered_projects(config: dict) -> list[str]:
    """The GitHub repos of the projects the machine registry records."""
    return [entry["project"] for entry in (config.get("projects") or {}).values() if entry.get("project")]


def registry_aliases(config: dict) -> dict:
    """The alias of each registered project, by its GitHub repo: `{owner/repo: alias}`."""
    projects = config.get("projects") or {}
    return {entry["project"]: alias for alias, entry in projects.items() if entry.get("project")}


def project_name(project: str, config: dict) -> str:
    """The short name of a project (`owner/repo`): its alias in the machine registry, else its GitHub repo."""
    return registry_aliases(config).get(project) or project.rsplit("/", 1)[-1]


def captain_never(config: dict, orders: dict) -> list[str]:
    """What the captain of a mission never does (ADR 0003, decision 2): `[charters.captain] never` of `config` (the
    mission's, the `[config]` of its orders included), then the `charter` lines of its orders, without repetition."""
    charter = ((config.get("charters") or {}).get("captain") or {}).get("never")
    return list(dict.fromkeys(_charter_lines(charter) + _charter_lines(orders.get("charter"))))


def _charter_lines(value) -> list[str]:
    """The non-empty texts of a list; everything else is ignored."""
    return [line for line in value if isinstance(line, str) and line.strip()] if isinstance(value, list) else []


def project_config(project: str, config: dict) -> dict:
    """The config of a registered project, read in its folder; else the given config."""
    path = registered_dir(project, config)
    if not path:
        return config
    return {**load_config(path), "project_dir": path}


FIELD_DEFAULTS = {"status": "Runwright Status", "size": "Runwright Size", "trust": "Runwright Trust"}

# The values of each field, in the order of their options on GitHub.
FIELD_VALUES = {"status": ["proposed", "qualified", "ready", "rework", "running", "to-approve", "approved", "blocked"], "size": ["tiny", "small", "medium", "large"],
                "trust": ["full", "review", "supervised"]}


def field_names(config: dict) -> dict:
    """The names of Runwright's issue fields (`[fields]`), with the defaults for what is missing."""
    return {**FIELD_DEFAULTS, **(config.get("fields") or {})}


QUEUE_DEFAULTS = {"proposed": "proposed", "ready": "ready", "qualified": "qualified", "publish_as": "proposed",
                  "in_progress": "running", "to_approve": "to-approve",
                  "approved": "approved", "blocked": "blocked", "file_as": {}}


def queue_settings(config: dict) -> dict:
    """The project's queue: the values of `[queue]` with their defaults, and its issue field (`[fields] status`)."""
    return {**QUEUE_DEFAULTS, **(config.get("queue") or {}), "field": field_names(config)["status"]}


REWORK = "rework"  # director's status: back to the workflow that played it (ADR 0001, decision 5)
INTERNAL_KEYS = ("qualified", "in_progress", "to_approve", "approved", "blocked")


def internal_statuses(config: dict) -> list[str]:
    """The statuses the runs set (never the director): they trigger nothing. They follow the renames of `[queue]`."""
    queue = queue_settings(config)
    return [queue[key] for key in INTERNAL_KEYS if queue[key]]


def director_statuses(config: dict, layers: list) -> list[str]:
    """The statuses the director sets and the monitor probes: `proposed` and `ready` (merged values of `[queue]`),
    then the `[queue] director` of each layer, from weakest to strongest. A layer adds, never replaces; a mission adds
    none. Duplicates drop (the first place stays), invalid values are skipped."""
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
    """Deep merge: return a new config, tables merge, the rest is replaced."""
    result = copy.deepcopy(config)
    for key, value in (overrides or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def with_project_defaults(config: dict, project_dir: str) -> dict:
    """The completed config: without `repos`, the project has a single repo, its own folder, named like the GitHub repo
    of `project` (like the folder when `project` is empty: a clone may keep an old name)."""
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
