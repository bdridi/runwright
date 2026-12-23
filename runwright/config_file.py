"""The commented config file: every setting of `config/default.toml`, added as a comment to a config that does not give
it. Only comments are added: no value changes, no line of the file is touched.

The template is the text of the defaults, read again on each call: a default added later appears in it.

    completed(text, level) -> (text, number of settings added)
    add_missing(path, level) -> the names of the settings added to the file
    complete(path, level) -> the report line
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from runwright import config as configs

# What only makes sense for the whole machine (a setting or a table): a project's file does not get it.
MACHINE_ONLY = ("capacity.building.machine_lanes", "capacity.shaping.machine_lanes", "monitor", "dashboard", "bridge", "costs",
                "agents.remote_control", "agents.first-mate", "charters.first-mate", "defects.home",
                "defects.recheck_minutes")

# The head of a new machine file. `<alias>` keeps the example from being read as a table.
MACHINE_PREAMBLE = """\
# Runwright's configuration for this machine. Merge, from weakest to strongest: the plugin's defaults
# < this file < <project>/.runwright/config.toml < the orders of a mission. A commented setting shows its default.
# The project registry goes at the end of the file, one table per project:
# [projects.<alias>]
# project = "<owner>/<repo>"
# path = "<the project folder>"

"""


@dataclass(frozen=True)
class _Setting:
    """A setting of the defaults: its table, its key, and its lines (the key then its comments)."""

    table: tuple
    key: str
    lines: tuple

    @property
    def path(self) -> tuple:
        return (*self.table, self.key)

    @property
    def written_key(self) -> str:
        """The key as the defaults write it, quotes included."""
        return self.lines[0].partition("=")[0].strip()

    @property
    def name(self) -> str:
        return ".".join((*self.table, self.written_key))


def completed(text: str, level: str) -> tuple[str, int]:
    """The text with each setting of the level (`project` or `machine`) it lacks, added as a comment, and their
    number."""
    result, added = _completion(text, level)
    return result, len(added)


def add_missing(path: Path, level: str) -> list[str]:
    """Complete the file (absent: empty); only write it if a setting is added. Return the names of the added
    settings."""
    text = path.read_bytes().decode("utf-8") if path.is_file() else ""
    result, added = _completion(text, level)
    if added:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result.encode("utf-8"))
    return [setting.name for setting in added]


def complete(path: Path, level: str) -> str:
    """Like `add_missing`, and return the report line."""
    added = add_missing(path, level)
    return f"{path}: {len(added)} settings added, commented" if added else f"{path}: already complete"


def _completion(text: str, level: str) -> tuple[str, list[_Setting]]:
    headers, settings = _template(configs._DEFAULT.read_text(encoding="utf-8"))
    missing = _missing(text, [setting for setting in settings if _belongs(setting, level)])
    if not missing:
        return text, []
    head = MACHINE_PREAMBLE if level == "machine" and not text.strip() else ""
    return head + _with_settings(text, missing, headers), missing


# ---------- the template, taken from the text of the defaults ----------

def _template(defaults: str) -> tuple[dict, list[_Setting]]:
    """The table headers (path -> lines) and the settings of the defaults, in their order."""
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
    """The blocks of the text: a header or key line, then the indented or comment lines that follow it.
    What precedes the first block (the head comment of the file) is left out."""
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
    """The path of the table a header line opens (`[a.b]`, `[[a]]`); None if it is not one."""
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
    """The machine may set everything for its projects; a project, everything but `MACHINE_ONLY`."""
    if level == "machine":
        return True
    only = [tuple(dotted.split(".")) for dotted in MACHINE_ONLY]
    return not any(setting.path[:len(path)] == path for path in only)


def _missing(text: str, settings: list[_Setting]) -> list[_Setting]:
    """The settings the file does not give and whose key it does not already hold as a comment."""
    values = configs.migrated_capacity(tomllib.loads(text))
    lines = _lines_by_table(text)
    return [setting for setting in settings
            if not _given(values, setting.path) and not _has_commented_key(lines, setting)]


def _has_commented_key(lines: set[tuple[tuple, str]], setting: _Setting) -> bool:
    """A `# <key> =` line of its table, whatever its value: a changed default or comment is not a new setting. One space
    at most after `#`: the indented explanation lines do not count."""
    pattern = re.compile(rf"#\s?{re.escape(setting.written_key)}\s*=")
    return any(table == setting.table and pattern.match(line) for table, line in lines)


def _given(values, path: tuple) -> bool:
    for key in path:
        if not isinstance(values, dict) or key not in values:
            return False
        values = values[key]
    return True


def _lines_by_table(text: str) -> set[tuple[tuple, str]]:
    """The lines of the file, each with its table: the last header seen, active or commented. An active line gives
    control back to the active header."""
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


# ---------- where the added settings go ----------

def _with_settings(text: str, settings: list[_Setting], headers: dict) -> str:
    """The text and its added settings: in their table when the file has it, else at the end under its header."""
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
    """The line of each active header of the file, and the table it opens. A `[` inside a value is not one."""
    tables = {}
    for at, line in enumerate(lines):
        table = _table_of(line)
        if table and _between_statements(lines, at):
            tables[at] = table
    return tables


def _insertion_point(lines: list[str], tables: dict, table: tuple) -> int:
    """After the last active line of the table and the indented comments that continue it; the top of the file for a
    root without an active line."""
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
    """True when what precedes line `at` is complete TOML: we are inside no multi-line value."""
    try:
        tomllib.loads("".join(lines[:at]))
    except tomllib.TOMLDecodeError:
        return False
    return True


def _appended(lines: list[str], settings: list[_Setting], headers: dict) -> list[str]:
    """The tables the file does not have, as comments, in the order of the defaults, an empty line before each."""
    added = []
    for table in dict.fromkeys(setting.table for setting in settings):
        if lines or added:
            added.append("\n")
        added += _commented(headers[table])
        added += _commented([line for setting in settings if setting.table == table for line in setting.lines])
    return added


def _commented(lines) -> list[str]:
    return [f"# {line}\n" for line in lines]
