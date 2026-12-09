"""The director's commands, for the Commands tab of the Shipyard: the slash commands read in the header of the skills,
the terminal commands read in the CLI's parser. Nothing of what a command says or shows is written here: a new command
appears by itself, and without an example it makes the tests fail."""

import re
from pathlib import Path

from runwright.config import plugin_root

QUOTED = re.compile(r"'(.*)'$")


def view(parser, skills: Path | None = None) -> dict:
    """`parser`: the CLI's parser; `skills`: the plugin's skills folder."""
    return {"slash": slash_commands(skills or plugin_root() / "skills"), "terminal": terminal_commands(parser)}


def slash_commands(skills: Path) -> list[dict]:
    """A skill is a director's command when its header gives its `usage`; the roles, the agents and the common rules
    have none."""
    found = (_slash(folder.name, _front_matter(folder / "SKILL.md")) for folder in sorted(skills.iterdir()))
    return [command for command in found if command]


def terminal_commands(parser) -> list[dict]:
    """A CLI command is the director's when it has examples (`examples=` of its declaration)."""
    commands = next(action for action in parser._actions if action.dest == "command").choices
    return [_terminal(name, sub) for name, sub in commands.items() if getattr(sub, "examples", None) is not None]


def _slash(skill: str, header: dict) -> dict | None:
    if "usage" not in header:
        return None
    return {"name": skill, "usage": header["usage"], "what": _first_sentence(header.get("description", "")),
            "examples": header.get("examples", [])}


def _terminal(name: str, sub) -> dict:
    usage = " ".join(sub.format_usage().removeprefix("usage:").replace("[-h]", "").split())
    return {"name": name, "usage": usage, "what": sub.description or "", "examples": list(sub.examples)}


def _front_matter(path: Path) -> dict:
    """The keys of a skill's header: `key: value` and `key:` followed by `  - value` lines; a value may be between
    apostrophes (YAML would read ` #` as a comment)."""
    header, key = {}, ""
    for line in path.read_text(encoding="utf-8").split("\n")[1:]:
        if line == "---":
            break
        if line.startswith("  - ") and key:
            header[key].append(_unquote(line[4:]))
        elif ": " in line or line.endswith(":"):
            key, _, value = line.partition(":")
            header[key] = _unquote(value.strip()) if value.strip() else []
    return header


def _unquote(text: str) -> str:
    quoted = QUOTED.match(text) if text.startswith("'") else None
    return quoted.group(1).replace("''", "'") if quoted else text


def _first_sentence(text: str) -> str:
    """One line: the description up to its first period or its first ": "."""
    return re.split(r"(?<=\.) |: ", text, maxsplit=1)[0].rstrip(".") + "."
