"""La table des déclencheurs (`[triggers]`) : quel workflow le statut d'une issue démarre (ADR 0001).

    resolve(config, layers, status, type, size) -> Trigger
    route_for(issue, config, layers) -> Route

Une cellule est `"<statut>.<Type>.<size>" = "<workflow>"`, `*` pour n'importe lequel. Les couches se fusionnent d'abord
(`config["triggers"]`), puis la cellule la plus précise l'emporte : `statut.Type.size`, `statut.Type`, `statut.*.size`,
`statut.*`. La première cellule présente décide, même vide (`""` : rien ne démarre).
"""

import os
from typing import NamedTuple

from runwright import issue_block, workflow as workflows
from runwright.config import FIELD_VALUES, director_statuses, field_names, internal_statuses

SIZES = FIELD_VALUES["size"]
SHARED_LAYERS = ("plugin", "machine")
LEGACY_EXAMPLE = '"ready.Bug" = "heal", "ready.*.small" = "quick"'


class Route(NamedTuple):
    """Le workflow choisi pour une issue et ce qui le donne ; `fallback` : la raison (en anglais) d'un choix par
    défaut, sinon None."""
    workflow: str
    reason: str
    fallback: str | None = None


class Trigger(NamedTuple):
    """La cellule qui décide : son workflow (vide : rien ne démarre), son nom et la couche qui la porte."""
    workflow: str
    cell: str | None
    layer: str | None


def resolve(config: dict, layers: list, status: str, type: str | None, size: str | None) -> Trigger:
    """La cellule la plus précise de la table fusionnée ; `Trigger("", None, None)` quand aucune ne correspond."""
    table = config.get("triggers") or {}
    for cell in _candidates(status, type, size):
        if cell in table:
            return Trigger(table[cell], cell, _layer_of(layers, cell))
    return Trigger("", None, None)


def route_for(issue, config: dict, layers: list) -> Route:
    """Le workflow d'une issue et ce qui le donne : la table `[triggers]` d'abord, le bloc ensuite.

    Sans cellule, ou avec une cellule vide, rien ne démarre quoi que dise le bloc (ADR 0001, décision 2) ; le
    `workflow = ...` du bloc ne remplace que le workflow qu'une cellule nomme. Un bloc illisible lève `ValueError`."""
    names = field_names(config)
    status = str(issue.fields.get(names["status"]) or "").lower()
    given = issue.fields.get(names["size"])
    size = str(given or "").lower()
    trigger = resolve(config, layers, status, issue.type, size)
    if trigger.cell is None:
        return Route("", f"no trigger for {status or 'no status'}.{issue.type or '*'}.{size or '*'}")
    if not trigger.workflow:
        return Route("", _reason(trigger))
    if trigger.workflow == workflows.LAST:  # le bloc dit comment construire l'issue, un rework rejoue ce qui a joué
        return Route(workflows.LAST, _reason(trigger))
    if workflow := issue_block.read(issue.body).get("workflow"):
        return Route(workflow, "issue block workflow")
    return Route(trigger.workflow, _reason(trigger), _fallback_of(issue, given, trigger, status))


# ---------- détails ----------

def _candidates(status: str, type: str | None, size: str | None) -> list[str]:
    """Les cellules à essayer, de la plus précise à la plus large ; sans type ou sans taille connue, celles qui les
    nomment sont sautées."""
    sized = size in SIZES
    cells = []
    if type:
        cells += [f"{status}.{type}.{size}"] if sized else []
        cells.append(f"{status}.{type}")
    cells += [f"{status}.*.{size}"] if sized else []
    return [*cells, f"{status}.*"]


def _layer_of(layers: list, cell: str) -> str | None:
    """La couche la plus forte dont `[triggers]` porte la cellule ; None quand aucune (une config en mémoire)."""
    holders = [name for name, values in layers if cell in (values.get("triggers") or {})]
    return holders[-1] if holders else None


def _reason(trigger: Trigger) -> str:
    return f"triggers {trigger.cell}" + (f", {trigger.layer}" if trigger.layer else "")


def _fallback_of(issue, given, trigger: Trigger, status: str) -> str | None:
    """La raison (en anglais) d'un choix par défaut : la cellule fourre-tout a décidé d'une issue sans Size connue."""
    if trigger.cell != f"{status}.*" or str(given or "").lower() in SIZES:
        return None
    if not given:
        return "no Size" if issue.type else "no type nor Size"
    return f"unknown Size '{given}'"


# ---------- les vérifications ----------

class TriggerError(ValueError):
    """Une table `[triggers]` (ou un reste de `[launch.by_type]`) refusée ; le message est en anglais."""


def check(config: dict, layers: list) -> None:
    """Refuse (`TriggerError`) quand `errors` en trouve, tous les messages à la suite."""
    if found := errors(config, layers):
        raise TriggerError("; ".join(found))


class _Statuses(NamedTuple):
    """Les statuts que les vérifications comparent : ceux du director (qui déclenchent), les internes (qui ne le font jamais)."""
    director: list[str]
    internal: list[str]


def errors(config: dict, layers: list) -> list[str]:
    """Ce qui ne va pas dans les tables `[triggers]` et les `[queue] director` des couches, une couche après l'autre, pour la nommer."""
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
    """Le `[queue] director` d'une couche : une liste de statuts simples, que ni une mission ni un statut interne n'alimentent."""
    if listed is None:
        return []
    if layer.startswith("mission"):
        return [f"[queue] director ({layer}): only the plugin, the machine and the project add director statuses"]
    if not isinstance(listed, list) or not all(_is_status(item) for item in listed):
        return [f'[queue] director ({layer}): a list of statuses, e.g. ["to-spike"]']
    return [f"[queue] director ({layer}): '{item}' is an internal status, set by the runs; it cannot be a director status"
            for item in listed if item in statuses.internal]


def _is_status(item) -> bool:
    """Un statut s'écrit dans la clé d'une cellule : ni vide, ni `.`, ni `*`."""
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
    """Seul un statut du director porte une cellule : une cellule sur un autre statut ne partirait jamais. Un statut
    interne est refusé dans toute couche ; les couches partagées (plugin, machine) peuvent nommer un statut que le projet
    renomme ou ne liste pas : la cellule reste alors sans effet pour lui, elle n'est pas refusée."""
    if status in statuses.director:
        return []
    listed = f"only director statuses trigger ({', '.join(statuses.director)})"
    if status in statuses.internal:
        return [f'[triggers] "{cell}" ({layer}): \'{status}\' is an internal status, set by the runs; {listed}']
    if layer in SHARED_LAYERS:
        return []
    return [f'[triggers] "{cell}" ({layer}): \'{status}\' is not a director status; {listed}: add it to [queue] director']


def _legacy_errors(layer: str, launch: dict) -> list[str]:
    """`[launch.by_type]` et `[launch.by_size]` d'avant la table : refusés, avec les cellules qui les remplacent."""
    if "by_type" not in launch and "by_size" not in launch:
        return []
    cells = [f'"ready.{kind}" = "{_replacement(workflow)}"' for kind, workflow in (launch.get("by_type") or {}).items()]
    cells += [f'"ready.*.{size}" = "{_replacement(workflow)}"' for size, workflow in (launch.get("by_size") or {}).items()]
    return [f"[launch.by_type] and [launch.by_size] are replaced by [triggers] ({layer}): write "
            f"{', '.join(cells) or LEGACY_EXAMPLE} in [triggers] and remove them"]


def _replacement(workflow: str) -> str:
    """Le workflow à écrire dans la cellule : celui qui remplace un workflow retiré."""
    return workflows.REMOVED.get(workflow, workflow)
