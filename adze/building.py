"""Du shaping au building : les issues publiées qui attendent, et le lancement de la suite (`adze next`).

Déterministe : il choisit le workflow par la règle (`launch.workflow_for`) et laisse `launch` garder la capacité.
"""

from adze import launch as launching


def start_next(ports, config: dict, project: str, issues: list[int] | None, caller: str) -> list[str]:
    """Lance ce qui peut l'être ; rend une ligne par issue : `launched <run> (<workflow>)` ou `waiting: <raison>`."""
    numbers = issues if issues else _discovered(ports, project, caller)
    return [_start_one(ports, config, project, number, caller) for number in numbers]


def waiting_issues(ports, project: str) -> list:
    """Les issues ouvertes publiées par un run `done` du projet et qui n'ont encore aucun run."""
    played = {run["issue"] for run in ports.store.runs(project) if run.get("issue") is not None}
    found = []
    for number in published_numbers(ports.store, project):
        issue = _read(ports, project, number)
        if issue is not None and issue.state == "open" and number not in played:
            found.append(issue)
    return found


def published_numbers(store, project: str) -> list[int]:
    """Les numéros d'issues publiés par les runs `done` du projet (clé du draft -> numéro), sans doublon."""
    numbers: list[int] = []
    for run in store.runs(project):
        if run["status"] == "done":
            numbers += [n for n in (run.get("context") or {}).get("published", {}).values() if n not in numbers]
    return numbers


def _discovered(ports, project: str, caller: str) -> list[int]:
    issues = waiting_issues(ports, project)
    mission = ports.store.active_mission(project)
    if mission and caller == mission["captain"]:
        issues = [issue for issue in issues if issue.milestone == mission["milestone"]]
    return [issue.number for issue in issues]


def _start_one(ports, config: dict, project: str, number: int, caller: str) -> str:
    try:
        issue = ports.code_host.get_issue(project, number)
        workflow = launching.workflow_for(issue, config)
        run_id = launching.launch(ports, config, workflow, project, number, caller=caller)
    except launching.LaunchRefused as error:
        return f"waiting: {error}"
    except Exception as error:  # issue illisible, bloc mal formé
        return f"waiting: cannot start {project}#{number}: {error}"
    return f"launched {run_id} ({workflow})"


def _read(ports, project: str, number: int):
    try:
        return ports.code_host.get_issue(project, number)
    except Exception:
        return None
