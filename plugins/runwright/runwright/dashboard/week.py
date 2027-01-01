"""How the factory did over the last 7 days, today and the six before (UTC), for all products or for one.

Everything is deduced from the runs, their events and the machine's sleeps (ADR 0003, 0004). The connection is the
server's (read-only, named rows).
"""

import json
import sqlite3
import statistics
from datetime import date, datetime, timedelta, timezone

from runwright.dashboard import asleep
from runwright.dashboard.at_work import holder_of

DAYS = 7


def figures(connection: sqlite3.Connection, project: str = "", today: str | None = None) -> dict:
    """The figures of the period which ends `today`, for `project` (empty: all products)."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    first = (date.fromisoformat(today) - timedelta(days=DAYS - 1)).isoformat()
    finished = _finished_runs(connection, project, first, today)
    unattended = _unattended(connection, finished)
    return {"project": project, "finished": len(finished), "unattended": len(unattended),
            "unattended_share": len(unattended) / len(finished) if finished else None,
            "build_seconds": _median_build_seconds(finished, asleep.sleeps(connection)),
            "usd": _spent(connection, project, first, today)}


def _finished_runs(connection: sqlite3.Connection, project: str, first: str, last: str) -> list[dict]:
    """The runs done or failed which ended from the day `first` to the day `last`, each with `ended_at`."""
    ends = _end_instants(connection)
    rows = connection.execute("""SELECT id, family, mode, owner, status, started_at, updated_at FROM runs
                                 WHERE status IN ('done', 'failed') AND (? = '' OR project = ?)""", (project, project))
    runs = [dict(row, ended_at=ends.get(row["id"], row["updated_at"])) for row in rows]
    return [run for run in runs if first <= run["ended_at"][:10] <= last]


def _end_instants(connection: sqlite3.Connection) -> dict[str, str]:
    """When each run ended, the last time if it was resumed, read in one pass: `events` has no index on `run_id`."""
    return dict(connection.execute("SELECT run_id, max(at) FROM events WHERE kind = 'run_finished' GROUP BY run_id"))


def _median_build_seconds(finished: list[dict], sleeps: list[dict]) -> float | None:
    """The median time, from start to end, waits included and the machine's sleep left out, of the done building runs;
    None without one."""
    times = [_seconds_awake_from_start_to_end(run, sleeps) for run in finished
             if run["status"] == "done" and run["family"] == "building"]
    return statistics.median(times) if times else None


def _seconds_awake_from_start_to_end(run: dict, sleeps: list[dict]) -> float:
    elapsed = datetime.fromisoformat(run["ended_at"]) - datetime.fromisoformat(run["started_at"])
    return elapsed.total_seconds() - asleep.seconds_asleep(sleeps, run["started_at"], run["ended_at"])


def _spent(connection: sqlite3.Connection, project: str, first: str, last: str) -> float:
    """What was spent from the day `first` to the day `last`; unpriced lines count for nothing.

    The whole factory: runs and steering. A product: its runs, whatever their status, and its captain, never the
    first-mate, who serves them all (the Costs page of a product adds it)."""
    # `substr` rather than `LIKE`, where the `_` of a repo's name would match any character.
    total, = connection.execute("""SELECT coalesce(sum(usd), 0) FROM costs
                                   WHERE day BETWEEN :first AND :last
                                     AND (:project = '' OR run_id IN (SELECT id FROM runs WHERE project = :project)
                                          OR substr(agent, 1, length(:captain)) = :captain)""",
                                {"first": first, "last": last, "project": project,
                                 "captain": f"captain:{project}:"}).fetchone()
    return total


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
