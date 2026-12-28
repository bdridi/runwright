"""The trigger table (`[triggers]`): which workflow an issue's status starts (ADR 0001).

    resolve(config, layers, status, type, size) -> Trigger
    route_for(issue, config, layers) -> Route

A cell is `"<status>.<Type>.<size>" = "<workflow>"`, `*` for any. The layers merge first (`config["triggers"]`), then
the most precise cell wins: `status.Type.size`, `status.Type`, `status.*.size`, `status.*`. The first cell present
decides, even empty (`""`: nothing starts).
"""

import os
from typing import NamedTuple

from runwright import issue_block, workflow as workflows
from runwright.config import FIELD_VALUES, director_statuses, field_names, internal_statuses

SIZES = FIELD_VALUES["size"]
SHARED_LAYERS = ("plugin", "machine")
LEGACY_EXAMPLE = '"ready.Bug" = "heal", "ready.*.small" = "quick"'


class Route(NamedTuple):
    """The workflow picked for an issue and what gives it; `fallback`: the reason (in English) of a default choice,
    else None."""
    workflow: str
    reason: str
    fallback: str | None = None


class Trigger(NamedTuple):
    """The cell that decides: its workflow (empty: nothing starts), its name and the layer that holds it."""
    workflow: str
    cell: str | None
    layer: str | None


def resolve(config: dict, layers: list, status: str, type: str | None, size: str | None) -> Trigger:
    """The most precise cell of the merged table; `Trigger("", None, None)` when none matches."""
    table = config.get("triggers") or {}
    for cell in _candidates(status, type, size):
        if cell in table:
            return Trigger(table[cell], cell, _layer_of(layers, cell))
    return Trigger("", None, None)


def route_for(issue, config: dict, layers: list) -> Route:
    """The workflow of an issue and what gives it: the `[triggers]` table first, the block second.

    Without a cell, or with an empty cell, nothing starts whatever the block says (ADR 0001, decision 2); the block's
    `workflow = ...` only replaces the workflow a cell names. An unreadable block raises `ValueError`."""
    names = field_names(config)
    status = str(issue.fields.get(names["status"]) or "").lower()
    given = issue.fields.get(names["size"])
    size = str(given or "").lower()
    trigger = resolve(config, layers, status, issue.type, size)
    if trigger.cell is None:
        return Route("", f"no trigger for {status or 'no status'}.{issue.type or '*'}.{size or '*'}")
    if not trigger.workflow:
        return Route("", _reason(trigger))
    if trigger.workflow == workflows.LAST:  # the block says how to build the issue, a rework replays what played
        return Route(workflows.LAST, _reason(trigger))
    if workflow := issue_block.read(issue.body).get("workflow"):
        return Route(workflow, "issue block workflow")
    return Route(trigger.workflow, _reason(trigger), _fallback_of(issue, given, trigger, status))


# ---------- details ----------

def _candidates(status: str, type: str | None, size: str | None) -> list[str]:
    """The cells to try, from the most precise to the widest; without a type or a known size, those that name them
    are skipped."""
    sized = size in SIZES
    cells = []
    if type:
        cells += [f"{status}.{type}.{size}"] if sized else []
        cells.append(f"{status}.{type}")
    cells += [f"{status}.*.{size}"] if sized else []
    return [*cells, f"{status}.*"]


def _layer_of(layers: list, cell: str) -> str | None:
    """The strongest layer whose `[triggers]` holds the cell; None when none does (an in-memory config)."""
    holders = [name for name, values in layers if cell in (values.get("triggers") or {})]
    return holders[-1] if holders else None


def _reason(trigger: Trigger) -> str:
    return f"triggers {trigger.cell}" + (f", {trigger.layer}" if trigger.layer else "")


def _fallback_of(issue, given, trigger: Trigger, status: str) -> str | None:
    """The reason (in English) of a default choice: the catch-all cell decided for an issue without a known Size."""
    if trigger.cell != f"{status}.*" or str(given or "").lower() in SIZES:
        return None
    if not given:
        return "no Size" if issue.type else "no type nor Size"
    return f"unknown Size '{given}'"


# ---------- the checks ----------

class TriggerError(ValueError):
    """A refused `[triggers]` table (or a leftover of `[launch.by_type]`); the message is in English."""


