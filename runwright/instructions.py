"""The instruction files of a role, resolved layer by layer (core, method, extends), those of a project, and their
fingerprint (ADR 0002)."""

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from runwright import named, philosophy
from runwright.config import plugin_root, runwright_home
from runwright.scope import home_repo

GUIDES = ("ddd", "ux")  # the design skills an agent loads on top of its rules
AGENTS = ("first-mate", "captain")  # outside the roles table: each has the skill of its name
HEADING = re.compile(r"#{2,6} (.+)")
FENCES = ("```", "~~~")
PRECEDENCE = ("Precedence: your core (the skill) and the charters, gates and trust the run enforces always win; "
              "then the project, then the machine, then the plugin.")


@dataclass(frozen=True)
class RoleFile:
    kind: str  # core | method | extend
    layer: str  # plugin | machine | project
    path: Path


@dataclass(frozen=True)
class InstructionFile:
    name: str  # `<layer>:<path inside the layer>`, never an absolute path
    path: Path


def role_files(role: str, skill: str, project_dir: str | None, plugin_dir: Path | None = None) -> list[RoleFile]:
    """The files of a role, in their reading order: its core, its method, then what the layers add."""
    shipped = (plugin_dir or plugin_root()) / "skills" / skill
    layers = _layer_folders(project_dir)
    found = [RoleFile("core", "plugin", shipped / "SKILL.md"), _method(role, shipped, layers), *_extends(role, layers)]
    return [file for file in found if file.path.is_file()]


def reading(role: str, skill: str, project_dir: str | None, plugin_dir: Path | None = None) -> str:
    """What a turn reads besides its core: the method alone, or each file with the precedence."""
    files = [file for file in role_files(role, skill, project_dir, plugin_dir) if file.kind != "core"]
    if not files:
        return ""
    if all(file.layer == "plugin" for file in files):
        return f"Read your method before you start: {files[0].path}"
    listed = [f"- {_label(file)}: {file.path}" for file in files]
    return "\n".join(["Read these files before you start, in this order:", *listed, PRECEDENCE])


def describe(role: str, skill: str, project_dir: str | None, plugin_dir: Path | None = None) -> str:
    """The core of a role, what it reads besides, the skills and rules its config names, then the philosophy: what an
    agent without a prompt asks to read."""
    core = (plugin_dir or plugin_root()) / "skills" / skill / "SKILL.md"
    lines = [f"Core: the skill /runwright:{skill} ({core})", reading(role, skill, project_dir, plugin_dir),
             named.section(named.of(role, project_dir)), philosophy.section(role, project_dir, plugin_dir)]
    return "\n".join(line for line in lines if line)


def role_and_agent_skills(config: dict) -> dict[str, str]:
    """The skill of each role of the config, then of each agent."""
    return {**_role_skills(config), **{agent: agent for agent in AGENTS}}


def layer_problems(folder: Path, skills: dict[str, str], plugin_dir: Path | None = None) -> list[tuple[str, str]]:
    """What is wrong in the role files of a layer, `(finding, remedy)`: a name or a heading, never the prose."""
    problems = []
    for path in sorted(folder.glob("*.md")):
        role, _, suffix = path.stem.partition(".")
        problems += _name_problems(path, role, suffix)
        if suffix == "override" and role in skills:
            problems += _redefined_sections(path, (plugin_dir or plugin_root()) / "skills" / skills[role] / "SKILL.md")
    return problems


def effective_files(config: dict, plugin_dir: Path | None = None) -> list[InstructionFile]:
    """The files that exist, in order: the plugin's, those of the machine then of the project (the role files, then the
    layer's philosophy), what the config names for each role, the `AGENTS.md` of the repos."""
    plugin_dir = plugin_dir or plugin_root()
    roles = _files_of_every_role(config, plugin_dir)
    thought = philosophy.files(config.get("project_dir"), plugin_dir)
    return [*_plugin_files(roles, plugin_dir), *_philosophy_files(thought, "plugin"),
            *_layer_files(roles, "machine"), *_philosophy_files(thought, "machine"),
            *_layer_files(roles, "project"), *_philosophy_files(thought, "project"),
            *[InstructionFile(name, path) for name, path in named.files(config)], *_agents_files(config)]


def fingerprint(store, config: dict, plugin_dir: Path | None = None) -> dict:
    """The fingerprint of the effective instructions, `{hash, files: [{path, hash}]}`; the database keeps each text."""
    files = [{"path": file.name, "hash": _keep_text(store, file.path)}
             for file in effective_files(config, plugin_dir)]
    return {"hash": _set_hash(files), "files": files}


