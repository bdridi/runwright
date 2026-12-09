"""Le fichier de config commenté : chaque réglage de `config/default.toml`, ajouté en commentaire à une config qui ne le
donne pas. Seuls des commentaires s'ajoutent : aucune valeur ne change, aucune ligne du fichier n'est touchée.

Le gabarit est le texte des défauts, relu à chaque appel : un défaut ajouté plus tard y paraît.

    completed(text, level) -> (texte, nombre de réglages ajoutés)
    add_missing(path, level) -> les noms des réglages ajoutés au fichier
    complete(path, level) -> la ligne du rapport
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from runwright import config as configs

# Ce qui n'a de sens que pour toute la machine (un réglage ou une table) : le fichier d'un projet ne le reçoit pas.
MACHINE_ONLY = ("capacity.building.machine_lanes", "capacity.shaping.machine_lanes", "monitor", "dashboard", "costs",
                "agents.remote_control", "agents.first-mate", "charters.first-mate", "defects.home",
                "defects.recheck_minutes")

# La tête d'un fichier de la machine neuf. `<alias>` empêche de lire l'exemple comme une table.
MACHINE_PREAMBLE = """\
# La configuration de Runwright pour cette machine. Fusion, de la plus faible à la plus forte : les défauts du plugin
# < ce fichier < <projet>/.runwright/config.toml < les ordres d'une mission. Un réglage commenté montre son défaut.
# Le registre des projets s'ajoute à la fin du fichier, une table par projet :
# [projects.<alias>]
# project = "<owner>/<repo>"
# path = "<le dossier du projet>"

"""


@dataclass(frozen=True)
class _Setting:
    """Un réglage des défauts : sa table, sa clé, et ses lignes (la clé puis ses commentaires)."""

    table: tuple
    key: str
    lines: tuple

    @property
    def path(self) -> tuple:
        return (*self.table, self.key)

    @property
    def written_key(self) -> str:
        """La clé telle que les défauts l'écrivent, guillemets compris."""
        return self.lines[0].partition("=")[0].strip()

    @property
    def name(self) -> str:
        return ".".join((*self.table, self.written_key))


def completed(text: str, level: str) -> tuple[str, int]:
    """Le texte avec chaque réglage du niveau (`project` ou `machine`) qui lui manque, ajouté en commentaire, et leur
    nombre."""
    result, added = _completion(text, level)
    return result, len(added)


def add_missing(path: Path, level: str) -> list[str]:
    """Complète le fichier (absent : vide) ; ne l'écrit que si un réglage s'ajoute. Rend les noms des réglages ajoutés."""
    text = path.read_bytes().decode("utf-8") if path.is_file() else ""
    result, added = _completion(text, level)
    if added:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result.encode("utf-8"))
    return [setting.name for setting in added]


def complete(path: Path, level: str) -> str:
    """Comme `add_missing`, et rend la ligne du rapport."""
    added = add_missing(path, level)
    return f"{path}: {len(added)} settings added, commented" if added else f"{path}: already complete"


def _completion(text: str, level: str) -> tuple[str, list[_Setting]]:
    headers, settings = _template(configs._DEFAULT.read_text(encoding="utf-8"))
    missing = _missing(text, [setting for setting in settings if _belongs(setting, level)])
    if not missing:
        return text, []
    head = MACHINE_PREAMBLE if level == "machine" and not text.strip() else ""
    return head + _with_settings(text, missing, headers), missing


# ---------- le gabarit, tiré du texte des défauts ----------

def _template(defaults: str) -> tuple[dict, list[_Setting]]:
    """Les en-têtes de table (chemin -> lignes) et les réglages des défauts, dans leur ordre."""
    headers, settings, table = {}, [], ()
    for block in _blocks(defaults.splitlines()):
        if block[0].startswith("["):
            table = _table_of(block[0])
            headers[table] = block
        else:
            key = next(iter(tomllib.loads("\n".join(block))))
            settings.append(_Setting(table, key, block))
    return headers, settings


def _blocks(lines: list[str]):
    """Les blocs du texte : une ligne d'en-tête ou de clé, puis les lignes indentées ou en commentaire qui la suivent.
    Ce qui précède le premier bloc (le commentaire de tête du fichier) est laissé."""
    block = []
    for line in lines:
        if line and not line[0].isspace() and line[0] != "#":
            if block:
                yield tuple(block)
            block = [line]
        elif block and line.strip():
            block.append(line)
        elif block:
            yield tuple(block)
            block = []
    if block:
        yield tuple(block)


def _table_of(line: str) -> tuple | None:
    """Le chemin de la table qu'une ligne d'en-tête ouvre (`[a.b]`, `[[a]]`) ; None si ce n'en est pas une."""
    if not line.startswith("["):
        return None
    try:
        value = tomllib.loads(line)
    except tomllib.TOMLDecodeError:
        return None
    path = ()
    while isinstance(value, dict) and value:
        key, value = next(iter(value.items()))
        path = (*path, key)
    return path


