"""Charge et valide un workflow (docs/architecture.md §2) : un graphe de nœuds, sans exécution."""

from dataclasses import dataclass, field
from pathlib import Path
import re
import tomllib

from runwright import config, yamlish

END_NODES = ("done", "escalate", "park")
KINDS = ("role", "action", "gate", "parallel")
HEADER_KEYS = {"name", "family", "input", "start", "nodes", "description", "gates"}
NODE_KEYS = set(KINDS) | {"prompt", "for_each", "on"}
LAYERS = ("plugin", "machine", "project")  # du plus bas au plus haut : la plus haute gagne
FAMILIES = ("shaping", "building")
INPUTS = ("issue", "request", "issue_or_request")
BUILTIN_DIR = Path(__file__).resolve().parent.parent / "workflows"
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "default.toml"
LAST = "last"  # valeur réservée d'une cellule `[triggers]` : le workflow du dernier run de l'issue
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")  # le nom d'un workflow est celui de son fichier
REMOVED = {"improve": "build"}  # les workflows retirés, avec celui qui les remplace
BUILTIN_ACTIONS = ("worktree", "proof", "push", "open_pull_request", "wait_ci", "merge", "publish_issues",
                   "comment_report", "mark_verdict", "mark_qualified", "mark_outcome", "comment_source",
                   "close_issue", "cleanup")


class WorkflowError(ValueError):
    """Un workflow refusé ; `line` vaut 0 quand la ligne est inconnue."""

    def __init__(self, message: str, line: int = 0):
        super().__init__(f"line {line}: {message}" if line else message)
        self.message = message
        self.line = line


@dataclass
class Transition:
    next: str
    max: int | None = None


@dataclass
class Node:
    name: str
    kind: str  # role | action | gate | parallel
    target: str | list[str]  # rôle, liste d'actions, nom de gate ou liste de branches
    prompt: str | None = None
    for_each: str | None = None
    on: dict[str, Transition] = field(default_factory=dict)


@dataclass
class Workflow:
    name: str
    family: str
    input: str
    start: str
    nodes: dict[str, Node]
    description: str = ""


def load(path, roles: set[str] | None = None, actions: set[str] | None = None) -> Workflow:
    """Lit un fichier YAML et rend le workflow validé (rôles de config/default.toml et actions intégrées par défaut)."""
    data = _read(Path(path))
    return validate(data, roles or _default_roles(), actions or set(BUILTIN_ACTIONS))


def load_text(text: str, roles: set[str], actions: set[str]) -> Workflow:
    """Valide un texte YAML (sans fichier) avec les rôles et actions donnés : le verdict de l'éditeur du Shipyard."""
    return validate(_parse(text), roles, actions)


def validate(data, roles: set[str], actions: set[str]) -> Workflow:
    """Vérifie la forme et le graphe, puis rend le Workflow."""
    _check_header(data)
    nodes = _build_nodes(data["nodes"], roles, actions)
    start = data["start"]
    _check_start(data, nodes)
    _check_transitions(data["nodes"], nodes)
    _check_branches(data["nodes"], nodes)
    _check_reachable(data["nodes"], nodes, start)
    return Workflow(
        name=data["name"], family=data["family"], input=data["input"], start=start,
        nodes=nodes, description=data.get("description", "") or "",
    )


def valid_name(name: str) -> bool:
    """Un nom de workflow : minuscules, chiffres et tirets, 64 caractères au plus, et pas `last` (réservé)."""
    return isinstance(name, str) and NAME.fullmatch(name) is not None and name != LAST


def removed_note(name: str) -> str:
    """`; <name> was removed, use <autre>` quand le workflow a été retiré, sinon rien (en anglais)."""
    return f"; {name} was removed, use {REMOVED[name]}" if name in REMOVED else ""


@dataclass
class WorkflowFile:
    """Un fichier de workflow et sa couche ; `overrides` liste les couches basses qu'il remplace."""
    name: str
    layer: str  # plugin | machine | project
    path: Path
    overrides: list[str] = field(default_factory=list)
    overridden_by: str | None = None


def machine_dir() -> Path:
    """Les workflows de la machine : `<home de runwright>/workflows/` (jamais créé ici)."""
    return config.runwright_home() / "workflows"


def layered(project_dir: str | None) -> list[WorkflowFile]:
    """Tous les fichiers, une entrée par couche, triés par nom puis par couche ; la plus haute couche gagne."""
    files = [WorkflowFile(name, layer, path) for layer, folder in _folders(project_dir)
             for name, path in _yaml_files(folder).items()]
    files.sort(key=lambda file: (file.name, LAYERS.index(file.layer)))
    for file in files:
        same = [other for other in files if other.name == file.name]
        file.overrides = [other.layer for other in same if LAYERS.index(other.layer) < LAYERS.index(file.layer)]
        higher = [other.layer for other in same if LAYERS.index(other.layer) > LAYERS.index(file.layer)]
        file.overridden_by = higher[-1] if higher else None
    return files


