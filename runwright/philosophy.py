"""The director's philosophy: values, rules and meditations, in layers plugin < machine < project (ADR 0002)."""

import re
from dataclasses import dataclass
from pathlib import Path

from runwright.config import load_config, plugin_root, runwright_home

SETS = ("tdd", "bdd", "ddd", "clean-code", "ux")  # the rule sets a project lists (`[philosophy] sets`)
ALWAYS = {"reviewer": ("clean-code",), "diagnoser": ("tdd",)}  # read by a role even when the project does not list it
MOMENTS = ("start", "scope", "ask", "blocked", "red", "report")
MOMENTS_LINE = ("Your instructions list the director's meditations by moment (start, scope, ask, blocked, red, report): "
                "when you reach a moment, open its meditations.")
MEDITATION_CAP = 12  # the meditations in force: the plugin's 9 and room for 3 more
RULE_ID = re.compile(r"R-[a-z0-9]+(-[a-z0-9]+)*")
FENCE = "---"
HEADING = "## The director's philosophy"
PRECEDENCE = ("Precedence: your core and the charters, gates and trust the run enforces always win; then the project "
              "(its AGENTS.md included), then the machine, then the plugin; inside a layer, a role file beats a rule, "
              "a rule beats a value, a value beats a meditation.")


@dataclass(frozen=True)
class Text:
    layer: str  # plugin | machine | project
    path: Path
    meta: dict
    body: str

    @property
    def id(self) -> str:
        return self.path.stem


def section(role: str, project_dir: str | None, plugin_dir: Path | None = None) -> str:
    """What a role reads of the philosophy: the values, its rules, the meditations by moment; empty without text."""
    folders = _layer_folders(project_dir, plugin_dir)
    blocks = [*_value_blocks(folders), *_rule_blocks(folders, role, sets(project_dir)), *_meditation_blocks(folders)]
    return "\n".join([HEADING, PRECEDENCE, *blocks]) if blocks else ""


def sets(project_dir: str | None) -> list[str]:
    """The rule sets the project applies; without a project, the machine and the plugin decide."""
    return _words(load_config(project_dir).get("philosophy", {}).get("sets", []))


def unlisted_sets(project_dir: str, repos: list[dict]) -> list[str]:
    """The sets an `AGENTS.md` of the project names without `[philosophy] sets` listing them, in the order of `SETS`."""
    written, listed = _agents_texts(project_dir, repos), sets(project_dir)
    return [name for name in SETS if name not in listed and _named(name, written)]


def files(project_dir: str | None, plugin_dir: Path | None = None) -> list[tuple[str, str, Path]]:
    """The files that make up the effective philosophy, whatever the role, `off` included, without the rules of a set
    nobody reads: `(layer, path inside the layer, path)`."""
    folders = _layer_folders(project_dir, plugin_dir)
    roots = {layer: folder.parent for layer, folder in folders}
    used = [*sets(project_dir), *(name for always in ALWAYS.values() for name in always)]
    rules = [rule for rule in _rules(folders) if _of_a_used_set(rule, used)]
    texts = [*_values(folders), *rules, *_merged(folders, "meditations")]
    return [(text.layer, text.path.relative_to(roots[text.layer]).as_posix(), text.path) for text in texts]


def layer_problems(project_dir: str | None, plugin_dir: Path | None = None) -> list[tuple[str, str]]:
    """What is wrong in the philosophy of the strongest layer (the machine without a project), `(finding, remedy)`: its
    structure and the ceiling of what is in force, never the prose."""
    folders = _layer_folders(project_dir, plugin_dir)
    layer, folder = folders[-1]
    structure = [problem for path in _paths(folder) for problem in _file_problems(layer, folder, path)]
    return [*structure, *_cap_problems(folders)]


def layer_summary(project_dir: str | None, plugin_dir: Path | None = None) -> str:
    """What the strongest layer holds (the machine without a project); without a text of its own, whom it inherits
    from."""
    folders = _layer_folders(project_dir, plugin_dir)
    _, folder = folders[-1]
    return _contents(folder) if _paths(folder) else _inheritance(folders[:-1])


