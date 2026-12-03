"""Du shaping au building : les issues `ready` qui attendent, et le lancement de la suite (`runwright next`).

Le passage de `proposed` à `ready` (le oui du director, sur GitHub) est le seul déclencheur du building.
Déterministe : il choisit le workflow par la règle (`launch.route_for`) et laisse `launch` garder la capacité.
"""

from runwright import launch as launching
from runwright.config import queue_settings


def start_next(ports, config: dict, project: str, issues: list[int] | None, caller: str) -> list[str]:
    """Lance ou reprend ce qui peut l'être ; rend une ligne par issue : `resumed <run> at <node>`, `launched <run> (<workflow>)`
    (`(<workflow>: default, <raison>)` quand la règle s'est rabattue sur le défaut) ou `waiting: <raison>`."""
    numbers = issues if issues else _discovered(ports, config, project, caller)
    return [_start_one(ports, config, project, number, caller) for number in numbers]


def waiting_issues(ports, config: dict, project: str) -> list:
    """Les issues ouvertes `ready` du projet sans run vivant ni building terminé avec succès (un échec peut être relancé ;
    un shaping terminé sur l'issue, comme sa qualification, ne la cache pas)."""
    queue = queue_settings(config)
    finished = {run["issue"] for run in ports.store.runs(project) if run["status"] == "done" and run.get("family") == "building"}
    return [issue for issue in ports.code_host.issues_with_field(project, queue["field"], queue["ready"])
            if issue.number not in finished and ports.store.live_run_for_issue(project, issue.number) is None]


def opportunities_to_qualify(ports, config: dict, project: str) -> list:
    """Les Opportunities ouvertes `proposed` qu'aucun run `qualify`, vivant ou fini, n'a encore prises."""
    queue = queue_settings(config)
    taken = {run["issue"] for run in ports.store.runs(project) if run["workflow"] == "qualify"}
    return [issue for issue in ports.code_host.issues_with_field(project, queue["field"], queue["proposed"])
            if issue.type == "Opportunity" and issue.number not in taken]


def attempts(store, project: str, number: int) -> int:
    """Combien de runs l'issue a déjà eu : la clé qui permet de signaler de nouveau une issue relancée après un échec."""
    return sum(1 for run in store.runs(project) if run.get("issue") == number)


def _discovered(ports, config: dict, project: str, caller: str) -> list[int]:
    issues = waiting_issues(ports, config, project)
    mission = ports.store.active_mission(project)
    if mission and caller == mission["captain"]:
        issues = [issue for issue in issues if issue.milestone == mission["milestone"]]
    return [issue.number for issue in issues]


def _start_one(ports, config: dict, project: str, number: int, caller: str) -> str:
    try:
        if parked := launching.resumable_run(ports.store, config, project, number):
            return _resume_one(ports, config, parked, caller)
        issue = ports.code_host.get_issue(project, number)
        route = launching.route_for(issue, config)
        _check_fallback(route, _policy_of(ports, config, project, caller), project, number)
        run_id = launching.launch(ports, config, route.workflow, project, number, caller=caller)
        _note_fallback(ports, run_id, route)
        note = _mark_in_progress(ports, config, project, number)
    except launching.LaunchRefused as error:
        return f"waiting: {error}"
    except Exception as error:  # issue illisible, bloc mal formé
        return f"waiting: cannot start {project}#{number}: {error}"
    return f"launched {run_id} ({_label(route)}){note}"


def _resume_one(ports, config: dict, parked: dict, caller: str) -> str:
    """Le run parqué repart sur son nœud au lieu d'un run neuf, sous les gardes de l'issue."""
    launching.check_playable(ports, parked["project"], parked["issue"], caller)
    launching.resume(ports, config, parked["id"])
    note = _mark_in_progress(ports, config, parked["project"], parked["issue"])
    return f"resumed {parked['id']} at {parked['node']}{note}"


def _policy_of(ports, config: dict, project: str, caller: str) -> dict:
    """La config qui juge un défaut : celle de la mission active quand son captain lance, comme dans `launch`."""
    mission = ports.store.active_mission(project)
    if mission and caller == mission["captain"]:
        return launching.config_of_mission(config, mission)
    return config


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
    return f"{route.workflow}: default, {route.fallback}" if route.fallback else route.workflow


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


# ---------- migrer la file vers les champs de Runwright ----------

LEGACY_TRUST = {"autopilot": "full", "assisted": "supervised"}


def migrate_fields(ports, config: dict, project: str, status_from: str, mode_from: str = "Mode") -> list[str]:
    """Recopie la file d'un ancien champ (`Ballet status`) dans `Runwright status`, et `Mode` dans `Trust`, pour les
    issues ouvertes ; refuse tant qu'un run du projet est vivant. Une ligne par issue recopiée, puis la suite."""
    live = ports.store.runs(project, live_only=True)
    if live:
        raise launching.LaunchRefused(f"{project} has live runs ({', '.join(r['id'] for r in live)}): "
                                      f"migrate once they are finished")
    queue = queue_settings({**config, "queue": {k: v for k, v in (config.get("queue") or {}).items() if k != "field"}})
    lines = []
    for value in sorted({queue[key] for key in ("proposed", "ready", "in_progress", "review") if queue[key]}):
        for issue in ports.code_host.issues_with_field(project, status_from, value):
            ports.code_host.set_field(project, issue.number, queue["field"], value)
            lines.append(f"#{issue.number}: {queue['field']} = {value}")
    for old, level in LEGACY_TRUST.items():
        for issue in ports.code_host.issues_with_field(project, mode_from, old):
            ports.code_host.set_field(project, issue.number, "Trust", level)
            lines.append(f"#{issue.number}: Trust = {level}")
    return lines + [f"Done. Now remove `field = {status_from!r}` from [queue] in the project's .runwright/config.toml."]