def discover(project_dir: str | None) -> dict[str, Path]:
    """Les workflows par nom : plugin < machine < projet (`<projet>/.runwright/workflows/`)."""
    return {file.name: file.path for file in layered(project_dir) if file.overridden_by is None}


def _folders(project_dir: str | None) -> list[tuple[str, Path]]:
    folders = [("plugin", BUILTIN_DIR), ("machine", machine_dir())]
    if project_dir:
        project = Path(project_dir) / ".runwright" / "workflows"
        if project.resolve() != machine_dir().resolve():  # le home comme dossier courant n'est pas un projet
            folders.append(("project", project))
    return folders


# -- lecture -------------------------------------------------------------------

def _read(path: Path) -> dict:
    return _parse(path.read_text(encoding="utf-8"))


def _parse(text: str) -> dict:
    try:
        data = yamlish.parse(text)
    except yamlish.YamlishError as error:
        raise WorkflowError(error.message, error.line) from error
    if not isinstance(data, dict):
        raise WorkflowError("a workflow must be a mapping")
    return data


def _default_roles() -> set[str]:
    with DEFAULT_CONFIG.open("rb") as file:
        return set(tomllib.load(file)["roles"])


def _yaml_files(folder: Path) -> dict[str, Path]:
    return {file.stem: file for file in sorted(folder.glob("*.yaml"))}


# -- en-tête -------------------------------------------------------------------

def _check_header(data) -> None:
    if not isinstance(data, dict):
        raise WorkflowError("a workflow must be a mapping")
    for key in data:
        if key not in HEADER_KEYS:
            raise WorkflowError(f"unknown key '{key}'", _line(data, key))
    for key in ("name", "family", "input", "start", "nodes"):
        if key not in data:
            raise WorkflowError(f"missing key '{key}'")
    _check_choice(data, "family", FAMILIES)
    _check_choice(data, "input", INPUTS)
    if not isinstance(data["name"], str) or not isinstance(data["start"], str):
        raise WorkflowError("'name' and 'start' must be text", _line(data, "name"))
    if data["name"] == LAST:
        raise WorkflowError(f"'{LAST}' is reserved: it is the trigger value that replays the last workflow, "
                            "it cannot name a workflow", _line(data, "name"))
    if not isinstance(data["nodes"], dict) or not data["nodes"]:
        raise WorkflowError("'nodes' must be a non-empty mapping", _line(data, "nodes"))


def _check_choice(data: dict, key: str, allowed: tuple) -> None:
    if data[key] not in allowed:
        raise WorkflowError(f"'{key}' must be one of {', '.join(allowed)}", _line(data, key))


def _check_start(data: dict, nodes: dict[str, Node]) -> None:
    if data["start"] not in nodes:
        raise WorkflowError(f"start node '{data['start']}' does not exist", _line(data, "start"))


# -- nœuds ---------------------------------------------------------------------

def _build_nodes(raw_nodes: dict, roles: set[str], actions: set[str]) -> dict[str, Node]:
    nodes = {}
    for name, raw in raw_nodes.items():
        line = _line(raw_nodes, name)
        if name in END_NODES:
            raise WorkflowError(f"'{name}' is a reserved end, it cannot name a node", line)
        if not isinstance(raw, dict):
            raise WorkflowError(f"node '{name}' must be a mapping", line)
        nodes[name] = _build_node(name, raw, line, roles, actions)
    return nodes


def _build_node(name: str, raw: dict, line: int, roles: set[str], actions: set[str]) -> Node:
    for key in raw:
        if key not in NODE_KEYS:
            raise WorkflowError(f"unknown key '{key}' in node '{name}'", _line(raw, key))
    kind = _kind_of(name, raw, line)
    target = _target_of(name, kind, raw, roles, actions)
    _check_options(name, kind, raw)
    return Node(
        name=name, kind=kind, target=target, prompt=raw.get("prompt"), for_each=raw.get("for_each"),
        on=_transitions_of(name, raw.get("on"), raw),
    )


def _kind_of(name: str, raw: dict, line: int) -> str:
    present = [kind for kind in KINDS if kind in raw]
    if len(present) != 1:
        found = ", ".join(present) if present else "none"
        raise WorkflowError(f"node '{name}' needs exactly one of {', '.join(KINDS)} (found: {found})", line)
    return present[0]