def _contents(folder: Path) -> str:
    paths = _paths(folder)
    rules, meditations = (sum(path.parent == folder / kind for path in paths) for kind in ("rules", "meditations"))
    values = "values, " if folder / "values.md" in paths else ""
    return f"{values}{rules} rule(s), {meditations} meditation(s)"


def _inheritance(weaker: list[tuple[str, Path]]) -> str:
    """The closest weaker layer that has texts."""
    holders = [layer for layer, folder in weaker if _paths(folder)]
    return f"none of its own, inherits the {holders[-1]}'s" if holders else "no philosophy"


def _agents_texts(project_dir: str, repos: list[dict]) -> str:
    paths = [Path(project_dir) / (repo.get("path") or "") / "AGENTS.md" for repo in repos]
    return "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in paths if path.is_file())


def _named(name: str, written: str) -> bool:
    """The set's name as a word, in any case, `-` also standing for a space: "clean code" yes, `test_tdd.py` no."""
    return re.search(rf"(?<![\w-]){name.replace('-', '[- ]')}(?![\w-])", written, re.IGNORECASE) is not None


def _layer_folders(project_dir: str | None, plugin_dir: Path | None) -> list[tuple[str, Path]]:
    """The philosophy folder of each layer, from weakest to strongest."""
    folders = [("plugin", (plugin_dir or plugin_root()) / "philosophy"), ("machine", runwright_home() / "philosophy")]
    if project_dir:
        folders.append(("project", Path(project_dir) / ".runwright" / "philosophy"))
    return folders


def _value_blocks(folders: list[tuple[str, Path]]) -> list[str]:
    return [f"### Values ({text.layer})\n{text.body}" for text in _values(folders) if text.body]


def _rule_blocks(folders: list[tuple[str, Path]], role: str, listed: list[str]) -> list[str]:
    return [f"### Rule {rule.id} ({_origin(rule)})\n{rule.body}" for rule in _in_effect(_rules(folders))
            if _applies(rule, role, listed)]


def _origin(rule: Text) -> str:
    """Where a rule comes from: its layer, and its set when it has one (a role's core uses it)."""
    return f"{rule.layer}, set {rule.meta['set']}" if "set" in rule.meta else rule.layer


def _meditation_blocks(folders: list[tuple[str, Path]]) -> list[str]:
    listed = _by_moment(_in_effect(_merged(folders, "meditations")))
    if not listed:
        return []
    return ["\n".join(["### Meditations", "When you reach a moment, open its meditations:", *listed])]


def _by_moment(meditations: list[Text]) -> list[str]:
    """Each moment and its meditations, in the order of the moments; a moment without a meditation is not written."""
    lines = []
    for moment in MOMENTS:
        served = [text for text in meditations if moment in _words(text.meta.get("when"))]
        if served:
            lines += [f"- {moment}:", *[_listing(text) for text in served]]
    return lines


def _listing(meditation: Text) -> str:
    """The path and the line, never the body: the agent opens it when they reach the moment."""
    line = meditation.meta.get("line")
    return f"  - {meditation.path}: {line}" if line else f"  - {meditation.path}"


def _applies(rule: Text, role: str, listed: list[str]) -> bool:
    for_role = "roles" not in rule.meta or role in _words(rule.meta["roles"])
    return for_role and _of_a_used_set(rule, [*listed, *ALWAYS.get(role, ())])


def _of_a_used_set(rule: Text, used: list[str]) -> bool:
    """A rule without `set` is always read; else its set is one of `SETS`, and one of those in use."""
    return "set" not in rule.meta or (rule.meta["set"] in SETS and rule.meta["set"] in used)


def _words(value) -> list:
    """The value of a key that names words: a list, or a single word."""
    return value if isinstance(value, list) else [value]


def _values(folders: list[tuple[str, Path]]) -> list[Text]:
    """The values in force: those of the layers stack up, and precedence settles their conflicts."""
    found = [_read(layer, folder / "values.md") for layer, folder in folders if (folder / "values.md").is_file()]
    return _from_the_last_off([text for text in found if text])


def _from_the_last_off(values: list[Text]) -> list[Text]:
    """`off: true` sets aside the values of the weaker layers; the file's own text is read in their place."""
    replacing = [index for index, text in enumerate(values) if text.meta.get("off") is True]
    return values[replacing[-1]:] if replacing else values


