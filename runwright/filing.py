"""File an ordinary issue (`runwright file-issue` without observation): the director's words, as they are, in the queue.

No signature, no deduplication, no defect label: a defect goes through `runwright/defects.py` (docs/architecture.md
§8.2).
"""

from dataclasses import dataclass, field
from datetime import datetime

from runwright import defects
from runwright.config import FIELD_VALUES, field_names, plugin_version, project_config

TYPES = ("Bug", "Task", "Feature", "Opportunity", "Idea", "Need", "Spike")
STATES = ("proposed", "ready", "none")  # `none`: no Runwright Status at all
UNQUEUED = ("Idea", "Need")  # trigger nothing: filed with no status unless asked
SIZES = tuple(FIELD_VALUES["size"])


@dataclass
class Plain:
    project: str
    type: str
    title: str
    body: str = ""
    state: str | None = None  # None: the default of the type
    size: str | None = None
    milestone: str | None = None
    trust: str | None = None
    caller: str = "first-mate"
    labels: list[str] = field(default_factory=list)


def file_plain(ports, config: dict, plain: Plain, now: datetime | None = None) -> str:
    """Create the issue and put it in the queue; return a line saying what was done."""
    _check(plain)
    config = project_config(plain.project, config)
    level = defects.checked_trust(config, plain.trust)  # before creating: a level too loose files nothing
    issue = _create(ports, plain)
    note = _set_size(ports, config, plain, issue)  # before the queue: the size routes the launch
    state, refused = _queue(ports, config, plain, issue, level)
    _journal(ports, plain, issue.number, state, now)
    shown = "no status" if state == "none" else state
    return f"Filed #{issue.number} ({plain.type}, {shown}){note}{refused}: {issue.url or plain.title}"


def _state(plain: Plain) -> str:
    return plain.state or ("none" if plain.type in UNQUEUED else "proposed")


def _queue(ports, config: dict, plain: Plain, issue, level: str | None) -> tuple[str, str]:
    state = _state(plain)
    if state == "none":
        return state, defects.set_trust(ports, config, plain.project, issue.number, level)
    return defects.enqueue(ports, config, plain.project, issue.number, state, level)


def _check(plain: Plain) -> None:
    if plain.type not in TYPES:
        raise defects.DefectRefused(f"unknown type {plain.type!r}; expected one of {', '.join(TYPES)}")
    if not plain.title.strip():
        raise defects.DefectRefused("an issue needs a title")


def _create(ports, plain: Plain):
    issue = ports.code_host.create_issue(plain.project, plain.title, _body(plain), type=plain.type,
                                         milestone=plain.milestone, labels=plain.labels)
    ports.code_host.add_label(plain.project, issue.number, defects.SOURCE_LABEL.format(plain.caller.split(":")[0]))
    return issue


def _body(plain: Plain) -> str:
    lines = f"- Filed by: {plain.caller}\n- Runwright: {plugin_version()}\n"
    words = plain.body.strip()
    if _ends_with_context(words):  # the words already close on `## Context`: the lines join it
        return f"{words}\n{lines}"
    context = f"## Context\n\n{lines}"
    return f"{words}\n\n{context}" if words else context


def _ends_with_context(words: str) -> bool:
    headings = [line.strip() for line in words.splitlines() if line.startswith("## ")]
    return bool(headings) and headings[-1] == "## Context"


def _set_size(ports, config: dict, plain: Plain, issue) -> str:
    if not plain.size:
        return ""
    name = field_names(config)["size"]
    try:
        ports.code_host.set_field(plain.project, issue.number, name, plain.size)
    except Exception as error:  # the field refuses the value: the issue already exists
        return f" (cannot set {name!r}: {error})"
    return ""


def _journal(ports, plain: Plain, number: int, state: str, now: datetime | None) -> None:
    ports.store.append(defects.journal_of(plain.project), "issue_filed", None,
                       {"issue": number, "type": plain.type, "state": state, "by": plain.caller,
                        "day": defects.day(now)})
