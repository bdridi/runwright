"""The rules and the skills the config names for a role or an agent, wherever they live (ADR 0002, amendment of
2026-12-26): `[roles.<role>] rules` and `skills`, `[agents.<agent>]` likewise, `[skills] paths`. An entry is a path, a skill's
name, or comes from an installed plugin (`<plugin>[@<marketplace>]:<what>`, ADR 0013)."""

import re
from dataclasses import dataclass
from pathlib import Path

from runwright import installed_plugins
from runwright.config import load_config

AGENTS = ("first-mate", "captain")  # outside the roles table: `[agents.<agent>]` names what they read
MACHINE_AGENTS = ("first-mate",)  # serves every project: only the machine's config names what it reads
SKILL_FILE = "SKILL.md"
_PLUGIN_NAME = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_FROM_PLUGIN = re.compile(rf"(?P<plugin>{_PLUGIN_NAME}(?:@{_PLUGIN_NAME})?):(?P<what>.*)", re.DOTALL)
LOAD_LINE = ("Before you start, load these skills too, each by its name; read its file when your tool has no skill "
             "of that name, or has another one under it:")
RULES_LINE = "Your rules, each under its id; your core and your role files win over them:"


@dataclass(frozen=True)
class Skill:
    name: str
    path: Path  # its `SKILL.md`


@dataclass(frozen=True)
class Rule:
    id: str  # its file name without `.md`
    path: Path

    @property
    def text(self) -> str:
        return self.path.read_text(encoding="utf-8", errors="replace").strip()


@dataclass(frozen=True)
class Named:
    skills: tuple = ()
    rules: tuple = ()
    problems: tuple = ()  # `(finding, remedy)`, one per entry that could not be read as written


def of(role: str, project_dir: str | None, config: dict | None = None) -> Named:
    """What the config names for a role or an agent: its skills, its rules, and what could not be read."""
    config = _config_of(role, project_dir, config)
    table, base = _table(config, role), _base(role, project_dir)
    skill_entries = _readable(table.get("skills"), base, role, _is_path)
    skills, unread_skills = _skills(skill_entries, _skill_folders(config, base), base)
    rules, unread_rules = _rules(_readable(table.get("rules"), base, role), base)
    where = f"[{_table_name(config, role)}]"
    problems = [(f"{role}: {finding}", f"{remedy} in {where}") for finding, remedy in unread_skills + unread_rules]
    return Named(tuple(skills), tuple(rules), tuple(problems))


def section(found: Named) -> str:
    """What a turn is told of them: the skills to load before starting, then the text of each rule."""
    blocks = []
    if found.skills:
        blocks.append("\n".join([LOAD_LINE, *[f"- {skill.name} ({skill.path})" for skill in found.skills]]))
    if found.rules:
        blocks.append("\n".join([RULES_LINE, *[f"### Rule {rule.id}\n{rule.text}" for rule in found.rules]]))
    return "\n\n".join(blocks)


def files(config: dict) -> list[tuple[str, Path]]:
    """What the roles of the config read by name, `(named:<role>/..., path)`: never a place on the disk."""
    listed = []
    for role in config.get("roles", {}):
        found = of(role, config.get("project_dir"), config)
        listed += [(f"named:{role}/skills/{skill.name}/{SKILL_FILE}", skill.path) for skill in found.skills]
        listed += [(f"named:{role}/rules/{rule.id}.md", rule.path) for rule in found.rules]
    return listed


def problems(config: dict, agents: bool = True) -> list[tuple[str, str]]:
    """What the roles of the config (and its agents) name and cannot read, `(finding, remedy)`."""
    names = [*config.get("roles", {}), *(AGENTS if agents else ())]
    return [problem for name in names for problem in of(name, config.get("project_dir"), config).problems]


def _config_of(role: str, project_dir: str | None, config: dict | None) -> dict:
    if role in MACHINE_AGENTS:
        return load_config(None)
    return config if config is not None else load_config(project_dir)


def _base(role: str, project_dir: str | None) -> Path | None:
    """The folder a relative path counts from: the project's; an agent of the machine has none."""
    return Path(project_dir) if project_dir and role not in MACHINE_AGENTS else None


def _table_name(config: dict, role: str) -> str:
    return f"roles.{role}" if role in config.get("roles", {}) else f"agents.{role}"


def _table(config: dict, role: str) -> dict:
    kind, _, name = _table_name(config, role).partition(".")
    table = (config.get(kind) or {}).get(name)
    return table if isinstance(table, dict) else {}


def _entries(value) -> list[str]:
    """The entries of a key: a list, or a lone string read as a list of one."""
    found = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    return [entry for entry in found if isinstance(entry, str) and entry.strip()]


def _readable(value, base: Path | None, role: str, is_path=lambda entry: True) -> list[str]:
    """The entries to read now. Without a project, a relative entry waits for one: each project checks it from its own
    folder; an agent of the machine never has one, so its entry stays and is reported."""
    waits = base is None and role not in MACHINE_AGENTS
    return [entry for entry in _entries(value) if not (waits and is_path(entry) and _is_relative(entry))]


def _is_relative(entry: str) -> bool:
    """Whether the entry counts from a project's folder: one from a plugin never does."""
    return not _FROM_PLUGIN.fullmatch(entry) and not Path(entry).expanduser().is_absolute()


def _skill_folders(config: dict, base: Path | None) -> list[Path]:
    """The folders a skill is looked up in by its name, in their order."""
    paths = [_resolved(entry, base) for entry in _entries((config.get("skills") or {}).get("paths"))]
    return [path for path in paths if path is not None]