def _rules(folders: list[tuple[str, Path]]) -> list[Text]:
    """The merged rules: only a file whose name is an id is one."""
    return [text for text in _merged(folders, "rules") if RULE_ID.fullmatch(text.id)]


def _merged(folders: list[tuple[str, Path]], kind: str) -> list[Text]:
    """One text per id, that of the strongest layer that has one, `off` included; sorted by id."""
    return list({text.id: text for text in _texts(folders, kind)}.values())


def _in_effect(texts: list[Text]) -> list[Text]:
    """`off: true` removes the id: the strongest file hides the others without saying anything."""
    return [text for text in texts if text.meta.get("off") is not True]


def _texts(folders: list[tuple[str, Path]], kind: str) -> list[Text]:
    """The readable texts of a kind, sorted by id then from the weakest layer to the strongest."""
    found = [_read(layer, path) for layer, folder in folders for path in (folder / kind).glob("*.md")]
    return sorted((text for text in found if text), key=lambda text: text.id)


def _paths(folder: Path) -> list[Path]:
    """The philosophy files of a layer: its values, its rules, its meditations."""
    values = [folder / "values.md"] if (folder / "values.md").is_file() else []
    return [*values, *sorted((folder / "rules").glob("*.md")), *sorted((folder / "meditations").glob("*.md"))]


def _file_problems(layer: str, folder: Path, path: Path) -> list[tuple[str, str]]:
    name, text, found = path.relative_to(folder).as_posix(), _read(layer, path), []
    if path.parent == folder / "rules" and not RULE_ID.fullmatch(path.stem):
        found.append((f"{name}: a rule with no id in its file name", "name it R-<kebab-case>.md, e.g. R-red-test.md"))
    if text is None:
        found.append((f"{name}: malformed front matter",
                      "close the block with '---' and write each of its lines as 'key: value'"))
    elif path.parent == folder / "meditations":
        found += _meditation_problems(name, text)
    return found


def _meditation_problems(name: str, meditation: Text) -> list[tuple[str, str]]:
    found = [(f"{name}: unknown moment '{moment}'", f"use one of: {', '.join(MOMENTS)}")
             for moment in _words(meditation.meta.get("when", [])) if moment not in MOMENTS]
    if not meditation.meta.get("line") and meditation.meta.get("off") is not True:
        found.append((f"{name}: a meditation with no line", "add 'line: <one sentence>' to its front matter"))
    return found


def _cap_problems(folders: list[tuple[str, Path]]) -> list[tuple[str, str]]:
    """The list is read in full at each prompt: we keep it short, without ever hiding one."""
    count = len(_in_effect(_merged(folders, "meditations")))
    if count <= MEDITATION_CAP:
        return []
    return [(f"meditations/: {count} meditations in effect, the cap is {MEDITATION_CAP}",
             "remove one, or turn one off with a file of the same name holding 'off: true'")]


def _read(layer: str, path: Path) -> Text | None:
    """A text of the philosophy; None when its front matter is malformed."""
    parsed = _split_front_matter(path.read_text(encoding="utf-8", errors="replace"))
    return Text(layer, path, *parsed) if parsed else None


def _split_front_matter(content: str) -> tuple[dict, str] | None:
    """The keys of the head `---` block and the body that follows; without a block, the whole text is the body."""
    lines = content.splitlines()
    if not lines or lines[0].rstrip() != FENCE:
        return {}, content.strip()
    closing = next((index for index, line in enumerate(lines[1:], 1) if line.rstrip() == FENCE), None)
    if closing is None:
        return None
    meta = _meta(lines[1:closing])
    return None if meta is None else (meta, "\n".join(lines[closing + 1:]).strip())


def _meta(lines: list[str]) -> dict | None:
    """A flat block, `key: value`; None as soon as a line is not one."""
    pairs = [line.partition(": ") for line in lines]
    if not all(separator for _, separator, _ in pairs):
        return None
    return {key.strip(): _value(value.strip()) for key, _, value in pairs}


def _value(written: str) -> bool | list[str] | str:
    if written in ("true", "false"):
        return written == "true"
    if written.startswith("[") and written.endswith("]"):
        return [word.strip() for word in written[1:-1].split(",") if word.strip()]
    if len(written) > 1 and written[0] == written[-1] and written[0] in "\"'":
        return written[1:-1]
    return written
