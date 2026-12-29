"""How the factory did over the last 7 days, today and the six before (UTC), for all products or for one.

Nothing is recorded for that: everything is deduced from the runs and their events (ADR 0003, 0004). The connection is
the server's (read-only, named rows).
"""

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from runwright.dashboard.at_work import holder_of

DAYS = 7


def figures(connection: sqlite3.Connection, project: str = "", today: str | None = None) -> dict:
    """The figures of the period which ends `today`, for `project` (empty: all products)."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    first = (date.fromisoformat(today) - timedelta(days=DAYS - 1)).isoformat()
    finished = _finished_runs(connection, project, first, today)
    unattended = _unattended(connection, finished)
    return {"project": project, "finished": len(finished), "unattended": len(unattended),
            "unattended_share": len(unattended) / len(finished) if finished else None}


def _finished_runs(connection: sqlite3.Connection, project: str, first: str, last: str) -> list[dict]:
    """The runs done or failed which ended from the day `first` to the day `last`."""
    ends = _end_instants(connection)
    runs = connection.execute("""SELECT id, mode, owner, status, updated_at FROM runs
                                 WHERE status IN ('done', 'failed') AND (? = '' OR project = ?)""", (project, project))
    return [dict(run) for run in runs if first <= ends.get(run["id"], run["updated_at"])[:10] <= last]


def _end_instants(connection: sqlite3.Connection) -> dict[str, str]:
    """When each run ended, the last time if it was resumed, read in one pass: `events` has no index on `run_id`."""
    return dict(connection.execute("SELECT run_id, max(at) FROM events WHERE kind = 'run_finished' GROUP BY run_id"))


def _unattended(connection: sqlite3.Connection, finished: list[dict]) -> list[dict]:
    """The done runs which arrived without the director: never a live shaping, which they hold from start to end."""
    candidates = {run["id"]: run for run in finished if run["status"] == "done" and run["mode"] != "interactive"}
    asked = _runs_asking_the_director(connection, candidates)
    return [run for run_id, run in candidates.items() if run_id not in asked]


def _runs_asking_the_director(connection: sqlite3.Connection, runs: dict[str, dict]) -> set[str]:
    """Among `runs`, by id, those which asked the director for a decision; their events are read in one pass."""
    events = connection.execute("SELECT run_id, kind, data_json FROM events WHERE kind IN ('escalation', 'gate')")
    return {run_id for run_id, kind, data in events
            if run_id in runs and _asks_the_director(runs[run_id], kind, json.loads(data))}


def _asks_the_director(run: dict, kind: str, data: dict) -> bool:
    """A parked gate ends its run without any escalation; an escalation asks whoever holds it."""
    if kind == "gate":
        return data.get("policy") == "park"
    cause = data.get("body", data).get("cause")
    return holder_of(run, {"cause": cause, "to": data.get("to")}) == "director"
