"""La configuration d'adze : défauts du repo < machine < projet, puis les ordres d'une mission."""

import copy
import os
import tomllib
from pathlib import Path

_DEFAULT = Path(__file__).resolve().parent.parent / "config" / "default.toml"


def adze_home() -> Path:
    """Le dossier d'adze sur la machine : `ADZE_HOME`, sinon `~/.adze`."""
    return Path(os.environ.get("ADZE_HOME") or Path.home() / ".adze")


def load_config(project_dir: str | None) -> dict:
    """Fusionne défauts, config de la machine et config du projet (la plus proche gagne)."""
    config = _read(_DEFAULT)
    config = merge(config, _read(adze_home() / "config.toml"))
    if project_dir:
        config = merge(config, _read(Path(project_dir) / ".adze" / "config.toml"))
        config = _with_project_defaults(config, project_dir)
    return config


QUEUE_DEFAULTS = {"field": "Status", "proposed": "proposed", "ready": "ready", "publish_as": "proposed",
                  "in_progress": ""}


def queue_settings(config: dict) -> dict:
    """La file du projet (`[queue]`) : le champ d'issue et ses valeurs, avec les défauts pour ce qui manque."""
    return {**QUEUE_DEFAULTS, **(config.get("queue") or {})}


def merge(config: dict, overrides: dict) -> dict:
    """Fusion profonde : rend une nouvelle config, les tables fusionnent, le reste est remplacé."""
    result = copy.deepcopy(config)
    for key, value in (overrides or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _read(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _with_project_defaults(config: dict, project_dir: str) -> dict:
    """Sans `repos`, le projet a un seul repo : son propre dossier."""
    if not config.get("repos"):
        config["repos"] = [{"name": Path(project_dir).resolve().name, "path": str(project_dir)}]
    config.setdefault("project", "")
    return config
