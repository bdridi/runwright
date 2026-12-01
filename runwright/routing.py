"""La règle unique d'adresse (docs/architecture.md §6) : à qui va un message, au moment de l'envoi."""

FIRST_MATE = "first-mate"


def owner_of(store, code_host, project: str, issue: int | None) -> str:
    """Le captain de la mission active qui contient l'issue, sinon le first-mate."""
    mission = store.active_mission(project)
    if mission is None or issue is None:
        return FIRST_MATE
    if code_host.get_issue(project, issue).milestone == mission["milestone"]:
        return f"captain:{project}:{mission['milestone']}"
    return FIRST_MATE


def address_for_fact(store, code_host, fact: dict) -> str:
    """Un run connu, sinon le run vivant de l'issue du sujet, sinon son propriétaire, sinon le first-mate."""
    detail = fact.get("detail") or {}
    run = fact.get("run") or detail.get("run")
    project = fact.get("project") or detail.get("project")
    issue = fact.get("issue") if fact.get("issue") is not None else detail.get("issue")
    if run:
        return f"run:{run}"
    if not project or issue is None:
        return FIRST_MATE
    live = store.live_run_for_issue(project, issue)
    if live:
        return f"run:{live['id']}"
    return owner_of(store, code_host, project, issue)
