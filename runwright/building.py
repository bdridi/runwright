"""Les issues qu'un statut de la file déclenche, et le lancement de la suite (`runwright next`).

Le statut du director (`proposed`, `ready`, ou ceux que `[queue] director` ajoute) déclenche l'issue quand la table `[triggers]` y nomme un workflow.
Déterministe : il choisit le workflow par la table des déclencheurs (`triggers.route_for`) et laisse `launch` garder la capacité.
"""

from typing import NamedTuple

from runwright import capacity, defects, issue_block, launch as launching, rework, routing, triggers
from runwright.config import REWORK, director_statuses, dock_state, field_names, queue_settings
from runwright.workflow import LAST


def start_next(ports, config: dict, project: str, issues: list[int] | None, caller: str) -> list[str]:
    """Lance ou reprend ce qui peut l'être ; rend une ligne par issue : `resumed <run> at <node>`, `launched <run> (<workflow>: <raison>[; <repli>])`
    (la cellule qui a décidé, sa couche, et le repli quand le fourre-tout a décidé) ou `waiting: <raison>`."""
    launching.check_triggers(config)
    numbers = issues if issues else _discovered(ports, config, project, caller)
    return [_start_one(ports, config, project, number, caller) for number in numbers]


class Triggered(NamedTuple):
    """Une issue qu'un statut de la file démarre : son statut, sa route (None si son bloc est illisible) et la famille
    du workflow (`building` quand il est inconnu ou que la route l'est : `next` dira pourquoi)."""
    issue: object
    status: str
    route: object
    family: str


def triggered_issues(ports, config: dict, project: str) -> list[Triggered]:
    """Les issues ouvertes dans un statut du director (`proposed`, `ready`, `[queue] director`) dont la table
    `[triggers]` nomme un workflow, sans run vivant. Ne lève jamais pour une issue : un bloc illisible ou un workflow
    inconnu la gardent.

    Rien d'autre ne la cache : une issue qui revient dans un statut du director (un run fini, un retour du director)
    est une nouvelle entrée, que la clé du monitor (`issue.triggered:<projet>#<n>:<statut>:<runs de l'issue>`) ne
    signale qu'une fois (ADR 0001, décision 3)."""
    families: dict[str, str] = {}
    found = []
    for status in director_statuses(config, capacity.layers_of(config, None)):
        for issue in ports.code_host.issues_with_field(project, queue_settings(config)["field"], status):
            route = _route_or_none(ports, config, project, issue)
            if (route is None or route.workflow) and not ports.store.live_run_for_issue(project, issue.number):
                found.append(Triggered(issue, status, route, _family_of(config, route, families)))
    return found


def waiting_rows(ports, config: dict, project: str, triggered: list[Triggered]) -> list[dict]:
    """Parmi les issues déclenchées, celles qui attendent de démarrer, dans leur ordre : `ready`, sans bloqueur ouvert,
    chacune avec le workflow que `next` lui donnera. Un bloqueur est ouvert quand la liste des issues ouvertes le porte :
    aucune lecture de plus dans un tour du monitor."""
    ready = queue_settings(config)["ready"]
    still_open = {issue.number for issue in ports.code_host.open_issues(project)}
    rows = []
    for found in triggered:
        if found.status != ready or still_open.intersection(found.issue.blocked_by):
            continue
        if workflow := _next_workflow(ports, config, project, found):
            rows.append({"project": project, "issue": found.issue.number, "title": found.issue.title,
                         "url": found.issue.url, "workflow": workflow})
    return rows


def _next_workflow(ports, config: dict, project: str, found: Triggered) -> str | None:
    """Le workflow du run parqué que `next` reprendra, sinon celui de la route ; None quand `next` ne démarrerait rien
    (bloc illisible, `rework` sans run à rejouer)."""
    if parked := launching.resumable_run(ports.store, config, project, found.issue.number):
        return parked["workflow"]
    if found.route is None or found.route.workflow == LAST:
        return None
    return found.route.workflow


def attempts(store, project: str, number: int) -> int:
    """Combien de runs l'issue a déjà eu : la clé qui permet de signaler de nouveau une issue relancée après un échec."""
    return sum(1 for run in store.runs(project) if run.get("issue") == number)


def _discovered(ports, config: dict, project: str, caller: str) -> list[int]:
    issues = [triggered.issue for triggered in triggered_issues(ports, config, project)]
    mission = ports.store.active_mission(project)
    if mission and caller == mission["captain"]:
        issues = [issue for issue in issues if issue.milestone == mission["milestone"]]
    return [issue.number for issue in issues]


