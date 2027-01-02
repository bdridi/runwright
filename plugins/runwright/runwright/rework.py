"""The director's return (`rework`): the run it replays and their comments as the instruction (ADR 0001, decision 5).

Reads the store and the code host; launches nothing and sends nothing: `building` (for `next`) and `monitor` (for a
run that waits) chain it.
"""

from datetime import datetime
from typing import NamedTuple

from runwright import choices, issue_block, writers
from runwright.triggers import Route
from runwright.workflow import LAST


def last_run(store, project: str, number: int) -> dict | None:
    """The issue's last run (the store returns them by start date); None when it has none."""
    runs = [run for run in store.runs(project) if run.get("issue") == number]
    return runs[-1] if runs else None


def replayed(store, project: str, number: int, route: Route) -> Route:
    """The route where `last` is the workflow of the issue's last run; without a run, it stays `last` (`next` will say
    so)."""
    run = last_run(store, project, number) if route.workflow == LAST else None
    if run is None:
        return route
    return Route(run["workflow"], f"rework of {run['id']}; {route.reason}")


def running_spikes(ports, project: str, number: int) -> list[int]:
    """The Spikes in progress whose source is the issue: a rework now would do without their result."""
    live = ports.store.runs(project, live_only=True)
    spikes = [run["issue"] for run in live if run["workflow"] == "spike" and run.get("issue") is not None]
    return [spike for spike in spikes
            if issue_block.read(ports.code_host.get_issue(project, spike).body).get("source") == number]


def ended_at(store, run_id: str) -> str | None:
    """The instant the run ended: its last `run_finished`, else its last event (an old run); None without an event."""
    events = store.events(run_id)
    finished = [event for event in events if event["kind"] == "run_finished"]
    return (finished or events)[-1]["at"] if events else None


def comments_since(code_host, project: str, number: int, since: str | None) -> tuple[list, list]:
    """The issue's comments created after `since`, oldest first, but the choices comment: those of who can write, then
    those left out (`writers.split`). The permission decides, never the name (Runwright and the director may share an
    account); instants compare as dates, the store writes milliseconds, GitHub does not."""
    comments = [comment for comment in code_host.issue_comments(project, number)
                if not choices.is_comment(comment.body)]
    if since is not None:
        comments = [comment for comment in comments
                    if datetime.fromisoformat(comment.created_at) > datetime.fromisoformat(since)]
    return writers.split(code_host, project, comments)


def instruction(number: int, comments: list, left_out: list, since_what: str) -> str:
    """The instruction (in English) a rework holds: the director's comments, or what is needed to read the issue
    again."""
    if not comments and left_out:
        return (f"The director sent #{number} back (rework). The comments on the issue since {since_what} were left "
                "out, their authors' write permission not being confirmed: read the issue again and redo the work.")
    if not comments:
        return (f"The director sent #{number} back (rework) with no new comment on the issue: "
                "read the issue again and redo the work.")
    blocks = [f"{comment.author or 'someone'} at {comment.created_at}:\n{comment.body}" for comment in comments]
    return (f"The director sent #{number} back (rework). Their comments on the issue since {since_what}, "
            "oldest first:\n\n" + "\n\n".join(blocks))


class Rework(NamedTuple):
    """What a run that replays the issue is given, and the comments left out, for its journal."""
    instruction: str | None = None
    left_out: tuple | list = ()


def instruction_after_last_run(ports, project: str, number: int) -> Rework:
    """The rework since the end of the issue's last run; without an instruction when it has no run."""
    run = last_run(ports.store, project, number)
    if run is None:
        return Rework()
    comments, left_out = comments_since(ports.code_host, project, number, ended_at(ports.store, run["id"]))
    return Rework(instruction(number, comments, left_out, f"the last run ({run['id']}) ended"), left_out)


def remedy_for(escalation: dict, text: str) -> dict:
    """The remedy that answers what a run is waiting for with the director's text: a gate is revised, a question gets
    its
    answer, any other blockage (`<node>.blocked`, `worker.dead`…) starts again from the node with the text."""
    cause = escalation.get("cause", "")
    if cause.startswith("gate."):
        return {"remedy": "revise", "instruction": text}
    if cause == "question":
        return {"remedy": "answer", "answer": text}
    return {"remedy": "retry", "instruction": text}
