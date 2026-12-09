"""Le retour du director (`rework`) : le run qu'il rejoue et ses commentaires comme consigne (ADR 0001, décision 5).

Lit le store et le code host ; ne lance rien et n'envoie rien : `building` (pour `next`) et `monitor` (pour un run qui
attend) l'enchaînent.
"""

from datetime import datetime

from runwright import issue_block
from runwright.triggers import Route
from runwright.workflow import LAST


def last_run(store, project: str, number: int) -> dict | None:
    """Le dernier run de l'issue (le store les rend par date de départ) ; None quand elle n'en a pas."""
    runs = [run for run in store.runs(project) if run.get("issue") == number]
    return runs[-1] if runs else None


def replayed(store, project: str, number: int, route: Route) -> Route:
    """La route où `last` est le workflow du dernier run de l'issue ; sans run, elle reste `last` (`next` le dira)."""
    run = last_run(store, project, number) if route.workflow == LAST else None
    if run is None:
        return route
    return Route(run["workflow"], f"rework of {run['id']}; {route.reason}")


def running_spikes(ports, project: str, number: int) -> list[int]:
    """Les Spikes en cours dont la source est l'issue : un rework maintenant se passerait de leur résultat."""
    live = ports.store.runs(project, live_only=True)
    spikes = [run["issue"] for run in live if run["workflow"] == "spike" and run.get("issue") is not None]
    return [spike for spike in spikes
            if issue_block.read(ports.code_host.get_issue(project, spike).body).get("source") == number]


def ended_at(store, run_id: str) -> str | None:
    """L'instant où le run a fini : son dernier `run_finished`, sinon son dernier événement (un vieux run) ; None sans événement."""
    events = store.events(run_id)
    finished = [event for event in events if event["kind"] == "run_finished"]
    return (finished or events)[-1]["at"] if events else None


def comments_since(code_host, project: str, number: int, since: str | None) -> list:
    """Les commentaires de l'issue créés après `since`, anciens d'abord. Le temps décide, jamais l'auteur (Runwright et le
    director peuvent partager un compte) ; les instants se comparent en dates, le store écrit des millisecondes, GitHub non."""
    comments = code_host.issue_comments(project, number)
    if since is None:
        return comments
    return [comment for comment in comments
            if datetime.fromisoformat(comment.created_at) > datetime.fromisoformat(since)]


def instruction(number: int, comments: list, since_what: str) -> str:
    """La consigne (en anglais) que porte un rework : les commentaires du director, ou de quoi relire l'issue."""
    if not comments:
        return (f"The director sent #{number} back (rework) with no new comment on the issue: "
                "read the issue again and redo the work.")
    blocks = [f"{comment.author or 'someone'} at {comment.created_at}:\n{comment.body}" for comment in comments]
    return (f"The director sent #{number} back (rework). Their comments on the issue since {since_what}, "
            "oldest first:\n\n" + "\n\n".join(blocks))


def instruction_after_last_run(ports, project: str, number: int) -> str | None:
    """La consigne depuis la fin du dernier run de l'issue ; None quand elle n'a aucun run."""
    run = last_run(ports.store, project, number)
    if run is None:
        return None
    comments = comments_since(ports.code_host, project, number, ended_at(ports.store, run["id"]))
    return instruction(number, comments, f"the last run ({run['id']}) ended")


def remedy_for(escalation: dict, text: str) -> dict:
    """Le remède qui répond à ce qu'un run attend avec le texte du director : un gate est révisé, une question reçoit sa
    réponse, tout autre blocage (`<node>.blocked`, `worker.dead`…) repart du nœud avec le texte."""
    cause = escalation.get("cause", "")
    if cause.startswith("gate."):
        return {"remedy": "revise", "instruction": text}
    if cause == "question":
        return {"remedy": "answer", "answer": text}
    return {"remedy": "retry", "instruction": text}
