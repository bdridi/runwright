"""La règle unique d'adresse (docs/architecture.md §6) : à qui va un message, au moment de l'envoi."""

FIRST_MATE = "first-mate"


def owner_of(store, code_host, project: str, issue: int | None, mission_id: str | None = None) -> str:
    """Le captain de la mission active qui contient l'issue, sinon le first-mate.

    Un run sans issue (un shaping) appartient au captain quand il est rattaché à la mission active (`mission_id`)."""
    mission = store.active_mission(project)
    if mission is None:
        return FIRST_MATE
    if issue is None:
        in_mission = mission_id is not None and mission_id == mission["id"]
    else:
        in_mission = code_host.get_issue(project, issue).milestone == mission["milestone"]
    return f"captain:{project}:{mission['milestone']}" if in_mission else FIRST_MATE


def mission_of(store, project: str, issue) -> dict | None:
    """La mission active du projet quand le milestone de l'issue est le sien, sinon None ; aucune lecture GitHub :
    l'appelant tient déjà l'issue."""
    mission = store.active_mission(project)
    return mission if mission and issue.milestone == mission["milestone"] else None


def deliver(orchestrator, address, kind: str, body: dict, sender: str) -> dict:
    """Résout l'adresse (`address()`) puis envoie, sous la même garde : lire le propriétaire (GitHub) peut échouer
    autant que l'envoi. Rend les champs de livraison à journaliser : `to` (None s'il reste inconnu), et `undelivered`
    et `error` quand rien n'est parti."""
    to = None
    try:
        to = address()
        orchestrator.send(to, kind, body, sender)
    except Exception as error:
        return {"to": to, "undelivered": True, "error": str(error)}
    return {"to": to}


def address_of_saved_run(store, code_host, run_id: str, known: str | None) -> str:
    """L'adresse d'une relivraison : celle déjà connue, sinon le propriétaire du run tel que la base le garde."""
    if known:
        return known
    run = store.load_run(run_id)
    return owner_of(store, code_host, run["project"], run.get("issue"), run.get("mission"))


def judging_agents(store) -> list[str]:
    """Le first-mate et les captains des missions actives (inscrits `running` ; un captain `closed` n'a plus rien)."""
    captains = [agent["name"] for agent in store.agents()
                if agent["name"].startswith("captain:") and agent["status"] == "running"]
    return [FIRST_MATE, *captains]


def missions_with_a_running_captain(store) -> list[dict]:
    """Les missions dont le captain est inscrit `running`."""
    running = set(judging_agents(store)) - {FIRST_MATE}
    return [mission for mission in store.missions() if mission["captain"] in running]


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