def _route_of(ports, config: dict, project: str, issue) -> tuple:
    """La route de l'issue, où `last` est déjà le workflow de son dernier run, et la config qui la juge (celle de sa mission) ;
    lève `ValueError` d'un bloc illisible."""
    mission = routing.mission_of(ports.store, project, issue)
    policy = launching.config_of_mission(config, mission)
    route = triggers.route_for(issue, policy, capacity.layers_of(config, mission))
    return rework.replayed(ports.store, project, issue.number, route), policy


def _route_or_none(ports, config: dict, project: str, issue):
    try:
        return _route_of(ports, config, project, issue)[0]
    except ValueError:  # bloc illisible : l'issue est gardée, `next` dira pourquoi
        return None


def _family_of(config: dict, route, families: dict) -> str:
    """La famille du workflow de la route, chaque nom chargé une fois ; `building` quand il est inconnu ou invalide."""
    if route is None or not route.workflow:
        return "building"
    if route.workflow not in families:
        try:
            families[route.workflow] = launching.known_workflow(config, route.workflow).family
        except launching.LaunchRefused:
            families[route.workflow] = "building"
    return families[route.workflow]


def _start_one(ports, config: dict, project: str, number: int, caller: str) -> str:
    try:
        issue = ports.code_host.get_issue(project, number)
        instruction = _rework_instruction(ports, config, project, issue)
        if parked := launching.resumable_run(ports.store, config, project, number):
            return _resume_one(ports, config, parked, caller, instruction)
        route, policy = _route_of(ports, config, project, issue)
        if not route.workflow:
            return f"waiting: {project}#{number} {_status_of(policy, issue)}: no trigger starts a workflow ({route.reason})"
        if route.workflow == LAST:
            raise launching.LaunchRefused(f"rework on #{number}: no previous run to rework")
        _check_fallback(route, policy, project, number)
        run_id = launching.launch(ports, config, route.workflow, project, number, caller=caller, instruction=instruction)
        _note_fallback(ports, run_id, route)
        note = _mark_in_progress(ports, config, project, number)
    except launching.LaunchRefused as error:
        return f"waiting: {error}"
    except Exception as error:  # issue illisible, bloc mal formé
        return f"waiting: cannot start {project}#{number}: {error}"
    return f"launched {run_id} ({_label(route)}){note}"


def _rework_instruction(ports, config: dict, project: str, issue) -> str | None:
    """Ce que le director a dit depuis le dernier run, quand l'issue est en `rework` (quelle que soit la cellule) ; calculée
    avant le lancement, car le run neuf devient le dernier."""
    if str(issue.fields.get(field_names(config)["status"]) or "").lower() != REWORK:
        return None
    return rework.instruction_after_last_run(ports, project, issue.number)


def _resume_one(ports, config: dict, parked: dict, caller: str, instruction: str | None) -> str:
    """Le run parqué repart sur son nœud au lieu d'un run neuf, sous les gardes de l'issue."""
    launching.check_playable(ports, parked["project"], parked["issue"], caller)
    launching.resume(ports, config, parked["id"], instruction)
    note = _mark_in_progress(ports, config, parked["project"], parked["issue"])
    return f"resumed {parked['id']} at {parked['node']}{note}"


def _status_of(config: dict, issue) -> str:
    """Le statut de l'issue, dit comme une phrase (« is 'ready' » ou « has no status »)."""
    status = issue.fields.get(field_names(config)["status"])
    return f"is {status!r}" if status else "has no status"


def _check_fallback(route, config: dict, project: str, number: int) -> None:
    """Avec `[launch] fallback = "refuse"`, une issue que la règle n'a pas su router attend."""
    if not route.fallback:
        return
    policy = config.get("launch", {}).get("fallback", "launch")
    if policy == "refuse":
        raise launching.LaunchRefused(f"{project}#{number} has {route.fallback}: set its type or Size, or "
                                      f'`workflow = "..."` in its runwright block ([launch] fallback = "refuse")')
    if policy != "launch":
        raise launching.LaunchRefused(f'unknown [launch] fallback {policy!r}: "launch" or "refuse"')


def _note_fallback(ports, run_id: str, route) -> None:
    """Un choix par défaut se lit aussi dans le journal du run."""
    if route.fallback:
        ports.store.append(run_id, "workflow_defaulted", None,
                           {"workflow": route.workflow, "reason": route.fallback})


