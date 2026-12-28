"""The Shipyard on the read side: the workflows of a project and of the machine, with their verdict, their YAML and
their drawing. The dashboard reads nothing but these files (ADR 0003, ADR 0005)."""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

from runwright import actions, blocks as building_blocks, workspace, workflow as definitions, yamlish
from runwright.dashboard import flow
from runwright.config import layers, load_config, registered_dir

LIVE = ("running", "waiting", "escalated", "parked")  # the runs that will resume with the written version
MAX_BYTES = 256 * 1024  # the size of a workflow written by the Shipyard


class Refused(Exception):
    """A refused write; the message, in English, is returned to the page, with the live runs that cause it."""

    def __init__(self, message: str, runs: list | None = None):
        super().__init__(message)
        self.runs = runs or []


def load_file(file: definitions.WorkflowFile, project_config: dict, machine_config: dict) -> definitions.Workflow:
    """Load a file with the config of its layer (the machine's for a workflow of the machine): the verdict of
    `runwright workflows` and that of the Shipyard. Raises `WorkflowError` when it is refused."""
    roles, known = _validator(file.layer, project_config, machine_config)
    return definitions.load(file.path, roles=roles, actions=known)


def _validator(layer: str, project_config: dict, machine_config: dict) -> tuple[set[str], set[str]]:
    """The roles and actions known to the layer: the machine's for a workflow of the machine, else the project's
    (the plugin reads with the project's config)."""
    config = machine_config if layer == "machine" else project_config
    return set(config.get("roles", {})), set(actions.registry(config))


def workflows(project: str | None) -> dict:
    """`{"project", "project_layer", "workflows": [row]}`: all the workflows of the scope, by layer. A project the
    registry does not know is answered like *All projects* (no project layer)."""
    folder = _folder(project)
    project_config, machine_config = load_config(folder), load_config(None)
    pending = _uncommitted(folder)
    rows = [{**_row(file, project_config, machine_config), "uncommitted": _is_pending(file, pending)}
            for file in definitions.layered(folder)]
    return {"project": project or None, "project_layer": folder is not None, "workflows": rows}