def _layer_folders(project_dir: str | None) -> list[tuple[str, Path]]:
    """The role folders of the layers above the plugin, from weakest to strongest."""
    folders = [("machine", runwright_home() / "roles")]
    if project_dir:
        folders.append(("project", Path(project_dir) / ".runwright" / "roles"))
    return folders


def _method(role: str, shipped: Path, folders: list[tuple[str, Path]]) -> RoleFile:
    """The only method read: the override of the strongest layer that has one, else the plugin's."""
    overrides = [RoleFile("method", layer, folder / f"{role}.override.md") for layer, folder in reversed(folders)]
    return next((file for file in overrides if file.path.is_file()), RoleFile("method", "plugin", shipped / "method.md"))


def _extends(role: str, folders: list[tuple[str, Path]]) -> list[RoleFile]:
    """The additions, from the weakest layer to the strongest; `<role>.md` is one, read before `<role>.extend.md`."""
    return [RoleFile("extend", layer, folder / name)
            for layer, folder in folders for name in (f"{role}.md", f"{role}.extend.md")]


def _label(file: RoleFile) -> str:
    overridden = file.kind == "method" and file.layer != "plugin"
    return f"{file.kind} ({file.layer}{' override' if overridden else ''})"


def _name_problems(path: Path, role: str, suffix: str) -> list[tuple[str, str]]:
    if suffix not in ("", "override", "extend"):
        return [(f"{path.name}: unknown suffix '.{suffix}.md'",
                 f"name it {role}.override.md, {role}.extend.md or {role}.md")]
    if suffix == "extend" and path.with_name(f"{role}.md").is_file():
        return [(f"{role}.md and {role}.extend.md both extend {role}", f"merge them into {role}.extend.md")]
    return []


def _redefined_sections(override: Path, core: Path) -> list[tuple[str, str]]:
    """The headings of the override the core already holds, quoted as the core writes them."""
    if not core.is_file():
        return []
    of_core = {title.casefold(): title for title in _headings(core)}
    redefined = dict.fromkeys(title.casefold() for title in _headings(override) if title.casefold() in of_core)
    return [(f"{override.name}: an override cannot redefine the core section '{of_core[title]}'",
             "drop that section: the core always wins") for title in redefined]


def _headings(path: Path) -> list[str]:
    """The headings of level 2 to 6, outside code blocks."""
    titles, fenced = [], False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith(FENCES):
            fenced = not fenced
        elif not fenced and (heading := HEADING.match(line)):
            titles.append(heading[1].strip())
    return titles


def _role_skills(config: dict) -> dict[str, str]:
    return {role: spec.get("skill", role) for role, spec in config.get("roles", {}).items()}


def _files_of_every_role(config: dict, plugin_dir: Path) -> list[RoleFile]:
    """What the roles of the config read, in its order."""
    return [file for role, skill in _role_skills(config).items()
            for file in role_files(role, skill, config.get("project_dir"), plugin_dir)]


def _plugin_files(roles: list[RoleFile], plugin_dir: Path) -> list[InstructionFile]:
    """The core and method of each role, then the guides; a shared file is named only once."""
    guides = [plugin_dir / "skills" / guide / "SKILL.md" for guide in GUIDES]
    paths = [file.path for file in roles if file.layer == "plugin"] + [path for path in guides if path.is_file()]
    return [InstructionFile(f"plugin:{path.relative_to(plugin_dir).as_posix()}", path) for path in dict.fromkeys(paths)]


def _layer_files(roles: list[RoleFile], layer: str) -> list[InstructionFile]:
    return [InstructionFile(f"{layer}:roles/{file.path.name}", file.path) for file in roles if file.layer == layer]


def _philosophy_files(thought: list[tuple[str, str, Path]], layer: str) -> list[InstructionFile]:
    return [InstructionFile(f"{layer}:{inside}", path) for found, inside, path in thought if found == layer]


def _agents_files(config: dict) -> list[InstructionFile]:
    """The `AGENTS.md` of each repo, the home repo first; another repo is named by its name, never its path."""
    project_dir, repos = config.get("project_dir"), config.get("repos")
    if not project_dir or not repos:
        return []
    home = home_repo(repos)
    named = [("project:AGENTS.md", home)]
    named += [(f"project:repos/{repo['name']}/AGENTS.md", repo) for repo in repos if repo is not home]
    files = [InstructionFile(name, Path(project_dir) / repo["path"] / "AGENTS.md") for name, repo in named]
    return [file for file in files if file.path.is_file()]


def _keep_text(store, path: Path) -> str:
    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    store.keep_instruction_text(digest, content.decode("utf-8", errors="replace"))
    return digest


def _set_hash(files: list[dict]) -> str:
    pairs = sorted((file["path"], file["hash"]) for file in files)
    return sha256("\n".join(f"{path}\t{digest}" for path, digest in pairs).encode()).hexdigest()
