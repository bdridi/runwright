"""The config file as a text the director owns: every setting of `config/default.toml` is added as a comment to a config
that does not give it (no value changes, no line of the file is touched), a setting they chose is written in its place, and
the example's rules and skills are made active on their yes.

The template is the text of the defaults, read again on each call: a default added later appears in it. A setting the
example (`config/example.toml`: a harness attached to each role) gives is written with the example's value, so
uncommenting its line is enough.

    completed(text, level) -> (text, number of settings added)
    add_missing(path, level) -> the names of the settings added to the file
    complete(path, level) -> the report line
    is_set(path, table, key) -> whether the file itself gives the setting
    attached_roles(path) -> the roles the file itself names a rule or a skill for
    example() -> the values of the example
    attach_example(path) -> the roles whose example lines are now active in the file
    write_value(path, table, key, value)
"""

import json
import os
import re
import shutil
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from runwright import config as configs

# What only makes sense for the whole machine (a setting or a table): a project's file does not get it.
MACHINE_ONLY = ("capacity.building.machine_lanes", "capacity.shaping.machine_lanes", "monitor", "dashboard", "bridge", "costs",
                "agents.remote_control", "agents.first-mate", "charters.first-mate", "defects.home",
                "defects.recheck_minutes")

EXAMPLE = configs._DEFAULT.with_name("example.toml")
COMMENT_COLUMN = 31  # where the comment of a setting starts in the defaults

# The head of a new machine file. `<alias>` keeps the example from being read as a table.
MACHINE_PREAMBLE = """\
# Runwright's configuration for this machine. Merge, from weakest to strongest: the plugin's defaults
# < this file < <project>/.runwright/config.toml < the orders of a mission. A commented setting shows its default;
# a role's `rules` and `skills`, empty by default, show an example to uncomment (or `/runwright:setup` offers it).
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
    result, added = _completion(_text_of(path), level)
    if added:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result.encode("utf-8"))
    return [setting.name for setting in added]


def complete(path: Path, level: str) -> str:
    """Like `add_missing`, and return the report line."""
    added = add_missing(path, level)
    return f"{path}: {len(added)} settings added, commented" if added else f"{path}: already complete"


def is_set(path: Path, table: str, key: str) -> bool:
    """True when the file itself gives the setting, even empty; the defaults do not count, nor a comment."""
    return _given(tomllib.loads(_text_of(path)), (table, key))


def attached_roles(path: Path) -> list[str]:
    """The roles the file itself names a rule or a skill for, in its order; with none, the roles are bare."""
    roles = tomllib.loads(_text_of(path)).get("roles", {})
    return [role for role, table in roles.items() if _names_rules_or_skills(table)]


def write_value(path: Path, table: str, key: str, value: str) -> None:
    """Write the setting in the file (absent: created): its line changes, or is added, and nothing else.

    A file that is not valid, or whose form leaves no place for the line (`bridge = { ... }`), is a ValueError and stays
    as it is."""
    text = _text_of(path)
    wanted = configs.merge(tomllib.loads(text), {table: {key: value}})
    result = _with_value(text, (table,), key, json.dumps(value, ensure_ascii=False))
    if not _gives_back(result, wanted):
        raise ValueError(f"[{table}] {key} has no place in the present form of the file")
    if result != text:
        _replace_text(path, result)


def _names_rules_or_skills(table: dict) -> bool:
    """A list or a lone string, not empty."""
    named = (table.get("rules"), table.get("skills"))
    return any(isinstance(entries, (list, str)) and bool(entries) for entries in named)


def example() -> dict:
    """The values of `config/example.toml`: a harness attached to each role."""
    return tomllib.loads(EXAMPLE.read_text(encoding="utf-8")) if EXAMPLE.is_file() else {}


def attach_example(path: Path) -> list[str]:
    """Make the example's rules and skills active for each of its roles (absent file: created); return these roles.

    All of them or none: a form that leaves no place for a line is a ValueError, and the file stays as it is."""
    roles = example()["roles"]
    text = _text_of(path)
    for role, keys in roles.items():
        for key, value in keys.items():
            wanted = configs.merge(tomllib.loads(text), {"roles": {role: {key: value}}})
            text = _with_example_line(text, ("roles", role), key, value)
            if not _gives_back(text, wanted):
                raise ValueError(f"[roles.{role}] {key} has no place in the present form of {path}")
    _replace_text(path, text)
    return list(roles)


def _gives_back(text: str, values: dict) -> bool:
    """The guard of a rewritten file: it parses, and holds these values and no others."""
    return _parses(text) and tomllib.loads(text) == values


def _text_of(path: Path) -> str:
    return path.read_bytes().decode("utf-8") if path.is_file() else ""


def _replace_text(path: Path, text: str) -> None:
    """In one go: the file is never seen half written. Its permissions stay, and nobody else reads it meanwhile; a link
    still leads to it."""
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not os.access(target, os.W_OK):
        raise PermissionError(f"{target} is read-only")
    descriptor, staging = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)  # readable by its owner only
    try:
        with open(descriptor, "wb") as file:
            file.write(text.encode("utf-8"))
        if target.exists():
            shutil.copymode(target, staging)
        os.replace(staging, target)
    finally:
        Path(staging).unlink(missing_ok=True)


def _completion(text: str, level: str) -> tuple[str, list[_Setting]]:
    headers, settings = _template(configs._DEFAULT.read_text(encoding="utf-8"))
    examples = example()
    settings = [_exampled(setting, examples) for setting in settings]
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


def _exampled(setting: _Setting, example: dict) -> _Setting:
    """The setting written with the value the example gives it, its comment moved to the line below; unchanged when
    the example says nothing of it."""
    if not _given(example, setting.path):
        return setting
    value = example
    for key in setting.path:
        value = value[key]
    _, marker, comment = setting.lines[0].partition(" # ")
    moved = (" " * COMMENT_COLUMN + "# " + comment,) if marker else ()
    written = f"{setting.written_key} = {json.dumps(value, ensure_ascii=False)}"
    return _Setting(setting.table, setting.key, (written, *moved, *setting.lines[1:]))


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
        return _first_path(tomllib.loads(line))
    except tomllib.TOMLDecodeError:
        return None


def _first_path(value) -> tuple:
    """The keys that lead to the first value: `{"a": {"b": 1}}` -> `("a", "b")`."""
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
        else:
            current = _commented_table(line) or current
        found.add((current, line.rstrip()))
    return found


def _commented_table(line: str) -> tuple | None:
    """The path of the table a commented header line opens (`# [a.b]`); None if it is not one."""
    return _table_of(line[1:].lstrip()) if re.match(r"#\s*\[", line) else None


# ---------- where the added settings go ----------

def _with_settings(text: str, settings: list[_Setting], headers: dict) -> str:
    """The text and its added settings: in their table when the file has it, active or
    else commented, else at the end under its header."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    tables = _active_tables(lines)
    active = {table: _insertion_point(lines, tables, table) for table in {(), *tables.values()}}
    inside = {**_commented_places(lines), **active}
    for table, at in sorted(inside.items(), key=lambda item: item[1], reverse=True):
        added = _commented([line for setting in settings if setting.table == table for line in setting.lines])
        if added and at == 0 and lines:
            added.append("\n")
        lines[at:at] = added
    return "".join(lines + _appended(lines, [s for s in settings if s.table not in inside], headers))