def _resolved(entry: str, base: Path | None) -> Path | None:
    """The path an entry names: `~` is the home folder, a relative one counts from the project's folder."""
    path = Path(entry).expanduser()
    if path.is_absolute():
        return path
    return base / path if base else None


def _skills(entries: list[str], folders: list[Path], base: Path | None) -> tuple[list[Skill], list[tuple[str, str]]]:
    skills, found_problems = {}, []
    for entry in entries:
        try:
            skill = _skill(entry, folders, base)
        except installed_plugins.NotInstalled as unread:
            found_problems.append((f"skill '{entry}': {unread.finding}", unread.remedy))
            continue
        if skill is None:
            found_problems.append(_skill_not_found(entry))
        elif skills.setdefault(skill.name, skill).path != skill.path:
            found_problems.append((f"skill '{entry}': another '{skill.name}' is named first, this one is not read",
                                   "name one of them"))
    return list(skills.values()), found_problems


def _skill(entry: str, folders: list[Path], base: Path | None) -> Skill | None:
    """The skill of an entry, under the name a turn is given."""
    from_plugin = _FROM_PLUGIN.fullmatch(entry)
    if from_plugin:
        return _plugin_skill(from_plugin["plugin"], from_plugin["what"])
    file = _skill_file(entry, folders, base)
    return Skill(file.parent.name, file) if file else None


def _plugin_skill(plugin: str, name: str) -> Skill | None:
    """A plugin's skill, under the name Claude Code gives it: never with the marketplace."""
    file = _in_plugin(plugin, f"skills/{name}/{SKILL_FILE}")
    if not re.fullmatch(_PLUGIN_NAME, name) or file is None or not file.is_file():
        return None
    return Skill(f"{plugin.partition('@')[0]}:{name}", file)


def _in_plugin(plugin: str, relative: str) -> Path | None:
    """The path `relative` names strictly inside the plugin's folder, there or not; None when it leaves that folder."""
    folder = installed_plugins.folder(plugin)
    path = folder / relative
    inside = not Path(relative).is_absolute() and folder.resolve() in path.resolve().parents
    return path if inside else None


def _skill_file(entry: str, folders: list[Path], base: Path | None) -> Path | None:
    """The `SKILL.md` of an entry: a path names its folder (or the file itself), a name is looked up in the folders."""
    if _is_path(entry):
        path = _resolved(entry, base)
        candidates = [] if path is None else [path if path.name == SKILL_FILE else path / SKILL_FILE]
    else:
        candidates = [folder / entry / SKILL_FILE for folder in folders]
    return next((file for file in candidates if file.is_file()), None)


def _is_path(entry: str) -> bool:
    return "/" in entry or entry.startswith(("~", "."))


def _skill_not_found(entry: str) -> tuple[str, str]:
    from_plugin = _FROM_PLUGIN.fullmatch(entry)
    if from_plugin:
        return _not_in_plugin("skill", entry, from_plugin["plugin"])
    return f"skill '{entry}' not found", _skill_remedy(entry)


def _not_in_plugin(kind: str, entry: str, plugin: str) -> tuple[str, str]:
    return f"{kind} '{entry}': not found in the plugin '{plugin}'", "fix the entry, or remove it"


def _skill_remedy(entry: str) -> str:
    if _is_path(entry):
        return f"name a folder that holds a {SKILL_FILE}, or remove it from skills"
    return "install it in a folder of [skills] paths, or give its path in skills"


def _rules(entries: list[str], base: Path | None) -> tuple[list[Rule], list[tuple[str, str]]]:
    rules, found_problems = {}, []
    for entry in entries:
        try:
            path = _rule_path(entry, base)
        except installed_plugins.NotInstalled as unread:
            found_problems.append((f"rule '{entry}': {unread.finding}", unread.remedy))
            continue
        if path is None or not path.exists():
            found_problems.append(_rule_not_found(entry, path))
            continue
        paths = _rule_paths(path)
        if not paths:
            found_problems.append((f"rule folder '{entry}' holds no rule", "name a folder with markdown files in rules"))
        for file in paths:
            first = rules.setdefault(file.stem, Rule(file.stem, file))
            if first.path.resolve() != file.resolve():
                found_problems.append((f"rule '{file.stem}' is named twice ({first.path} is read, not {file})",
                                       "name one of them in rules"))
    return list(rules.values()), found_problems


def _rule_path(entry: str, base: Path | None) -> Path | None:
    from_plugin = _FROM_PLUGIN.fullmatch(entry)
    if from_plugin:
        return _in_plugin(from_plugin["plugin"], from_plugin["what"])
    return _resolved(entry, base)


def _rule_paths(path: Path) -> list[Path]:
    """A file is one rule; a folder gives every markdown file it holds, subfolders included (a linked subfolder is
    not entered)."""
    return sorted(path.rglob("*.md")) if path.is_dir() else [path]


def _rule_not_found(entry: str, path: Path | None) -> tuple[str, str]:
    from_plugin = _FROM_PLUGIN.fullmatch(entry)
    if from_plugin:
        return _not_in_plugin("rule", entry, from_plugin["plugin"])
    return f"rule '{entry}' not found", _rule_remedy(path)


def _rule_remedy(path: Path | None) -> str:
    if path is None:
        return "give an absolute path (a relative one counts from a project's folder) in rules"
    return "fix the path, or remove it from rules"