def _target_of(name: str, kind: str, raw: dict, roles: set[str], actions: set[str]):
    value = raw[kind]
    line = _line(raw, kind)
    if kind == "role":
        _check_known(value, roles, "role", name, line)
        return value
    if kind == "gate":
        _check_text(value, f"node '{name}': gate must be a name", line)
        return value
    names = _as_names(value, name, kind, line)
    if kind == "action":
        for action in names:
            _check_known(action, actions, "action", name, line)
    return names


def _as_names(value, name: str, kind: str, line: int) -> list[str]:
    names = [value] if isinstance(value, str) else value
    if not isinstance(names, list) or not names or not all(isinstance(item, str) for item in names):
        raise WorkflowError(f"node '{name}': {kind} must be a name or a list of names", line)
    return list(names)


def _check_known(value, known: set[str], what: str, node: str, line: int) -> None:
    _check_text(value, f"node '{node}': {what} must be a name", line)
    if value not in known:
        raise WorkflowError(f"unknown {what} '{value}' in node '{node}'", line)


def _check_text(value, message: str, line: int) -> None:
    if not isinstance(value, str):
        raise WorkflowError(message, line)


def _check_options(name: str, kind: str, raw: dict) -> None:
    if "prompt" in raw and kind != "role":
        raise WorkflowError(f"node '{name}': 'prompt' only belongs to a role node", _line(raw, "prompt"))
    if "for_each" in raw:
        if kind not in ("role", "action") or raw["for_each"] != "repos":
            raise WorkflowError(f"node '{name}': 'for_each' must be 'repos' on a role or action node",
                                _line(raw, "for_each"))


def _transitions_of(name: str, on, raw: dict) -> dict[str, Transition]:
    if on is None:
        return {}
    line = _line(raw, "on")
    if not isinstance(on, dict):
        raise WorkflowError(f"node '{name}': 'on' must map results to nodes", line)
    return {result: _transition(name, result, target, on) for result, target in on.items()}


def _transition(name: str, result: str, target, on: dict) -> Transition:
    line = _line(on, result)
    if isinstance(target, str):
        return Transition(next=target)
    if not isinstance(target, dict) or set(target) - {"next", "max"} or not isinstance(target.get("next"), str):
        raise WorkflowError(f"node '{name}': '{result}' must be a node or a block with next (and max)", line)
    limit = target.get("max")
    if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or limit < 1):
        raise WorkflowError(f"node '{name}': max must be a positive integer", _line(target, "max", line))
    return Transition(next=target["next"], max=limit)


# -- graphe --------------------------------------------------------------------

def _check_transitions(raw_nodes: dict, nodes: dict[str, Node]) -> None:
    for node in nodes.values():
        on_lines = _on_block(raw_nodes[node.name])
        for result, transition in node.on.items():
            if transition.next not in nodes and transition.next not in END_NODES:
                raise WorkflowError(f"node '{node.name}': unknown target node '{transition.next}'",
                                    _line(on_lines, result))


def _check_branches(raw_nodes: dict, nodes: dict[str, Node]) -> None:
    for node in nodes.values():
        if node.kind != "parallel":
            continue
        line = _line(raw_nodes[node.name], "parallel")
        for branch in node.target:
            if branch not in nodes:
                raise WorkflowError(f"node '{node.name}': unknown branch node '{branch}'", line)
            _check_branch(node, nodes[branch], raw_nodes[branch], line)


def _check_branch(parent: Node, branch: Node, raw_branch: dict, line: int) -> None:
    if branch.kind not in ("role", "action"):
        raise WorkflowError(f"node '{parent.name}': branch '{branch.name}' must be a role or action node", line)
    if "on" in raw_branch:
        raise WorkflowError(f"branch '{branch.name}' of '{parent.name}' cannot have 'on'", _line(raw_branch, "on"))


def _check_reachable(raw_nodes: dict, nodes: dict[str, Node], start: str) -> None:
    seen, todo = set(), [start]
    while todo:
        current = todo.pop()
        if current in seen or current not in nodes:
            continue
        seen.add(current)
        todo.extend(_successors(nodes[current]))
    for name in nodes:
        if name not in seen:
            raise WorkflowError(f"node '{name}' is unreachable from start '{start}'", _line(raw_nodes, name))


def _successors(node: Node) -> list[str]:
    followers = [transition.next for transition in node.on.values()]
    return followers + (node.target if node.kind == "parallel" else [])


def _on_block(raw_node: dict):
    return raw_node.get("on") or {}


def _line(container, key, default: int = 0) -> int:
    return yamlish.line_of(container, key, default)
