"""The single address rule (docs/architecture.md §6): whom a message goes to, at the moment of sending."""

FIRST_MATE = "first-mate"


def owner_of(store, code_host, project: str, issue: int | None, mission_id: str | None = None) -> str:
    """The captain of the active mission that holds the issue, else the first-mate.

    A run without an issue (a shaping) belongs to the captain when it is attached to the active mission
    (`mission_id`)."""
    mission = store.active_mission(project)
    if mission is None:
        return FIRST_MATE
    if issue is None:
        held = mission_id is not None and mission_id == mission["id"]
    else:
        held = in_mission(mission, code_host.get_issue(project, issue))
    return mission["captain"] if held else FIRST_MATE


def in_mission(mission: dict, issue) -> bool:
    """An issue belongs to the mission of its parent (ADR 0008); a legacy mission (no `issue`) holds nothing."""
    return mission.get("issue") is not None and issue.parent == mission["issue"]


def mission_of(store, project: str, issue) -> dict | None:
    """The project's active mission when the issue's parent is its Mission issue, else None; no GitHub read: the caller
    already holds the issue."""
    mission = store.active_mission(project)
    return mission if mission and in_mission(mission, issue) else None


def deliver(orchestrator, address, kind: str, body: dict, sender: str) -> dict:
    """Resolve the address (`address()`) then send, under the same guard: reading the owner (GitHub) can fail as much
    as the send. Return the delivery fields to journal: `to` (None if it stays unknown), and `undelivered` and `error`
    when nothing left."""
    to = None
    try:
        to = address()
        orchestrator.send(to, kind, body, sender)
    except Exception as error:
        return {"to": to, "undelivered": True, "error": str(error)}
    return {"to": to}


def address_of_saved_run(store, code_host, run_id: str, known: str | None) -> str:
    """The address of a redelivery: the one already known, else the run's owner as the database keeps it."""
    if known:
        return known
    run = store.load_run(run_id)
    return owner_of(store, code_host, run["project"], run.get("issue"), run.get("mission"))


def judging_agents(store) -> list[str]:
    """The first-mate and the captains of the active missions (recorded `running`; a `closed` captain has nothing
    left)."""
    captains = [agent["name"] for agent in store.agents()
                if agent["name"].startswith("captain:") and agent["status"] == "running"]
    return [FIRST_MATE, *captains]


def missions_with_a_running_captain(store) -> list[dict]:
    """The missions whose captain is recorded `running`."""
    running = set(judging_agents(store)) - {FIRST_MATE}
    return [mission for mission in store.missions() if mission["captain"] in running]


def address_for_fact(store, code_host, fact: dict) -> str:
    """A known run, else the live run of the subject's issue, else its owner, else the first-mate."""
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