def _label(route) -> str:
    return f"{route.workflow}: {route.reason}" + (f"; {route.fallback}" if route.fallback else "")


def _mark_in_progress(ports, config: dict, project: str, number: int) -> str:
    """Pose la valeur `in_progress` de la file, si le projet en définit une ; le run part même si le champ refuse."""
    queue = queue_settings(config)
    if not queue["in_progress"]:
        return ""
    try:
        ports.code_host.set_field(project, number, queue["field"], queue["in_progress"])
    except Exception as error:
        return f" (cannot mark it {queue['in_progress']!r}: {error})"
    return ""


# ---------- migrer vers les champs préfixés ----------

LEGACY_TRUST = {"autopilot": "full", "assisted": "supervised"}
LEGACY_STATUS = {"review": "to-approve"}
LEGACY_SIZE = {"s": "small", "m": "medium", "l": "large"}
MIGRATED_KEYS = {"size": ("size",), "trust": ("trust", "mode")}  # les clés du bloc que chaque champ remplace


def migrate_fields(ports, config: dict, project: str, status_from: str = "Runwright status",
                   mode_from: str = "Mode") -> list[str]:
    """Recopie les anciens champs (et la taille et la confiance du bloc) dans les champs de `[fields]`, issues ouvertes
    et fermées, puis retire du bloc ce qui est recopié. Un champ déjà rempli n'est pas écrasé : rejouable.

    Refuse hors du quai, ou tant qu'un run du projet est vivant. Une ligne par écriture ou échec, puis la fin."""
    _check_can_migrate(ports, project)
    names = field_names(config)
    _check_targets_exist(ports, project, names)
    lines = []
    for issue in ports.code_host.all_issues(project):
        lines += _migrate_issue(ports, names, issue, project, status_from, mode_from)
    return lines + ["Done."]


def _check_can_migrate(ports, project: str) -> None:
    if not dock_state():
        raise launching.LaunchRefused("dock the machine first (`runwright dock`): a migrated `ready` must launch nothing")
    live = ports.store.runs(project, live_only=True)
    if live:
        raise launching.LaunchRefused(f"{project} has live runs ({', '.join(r['id'] for r in live)}): "
                                      f"migrate once they are finished")


def _check_targets_exist(ports, project: str, names: dict) -> None:
    missing = defects.missing_custom_fields(ports, project, names.values())
    if missing:
        raise launching.LaunchRefused(f"missing issue field(s) {', '.join(missing)}: create them first, "
                                      f"the block would lose what nothing else keeps")


def _migrate_issue(ports, names: dict, issue, project: str, status_from: str, mode_from: str) -> list[str]:
    block = _readable_block(issue)
    lines, kept = [], set()
    for key, value in _legacy_values(issue, block or {}, status_from, mode_from).items():
        if not value or issue.fields.get(names[key]):
            continue
        try:
            ports.code_host.set_field(project, issue.number, names[key], value)
        except Exception as error:  # la valeur reste dans le bloc : un rejeu la reprendra
            kept.add(key)
            lines.append(f"#{issue.number}: cannot set {names[key]} = {value}: {error}")
        else:
            lines.append(f"#{issue.number}: {names[key]} = {value}")
    return lines + _lighten_block(ports, project, issue, block, kept)


def _legacy_values(issue, block: dict, status_from: str, mode_from: str) -> dict:
    status = issue.fields.get(status_from)
    size = issue.fields.get("Size") or block.get("size")
    trust = issue.fields.get("Trust") or issue.fields.get(mode_from) or block.get("trust") or block.get("mode")
    return {"status": LEGACY_STATUS.get(status, status),
            "size": LEGACY_SIZE.get(str(size).lower(), str(size).lower()) if size else None,
            "trust": LEGACY_TRUST.get(str(trust).lower(), str(trust).lower()) if trust else None}


def _readable_block(issue) -> dict | None:
    try:
        return issue_block.read(issue.body)
    except ValueError:
        return None


def _lighten_block(ports, project: str, issue, block: dict | None, kept: set) -> list[str]:
    if block is None:
        return [f"#{issue.number}: unreadable runwright block, left as is"]
    dropped = {name for key, names in MIGRATED_KEYS.items() if key not in kept for name in names if name in block}
    if not dropped:
        return []
    rest = {key: value for key, value in block.items() if key not in dropped}
    ports.code_host.edit_body(project, issue.number, issue_block.write(issue.body, rest))
    return [f"#{issue.number}: removed {', '.join(sorted(dropped))} from its block"]
