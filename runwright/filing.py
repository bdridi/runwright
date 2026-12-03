"""Déposer une issue ordinaire (`runwright file-issue` sans observation) : les mots du director, tels quels, dans la file.

Ni signature, ni dédoublonnage, ni label de défaut : un défaut passe par `runwright/defects.py` (docs/architecture.md §8.2).
"""

from dataclasses import dataclass
from datetime import datetime

from runwright import defects
from runwright.config import FIELD_VALUES, field_names, plugin_version, project_config

TYPES = ("Bug", "Task", "Feature", "Capability", "Opportunity", "Spike")
STATES = ("proposed", "ready")
SIZES = tuple(FIELD_VALUES["size"])


@dataclass
class Plain:
    project: str
    type: str
    title: str
    body: str = ""
    state: str = "proposed"
    size: str | None = None
    milestone: str | None = None
    trust: str | None = None
    caller: str = "first-mate"


def file_plain(ports, config: dict, plain: Plain, now: datetime | None = None) -> str:
    """Crée l'issue et la pose dans la file ; rend une ligne qui dit ce qui est fait."""
    _check(plain)
    config = project_config(plain.project, config)
    level = defects.checked_trust(config, plain.trust)  # avant de créer : un niveau trop lâche ne dépose rien
    issue = _create(ports, plain)
    note = _set_size(ports, config, plain, issue)  # avant la file : la taille route le lancement
    state, refused = defects.enqueue(ports, config, plain.project, issue.number, plain.state, level)
    _journal(ports, plain, issue.number, state, now)
    return f"Filed #{issue.number} ({plain.type}, {state}){note}{refused}: {issue.url or plain.title}"


def _check(plain: Plain) -> None:
    if plain.type not in TYPES:
        raise defects.DefectRefused(f"unknown type {plain.type!r}; expected one of {', '.join(TYPES)}")
    if not plain.title.strip():
        raise defects.DefectRefused("an issue needs a title")


def _create(ports, plain: Plain):
    issue = ports.code_host.create_issue(plain.project, plain.title, _body(plain), type=plain.type,
                                         milestone=plain.milestone)
    ports.code_host.add_label(plain.project, issue.number, defects.SOURCE_LABEL.format(plain.caller.split(":")[0]))
    return issue


def _body(plain: Plain) -> str:
    context = f"## Context\n\n- Filed by: {plain.caller}\n- Runwright: {plugin_version()}\n"
    words = plain.body.strip()
    return f"{words}\n\n{context}" if words else context


def _set_size(ports, config: dict, plain: Plain, issue) -> str:
    if not plain.size:
        return ""
    name = field_names(config)["size"]
    try:
        ports.code_host.set_field(plain.project, issue.number, name, plain.size)
    except Exception as error:  # le champ refuse la valeur : l'issue existe déjà
        return f" (cannot set {name!r}: {error})"
    return ""


def _journal(ports, plain: Plain, number: int, state: str, now: datetime | None) -> None:
    ports.store.append(defects.journal_of(plain.project), "issue_filed", None,
                       {"issue": number, "type": plain.type, "state": state, "by": plain.caller,
                        "day": defects.day(now)})