def check(config: dict, layers: list) -> None:
    """Refuse (`TriggerError`) when `errors` finds some, all the messages in a row."""
    if found := errors(config, layers):
        raise TriggerError("; ".join(found))


class _Statuses(NamedTuple):
    """The statuses the checks compare: the director's (which trigger), the internal ones (which never do)."""
    director: list[str]
    internal: list[str]


def errors(config: dict, layers: list) -> list[str]:
    """What is wrong in the `[triggers]` tables and `[queue] director` of the layers, one layer after another, to name
    it."""
    known = workflows.discover(config.get("project_dir") or os.getcwd())
    statuses = _Statuses(director_statuses(config, layers), internal_statuses(config))
    found = []
    for layer, values in layers:
        found += _legacy_errors(layer, values.get("launch") or {})
        found += _director_errors(layer, (values.get("queue") or {}).get("director"), statuses)
        found += [message for cell, workflow in (values.get("triggers") or {}).items()
                  for message in _cell_errors(layer, cell, workflow, known, statuses)]
    return found


def _director_errors(layer: str, listed, statuses: _Statuses) -> list[str]:
    """A layer's `[queue] director`: a list of plain statuses, which neither a mission nor an internal status feeds."""
    if listed is None:
        return []
    if layer.startswith("mission"):
        return [f"[queue] director ({layer}): only the plugin, the machine and the project add director statuses"]
    if not isinstance(listed, list) or not all(_is_status(item) for item in listed):
        return [f'[queue] director ({layer}): a list of statuses, e.g. ["to-spike"]']
    return [f"[queue] director ({layer}): '{item}' is an internal status, set by the runs; it cannot be a director status"
            for item in listed if item in statuses.internal]


def _is_status(item) -> bool:
    """A status is written in a cell's key: neither empty, nor `.`, nor `*`."""
    return isinstance(item, str) and item not in ("", "*") and "." not in item


def _cell_errors(layer: str, cell: str, workflow, known: dict, statuses: _Statuses) -> list[str]:
    parts = cell.split(".")
    if len(parts) not in (2, 3) or "" in parts or parts[0] == "*":
        return [f'malformed cell "{cell}" in [triggers] ({layer}): "<status>.<Type>" or "<status>.<Type>.<size>"']
    found = _status_errors(layer, cell, parts[0], statuses)
    if len(parts) == 3 and parts[2] not in SIZES:
        found.append(f"unknown size '{parts[2]}' in [triggers] \"{cell}\" ({layer}): {', '.join(SIZES)}")
    if workflow not in ("", workflows.LAST) and workflow not in known:
        found.append(f"unknown workflow {workflow!r} in [triggers] \"{cell}\" ({layer}){workflows.removed_note(workflow)}")
    return found


def _status_errors(layer: str, cell: str, status: str, statuses: _Statuses) -> list[str]:
    """Only a director's status holds a cell: a cell on another status would never fire. An internal status is refused
    in any layer; the shared layers (plugin, machine) may name a status the project renames or does not list: the cell
    then has no effect for it, it is not refused."""
    if status in statuses.director:
        return []
    listed = f"only director statuses trigger ({', '.join(statuses.director)})"
    if status in statuses.internal:
        return [f'[triggers] "{cell}" ({layer}): \'{status}\' is an internal status, set by the runs; {listed}']
    if layer in SHARED_LAYERS:
        return []
    return [f'[triggers] "{cell}" ({layer}): \'{status}\' is not a director status; {listed}: add it to [queue] director']


def _legacy_errors(layer: str, launch: dict) -> list[str]:
    """`[launch.by_type]` and `[launch.by_size]` from before the table: refused, with the cells that replace them."""
    if "by_type" not in launch and "by_size" not in launch:
        return []
    cells = [f'"ready.{kind}" = "{_replacement(workflow)}"' for kind, workflow in (launch.get("by_type") or {}).items()]
    cells += [f'"ready.*.{size}" = "{_replacement(workflow)}"' for size, workflow in (launch.get("by_size") or {}).items()]
    return [f"[launch.by_type] and [launch.by_size] are replaced by [triggers] ({layer}): write "
            f"{', '.join(cells) or LEGACY_EXAMPLE} in [triggers] and remove them"]


def _replacement(workflow: str) -> str:
    """The workflow to write in the cell: the one that replaces a removed workflow."""
    return workflows.REMOVED.get(workflow, workflow)
