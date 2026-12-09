"""Les commandes du director, pour l'onglet Commands du Shipyard : les slash commands lues dans l'en-tête des skills,
les commandes du terminal lues dans le parseur de la CLI. Rien n'est écrit ici de ce qu'une commande dit ou montre :
une nouvelle commande apparaît d'elle-même, et sans exemple elle fait échouer les tests."""

import re
from pathlib import Path

from runwright.config import plugin_root

QUOTED = re.compile(r"'(.*)'$")


def view(parser, skills: Path | None = None) -> dict:
    """`parser` : le parseur de la CLI ; `skills` : le dossier des skills du plugin."""
    return {"slash": slash_commands(skills or plugin_root() / "skills"), "terminal": terminal_commands(parser)}


def slash_commands(skills: Path) -> list[dict]:
    """Un skill est une commande du director quand son en-tête dit son `usage` ; les rôles, les agents et les règles
    communes n'en ont pas."""
    found = (_slash(folder.name, _front_matter(folder / "SKILL.md")) for folder in sorted(skills.iterdir()))
    return [command for command in found if command]


def terminal_commands(parser) -> list[dict]:
    """Une commande de la CLI est au director quand elle a des exemples (`examples=` de sa déclaration)."""
    commands = next(action for action in parser._actions if action.dest == "command").choices
    return [_terminal(name, sub) for name, sub in commands.items() if getattr(sub, "examples", None) is not None]


def _slash(skill: str, header: dict) -> dict | None:
    if "usage" not in header:
        return None
    return {"name": skill, "usage": header["usage"], "what": _first_sentence(header.get("description", "")),
            "examples": header.get("examples", [])}


def _terminal(name: str, sub) -> dict:
    usage = " ".join(sub.format_usage().removeprefix("usage:").replace("[-h] ", "").split())
    return {"name": name, "usage": usage, "what": sub.description or "", "examples": list(sub.examples)}


def _front_matter(path: Path) -> dict:
    """Les clés de l'en-tête d'un skill : `clé: valeur` et `clé:` suivi de lignes `  - valeur` ; une valeur peut
    être entre apostrophes (YAML lirait ` #` comme un commentaire)."""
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
    """Une ligne : la description jusqu'à son premier point ou son premier « : »."""
    return re.split(r"(?<=\.) |: ", text, maxsplit=1)[0].rstrip(".") + "."
