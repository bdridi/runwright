"""The time the machine slept, which no duration counts: the sleeps the monitor recorded, clipped to a window. The
connection is the server's (read-only, named rows)."""

import sqlite3
from datetime import datetime


def sleeps(connection: sqlite3.Connection) -> list[dict]:
    """Every recorded sleep, `{started_at, ended_at}`, the oldest first."""
    rows = connection.execute("SELECT started_at, ended_at FROM sleeps ORDER BY started_at")
    return [dict(row) for row in rows]


def seconds_asleep(recorded: list[dict], started_at: str, ended_at: str) -> float:
    """How long the machine slept between these two instants."""
    start, end = datetime.fromisoformat(started_at), datetime.fromisoformat(ended_at)
    return sum(_seconds_within(sleep, start, end) for sleep in recorded)


def _seconds_within(sleep: dict, start: datetime, end: datetime) -> float:
    fell_asleep, woke = datetime.fromisoformat(sleep["started_at"]), datetime.fromisoformat(sleep["ended_at"])
    return max(0.0, (min(woke, end) - max(fell_asleep, start)).total_seconds())