def _uncommitted(folder: str | None) -> set[Path]:
    """The project's workflow files git does not hold up to date (untracked or modified); nothing when the folder is
    not a git repository or git fails. A single read, never a write."""
    if folder is None:
        return set()
    try:
        done = subprocess.run(["git", "-C", folder, "status", "--porcelain", "--untracked-files=all", "--",
                               ".runwright/workflows"], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return set()
    if done.returncode != 0:
        return set()
    shown = (line[3:].strip().strip('"') for line in done.stdout.splitlines() if len(line) > 3)
    return {Path(folder) / ".runwright" / "workflows" / Path(path).name for path in shown}


def _is_pending(file: definitions.WorkflowFile, pending: set[Path]) -> bool:
    return file.layer == "project" and file.path in pending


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
    """The family, input and description read as they are (strings only): an invalid row shows what it can; a file
    that cannot be read gives nothing."""
    try:
        data = yamlish.parse(file.path.read_text(encoding="utf-8"))
    except (yamlish.YamlishError, OSError, UnicodeDecodeError):
        data = None
    data = data if isinstance(data, dict) else {}
    return {key: data[key] if isinstance(data.get(key), str) else None for key in ("family", "input", "description")}


def workflow(project: str | None, layer: str, name: str) -> dict | None:
    """The row of workflow `(layer, name)` with its `text` (the file as written) and its `flow` (None if it is
    invalid); None when no file bears this name in this layer. Never a path as input."""
    folder = _folder(project)
    project_config, machine_config = load_config(folder), load_config(None)
    for file in definitions.layered(folder):
        if (file.layer, file.name) == (layer, name):
            row = {**_row(file, project_config, machine_config), "uncommitted": _is_pending(file, _uncommitted(folder))}
            text = file.path.read_text(encoding="utf-8")
            return {**row, "text": text, "digest": _digest(file.path),
                    "flow": _flow(row, file, project_config, machine_config)}
    return None


def _flow(row: dict, file: definitions.WorkflowFile, project_config: dict, machine_config: dict) -> dict | None:
    return flow.shape(load_file(file, project_config, machine_config)) if row["valid"] else None


def check(body: dict) -> dict:
    """The verdict of a text being written, with the validator of `runwright workflows` (roles and actions of the
    targeted layer): `{valid, error, line, flow, name}`. Never raises for a broken YAML; a layer other than
    `machine` is read as `project`."""
    layer = "machine" if body.get("layer") == "machine" else "project"
    folder = _folder(body.get("project"))
    roles, known = _validator(layer, load_config(folder), load_config(None))
    text = body.get("text") or ""
    try:
        loaded = definitions.load_text(text, roles, known)
    except definitions.WorkflowError as error:
        return {"valid": False, "error": str(error), "line": error.line, "flow": None, "name": _name_of(text)}
    return {"valid": True, "error": None, "line": None, "flow": flow.shape(loaded), "name": loaded.name}


def _name_of(text: str) -> str | None:
    """The `name:` of a text that reads as a mapping, else None."""
    try:
        data = yamlish.parse(text)
    except yamlish.YamlishError:
        return None
    name = data.get("name") if isinstance(data, dict) else None
    return name if isinstance(name, str) else None


def save(store, body: dict) -> dict:
    """Write workflow `body["name"]` in its layer (`machine` or `project`) and return its row, like `workflow`.
    Does only that: never `git`, never GitHub. Each refusal raises `Refused`, before writing anything."""
    name, layer, text = (body.get(key) for key in ("name", "layer", "text"))
    project = body.get("project")
    _check_name(name)
    folder = _check_layer(project, layer)
    _check_size(text)
    roles, known = _validator(layer, load_config(_folder(project)), load_config(None))
    _check_text(text, name, roles, known)
    path = _target(folder, layer, name)
    _check_free(path, layer, name, body.get("mode"), body.get("base"))
    _confirm_live_runs(runs_using(store, project, layer, name), name, body.get("confirm"))
    _write(path, text)
    return workflow(project, layer, name)


def delete(store, body: dict) -> dict:
    """Delete the file of workflow `(layer, name)` (`machine` or `project`): nothing else, never `git`. Refused while a
    live run plays it. Without `confirm: true`, only checks: the page confirms after this first call."""
    name, layer, project = body.get("name"), body.get("layer"), body.get("project")
    _check_name(name)
    folder = _check_layer(project, layer)
    path = _target(folder, layer, name)
    if not path.is_file():
        raise Refused(f"there is no {layer} workflow named {name}")
    _refuse_live_runs(runs_using(store, project, layer, name), name)
    if body.get("confirm") is True:
        path.unlink()
    return {"deleted": body.get("confirm") is True}


def _refuse_live_runs(runs: list[dict], name: str) -> None:
    if runs:
        uses = "uses" if len(runs) == 1 else "use"
        raise Refused(f"{len(runs)} live run{'' if len(runs) == 1 else 's'} {uses} {name}: finish or abandon "
                      f"{'it' if len(runs) == 1 else 'them'} first", runs)


def _check_name(name) -> None:
    if not definitions.valid_name(name):
        raise Refused("a workflow name is lowercase letters, digits and hyphens (e.g. review-only)")


def _check_layer(project: str | None, layer: str) -> Path:
    """The folder of the targeted layer, or a refusal."""
    if layer not in ("machine", "project"):
        raise Refused("only a machine or project workflow can be written")
    if layer == "machine":
        return definitions.machine_dir()
    if _folder(project) is None:
        raise Refused("choose a registered project to save a project workflow")
    folder = Path(_folder(project)) / ".runwright" / "workflows"
    if folder.resolve() == definitions.machine_dir().resolve():
        raise Refused("this project has no project layer")
    return folder


def _check_size(text) -> None:
    if not isinstance(text, str):
        raise Refused("a workflow needs its text")
    if len(text.encode()) > MAX_BYTES:
        raise Refused("a workflow is at most 256 KiB")


def _check_text(text: str, name: str, roles: set[str], known: set[str]) -> None:
    try:
        loaded = definitions.load_text(text, roles, known)
    except definitions.WorkflowError as error:
        raise Refused(str(error)) from error
    if loaded.name != name:
        raise Refused(f"the YAML's name: is {loaded.name}, it must be {name}")


def _target(folder: Path, layer: str, name: str) -> Path:
    path = folder / f"{name}.yaml"
    if path.is_symlink() or path.resolve().parent != folder.resolve():
        raise Refused(f"refused: {name}.yaml is not a plain file of the {layer} folder")
    return path


def _check_free(path: Path, layer: str, name: str, mode: str | None, base: str | None) -> None:
    if mode == "new" and path.exists():
        raise Refused(f"a {layer} workflow named {name} already exists")
    if mode == "edit" and (not path.exists() or _digest(path) != base):
        raise Refused(f"{name} changed on disk since you opened it: reload it")


def _confirm_live_runs(runs: list[dict], name: str, confirm) -> None:
    if not runs or confirm is True:
        return
    many = len(runs) > 1
    raise Refused(f"{len(runs)} live runs use {name}: they take the new version when they resume" if many else
                  f"1 live run uses {name}: it takes the new version when it resumes", runs)


def runs_using(store, project: str | None, layer: str, name: str) -> list[dict]:
    """The live runs (excluding the director's session) that play file `(layer, name)`: those of the project for a
    project workflow; for a workflow of the machine, those whose project does not have one of the same name (an
    unregistered project is kept: its project layer is unknown, better to warn than to miss). Shared with deletion."""
    machine = load_config(None)
    chosen = _folder(project)
    return [{"id": run["id"], "project": run["project"], "issue": run["issue"], "status": run["status"]}
            for run in store.runs(None)
            if run["status"] in LIVE and not workspace.is_interactive(run) and run["workflow"] == name
            and _plays(registered_dir(run["project"], machine), layer, name, chosen)]


def _plays(run_folder: str | None, layer: str, name: str, chosen: str | None) -> bool:
    if layer == "project":
        return run_folder is not None and run_folder == chosen
    return not any((file.layer, file.name) == ("project", name) for file in definitions.layered(run_folder))


def _write(path: Path, text: str) -> None:
    """The text as it is: a temporary file (`.tmp`, which the discovery of `*.yaml` does not see) then `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, suffix=".tmp",
                                     delete=False) as tmp:
        try:
            tmp.write(text)
        except BaseException:
            os.unlink(tmp.name)
            raise
    try:
        os.replace(tmp.name, path)
    except BaseException:
        os.unlink(tmp.name)
        raise


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blocks(project: str | None) -> dict:
    """The building blocks of a workflow in the scope: the actions of the plugin and the project, the roles of the
    effective config (with the layer that sets them), the gates and the ends. *All projects*: the plugin's and
    machine's."""
    folder = _folder(project)
    return building_blocks.view(load_config(folder), layers(folder))