def _belongs(setting: _Setting, level: str) -> bool:
    """La machine peut tout régler pour ses projets ; un projet, tout sauf `MACHINE_ONLY`."""
    if level == "machine":
        return True
    only = [tuple(dotted.split(".")) for dotted in MACHINE_ONLY]
    return not any(setting.path[:len(path)] == path for path in only)


def _missing(text: str, settings: list[_Setting]) -> list[_Setting]:
    """Les réglages que le fichier ne donne pas et dont il ne porte pas déjà la clé en commentaire."""
    values = configs.migrated_capacity(tomllib.loads(text))
    lines = _lines_by_table(text)
    return [setting for setting in settings
            if not _given(values, setting.path) and not _has_commented_key(lines, setting)]


def _has_commented_key(lines: set[tuple[tuple, str]], setting: _Setting) -> bool:
    """Une ligne `# <clé> =` de sa table, quelle que soit sa valeur : un défaut ou un commentaire changé n'est pas un
    réglage nouveau. Une seule espace au plus après `#` : les lignes d'explication en retrait ne comptent pas."""
    pattern = re.compile(rf"#\s?{re.escape(setting.written_key)}\s*=")
    return any(table == setting.table and pattern.match(line) for table, line in lines)


def _given(values, path: tuple) -> bool:
    for key in path:
        if not isinstance(values, dict) or key not in values:
            return False
        values = values[key]
    return True


def _lines_by_table(text: str) -> set[tuple[tuple, str]]:
    """Les lignes du fichier, chacune avec sa table : le dernier en-tête vu, actif ou commenté. Une ligne active rend la
    main à l'en-tête actif."""
    lines = text.splitlines(keepends=True)
    tables = _active_tables(lines)
    found, active, current = set(), (), ()
    for at, line in enumerate(lines):
        if at in tables:
            active = current = tables[at]
        elif _is_active(line):
            current = active
        elif re.match(r"#\s*\[", line):
            current = _table_of(line[1:].lstrip()) or current
        found.add((current, line.rstrip()))
    return found


# ---------- la place des réglages ajoutés ----------

def _with_settings(text: str, settings: list[_Setting], headers: dict) -> str:
    """Le texte et ses réglages ajoutés : dans leur table quand le fichier l'a, sinon à la fin sous son en-tête."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    tables = _active_tables(lines)
    inside = {table: _insertion_point(lines, tables, table) for table in {(), *tables.values()}}
    for table, at in sorted(inside.items(), key=lambda item: item[1], reverse=True):
        added = _commented([line for setting in settings if setting.table == table for line in setting.lines])
        if added and at == 0 and lines:
            added.append("\n")
        lines[at:at] = added
    return "".join(lines + _appended(lines, [s for s in settings if s.table not in inside], headers))


def _active_tables(lines: list[str]) -> dict:
    """La ligne de chaque en-tête actif du fichier, et la table qu'il ouvre. Un `[` dans une valeur n'en est pas un."""
    tables = {}
    for at, line in enumerate(lines):
        table = _table_of(line)
        if table and _between_statements(lines, at):
            tables[at] = table
    return tables


def _insertion_point(lines: list[str], tables: dict, table: tuple) -> int:
    """Après la dernière ligne active de la table et les commentaires indentés qui la continuent ; le haut du fichier
    pour une racine sans ligne active."""
    start = next((at for at, found in tables.items() if found == table), 0) if table else 0
    end = next((at for at in sorted(tables) if at > start or not table), len(lines))
    active = [at for at in range(start, end) if _is_active(lines[at])]
    if not active:
        return 0
    at = active[-1] + 1
    while at < end and lines[at][0] in " \t" and lines[at].strip().startswith("#"):
        at += 1
    while not _between_statements(lines, at):
        at += 1
    return at


def _is_active(line: str) -> bool:
    return bool(line.strip()) and not line.strip().startswith("#")


def _between_statements(lines: list[str], at: int) -> bool:
    """Vrai quand ce qui précède la ligne `at` est du TOML complet : on n'est dans aucune valeur sur plusieurs lignes."""
    try:
        tomllib.loads("".join(lines[:at]))
    except tomllib.TOMLDecodeError:
        return False
    return True


def _appended(lines: list[str], settings: list[_Setting], headers: dict) -> list[str]:
    """Les tables que le fichier n'a pas, en commentaire, dans l'ordre des défauts, une ligne vide avant chacune."""
    added = []
    for table in dict.fromkeys(setting.table for setting in settings):
        if lines or added:
            added.append("\n")
        added += _commented(headers[table])
        added += _commented([line for setting in settings if setting.table == table for line in setting.lines])
    return added


def _commented(lines) -> list[str]:
    return [f"# {line}\n" for line in lines]
