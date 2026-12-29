"""How the factory did over the last 7 days, today and the six before (UTC), for all products or for one.

Nothing is recorded for that: everything is deduced from the runs and their events (ADR 0003, 0004). The connection is
the server's (read-only, named rows).
"""

import sqlite3
from datetime import date, datetime, timedelta, timezone

DAYS = 7


def figures(connection: sqlite3.Connection, project: str = "", today: str | None = None) -> dict:
    """The figures of the period which ends `today`, for `project` (empty: all products)."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    first = (date.fromisoformat(today) - timedelta(days=DAYS - 1)).isoformat()
    finished = _finished_runs(connection, project, first, today)
    return {"project": project, "finished": len(finished)}


def _finished_runs(connection: sqlite3.Connection, project: str, first: str, last: str) -> list[sqlite3.Row]:
    """The runs done or failed which ended from the day `first` to the day `last`."""
    ends = _end_instants(connection)
    runs = connection.execute("""SELECT id, updated_at FROM runs
                                 WHERE status IN ('done', 'failed') AND (? = '' OR project = ?)""", (project, project))
    return [run for run in runs if first <= ends.get(run["id"], run["updated_at"])[:10] <= last]


def _end_instants(connection: sqlite3.Connection) -> dict[str, str]:
    """When each run ended, the last time if it was resumed, read in one pass: `events` has no index on `run_id`."""
    return dict(connection.execute("SELECT run_id, max(at) FROM events WHERE kind = 'run_finished' GROUP BY run_id"))
