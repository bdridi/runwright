"""Le Shipyard côté lecture : les workflows d'un projet et de la machine, avec leur verdict, leur YAML et leur dessin.
Le dashboard ne lit rien d'autre que ces fichiers (ADR 0003, ADR 0005)."""

from runwright import actions, workflow as definitions, yamlish
from runwright.config import load_config, registered_dir


def load_file(file: definitions.WorkflowFile, project_config: dict, machine_config: dict) -> definitions.Workflow:
    """Charge un fichier avec la config de sa couche (celle de la machine pour un workflow de la machine) : le verdict
    de `runwright workflows` et celui du Shipyard. Lève `WorkflowError` quand il est refusé."""
    config = machine_config if file.layer == "machine" else project_config
    return definitions.load(file.path, roles=set(config.get("roles", {})), actions=set(actions.registry(config)))


def workflows(project: str | None) -> dict:
    """`{"project", "project_layer", "workflows": [ligne]}` : tous les workflows du périmètre, par couche. Un projet que
    le registre ne connaît pas est répondu comme *All projects* (pas de couche projet)."""
    folder = _folder(project)
    project_config, machine_config = load_config(folder), load_config(None)
    rows = [_row(file, project_config, machine_config) for file in definitions.layered(folder)]
    return {"project": project or None, "project_layer": folder is not None, "workflows": rows}


def _folder(project: str | None) -> str | None:
    return registered_dir(project, load_config(None)) if project else None


def _row(file: definitions.WorkflowFile, project_config: dict, machine_config: dict) -> dict:
    row = {"name": file.name, "layer": file.layer, "overrides": file.overrides, "overridden_by": file.overridden_by,
           **_header(file), "valid": True, "error": None, "line": None}
    try:
        loaded = load_file(file, project_config, machine_config)
        row.update(family=loaded.family, input=loaded.input, description=loaded.description)
    except definitions.WorkflowError as error:
        row.update(valid=False, error=str(error), line=error.line)
    return row


def _header(file: definitions.WorkflowFile) -> dict:
    """La famille, l'entrée et la description lues telles quelles (chaînes seulement) : une ligne invalide montre ce
    qu'elle peut ; un fichier qui ne se lit pas ne donne rien."""
    try:
        data = yamlish.parse(file.path.read_text(encoding="utf-8"))
    except (yamlish.YamlishError, OSError, UnicodeDecodeError):
        data = None
    data = data if isinstance(data, dict) else {}
    return {key: data[key] if isinstance(data.get(key), str) else None for key in ("family", "input", "description")}