def _commented_places(lines: list[str]) -> dict:
    """Each table the file opens with a commented header, and the place for its settings under the first one. A header
    inside a multi-line value is not one."""
    places = {}
    for at, line in enumerate(lines):
        table = _commented_table(line)
        if table and table not in places and _between_statements(lines, at):
            places[table] = _commented_insertion_point(lines, at)
    return places


def _commented_insertion_point(lines: list[str], header: int) -> int:
    """After the last commented setting of the block, whole even when its value is wrapped over several comments, and
    the indented comments that continue it; under the header when the block has no setting."""
    end = _commented_block_end(lines, header)
    last = max(at for at in range(header, end) if at == header or _is_commented_setting(lines[at]))
    at = last + 1
    while at < end and not _parses(_uncommented(lines[last:at])):
        at += 1
    while at < end and _continues_a_comment(lines[at]):
        at += 1
    return at


def _commented_block_end(lines: list[str], header: int) -> int:
    """The next header, commented or not, or the next active line."""
    return next((at for at in range(header + 1, len(lines)) if _is_active(lines[at]) or _commented_table(lines[at])),
                len(lines))


def _is_commented_setting(line: str) -> bool:
    """A `# <key> =` line, one space at most after `#`: the indented explanation lines do not count."""
    uncommented = _uncommented([line])
    return line.startswith("#") and not uncommented[:1].isspace() and bool(_assignment(uncommented)[0])


def _uncommented(lines: list[str]) -> str:
    return "".join(re.sub(r"^# ?", "", line) for line in lines)


