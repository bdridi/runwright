"""Du shaping au building : les issues `ready` qui attendent, et le lancement de la suite (`runwright next`).

Le passage de `proposed` à `ready` (le oui du director, sur GitHub) est le seul déclencheur du building.
Déterministe : il choisit le workflow par la règle (`launch.workflow_for`) et laisse `launch` garder la capacité.
"""

from runwright import launch as launching
from runwright.config import queue_settings


def start_next(ports, config: dict, project: str, issues: list[int] | None, caller: str) -> list[str]:
    """Lance ce qui peut l'être ; rend une ligne par issue : `launched <run> (<workflow>)` ou `waiting: <raison>`."""
    numbers = issues if issues else _discovered(ports, config, project, caller)
    return [_start_one(ports, config, project, number, caller) for number in numbers]


def waiting_issues(ports, config: dict, project: str) -> list:
    """Les issues ouvertes `ready` du projet sans run vivant ni terminé avec succès (un échec peut être relancé)."""
    queue = queue_settings(config)
    finished = {run["issue"] for run in ports.store.runs(project) if run["status"] == "done"}
    return [issue for issue in ports.code_host.issues_with_field(project, queue["field"], queue["ready"])
            if issue.number not in finished and ports.store.live_run_for_issue(project, issue.number) is None]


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
        issue = ports.code_host.get_issue(project, number)
        workflow = launching.workflow_for(issue, config)
        run_id = launching.launch(ports, config, workflow, project, number, caller=caller)
        _mark_in_progress(ports, config, project, number)
    except launching.LaunchRefused as error:
        return f"waiting: {error}"
    except Exception as error:  # issue illisible, bloc mal formé
        return f"waiting: cannot start {project}#{number}: {error}"
    return f"launched {run_id} ({workflow})"


def _mark_in_progress(ports, config: dict, project: str, number: int) -> None:
    """Pose la valeur `in_progress` de la file, si le projet en définit une."""
    queue = queue_settings(config)
    if queue["in_progress"]:
        ports.code_host.set_field(project, number, queue["field"], queue["in_progress"])
