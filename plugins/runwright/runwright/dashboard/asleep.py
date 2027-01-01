"""The time the machine slept, which no duration counts: the sleeps the monitor recorded, clipped to a window. The
connection is the server's (read-only, named rows)."""

import sqlite3
from datetime import datetime, timezone


def sleeps(connection: sqlite3.Connection) -> list[dict]:
    """Every recorded sleep, `{started_at, ended_at}`, the oldest first."""
    rows = connection.execute("SELECT started_at, ended_at FROM sleeps ORDER BY started_at")
    return [dict(row) for row in rows]


def with_asleep(connection: sqlite3.Connection, runs: list[dict], live: tuple) -> list[dict]:
    """Each run with `asleep_seconds`, how long the machine slept since it started: up to now while its status is one
    of `live`, else up to its end (`updated_at`)."""
    recorded, now = sleeps(connection), datetime.now(timezone.utc).isoformat()
    return [{**run, "asleep_seconds": seconds_asleep(recorded, run["started_at"],
                                                     now if run["status"] in live else run["updated_at"])}
            for run in runs]


def seconds_asleep(recorded: list[dict], started_at: str, ended_at: str) -> float:
    """How long the machine slept between these two instants; 0 when a row lacks one of them."""
    if not started_at or not ended_at:
        return 0.0
    start, end = datetime.fromisoformat(started_at), datetime.fromisoformat(ended_at)
    return sum(_seconds_within(sleep, start, end) for sleep in recorded)


def _seconds_within(sleep: dict, start: datetime, end: datetime) -> float:
    fell_asleep, woke = datetime.fromisoformat(sleep["started_at"]), datetime.fromisoformat(sleep["ended_at"])
    return max(0.0, (min(woke, end) - max(fell_asleep, start)).total_seconds())