def _continues_a_comment(line: str) -> bool:
    """An indented comment, as the defaults write the explanation of a setting."""
    return bool(re.match(r"(# )?[ \t]+\S", line))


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
    return _parses("".join(lines[:at]))


def _parses(text: str) -> bool:
    try:
        tomllib.loads(text)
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


# ---------- where a chosen value goes ----------

def _with_value(text: str, table: tuple, key: str, written: str) -> str:
    """The text where the setting is `written`: on its line, else under the header of its table, else at the end."""
    statements, current, header = _statements(text), (), None
    for at, statement in enumerate(statements):
        opened = _table_of(statement.strip())
        if opened:
            current = opened
            header = at if opened == table else header
            continue
        assigned, value_at = _assignment(statement)
        if assigned and (*current, *assigned) == (*table, key):
            statements[at] = _with_other_value(statement, value_at, written)
            return "".join(statements)
    end = "\r\n" if "\r\n" in text else "\n"
    line = f"{key} = {written}{end}"
    if header is None:
        return _ended(text, end) + (end if text else "") + f"[{'.'.join(table)}]{end}{line}"
    statements[header] = _ended(statements[header], end) + line
    return "".join(statements)


def _with_example_line(text: str, table: tuple, key: str, value) -> str:
    """The text where the setting has the example's value: on its active line, else on the commented line that gives
    it, else on a new line under the header of its table."""
    written = json.dumps(value, ensure_ascii=False)
    if _given(tomllib.loads(text), (*table, key)):
        return _with_value(text, table, key, written)
    text = _with_header_uncommented(text, table)
    uncommented = _with_line_uncommented(text, table, key, value)
    return uncommented if uncommented != text else _with_value(text, table, key, written)


def _with_header_uncommented(text: str, table: tuple) -> str:
    lines = _lines(text)
    at = _commented_header_of(lines, table)
    if at is None or _header_of(lines, table) is not None:
        return text
    lines[at] = _uncommented([lines[at]])
    return "".join(lines)


def _with_line_uncommented(text: str, table: tuple, key: str, value) -> str:
    """The first commented line of the table that gives this value, made active; the text as it is without one."""
    lines = _lines(text)
    header = _header_of(lines, table)
    if header is None:
        return text
    for at in range(header + 1, _table_end(lines, header)):
        if lines[at].startswith("#") and _gives(_uncommented([lines[at]]), key, value):
            lines[at] = _uncommented([lines[at]])
            break
    return "".join(lines)


def _header_of(lines: list[str], table: tuple) -> int | None:
    """The line of the active header that opens the table."""
    return next((at for at, found in _active_tables(lines).items() if found == table), None)


def _commented_header_of(lines: list[str], table: tuple) -> int | None:
    """The line of the first commented header of the table. One inside a multi-line value is not one."""
    return next((at for at, line in enumerate(lines)
                 if _commented_table(line) == table and _between_statements(lines, at)), None)


def _table_end(lines: list[str], header: int) -> int:
    """The next header, active or commented."""
    active = _active_tables(lines)
    return next((at for at in range(header + 1, len(lines)) if at in active or _commented_table(lines[at])),
                len(lines))


def _gives(line: str, key: str, value) -> bool:
    return _parses(line) and tomllib.loads(line) == {key: value}


def _lines(text: str) -> list[str]:
    """The lines with their ends, cut on `\\n` only: `splitlines` also cuts on a U+2028 inside a comment."""
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _statements(text: str) -> list[str]:
    """The text cut into headers, assignments (on several lines when the value is), comments and empty lines."""
    found, statement = [], ""
    for line in _lines(text):
        statement += line
        if _parses(statement):
            found.append(statement)
            statement = ""
    return found


def _assignment(statement: str) -> tuple[tuple, int]:
    """The key a statement assigns, dotted or quoted, and where its value starts; no key for a comment."""
    for equals in re.finditer("=", statement):
        if _parses(alone := f"{statement[:equals.start()]}= 0"):
            return _first_path(tomllib.loads(alone)), equals.end()
    return (), 0


def _with_other_value(statement: str, start: int, written: str) -> str:
    """The value ends where what is left is a comment or nothing: the comment stays."""
    end = next(end for end in range(start + 1, len(statement) + 1)
               if _parses(f"value ={statement[start:end]}") and re.match(r"[ \t]*(#|\r?\n|$)", statement[end:]))
    space = re.match(r"[ \t]*", statement[start:])[0]
    return f"{statement[:start]}{space}{written}{statement[end:]}"


def _ended(text: str, end: str) -> str:
    return text if not text or text.endswith("\n") else text + end
