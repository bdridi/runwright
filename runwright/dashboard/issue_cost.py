"""What an issue cost, all its runs together, per role (key project + issue, ADR 0003, decision 5).

The connection is the server's (read-only, named rows). Only the cost lines attached to a run count: the sessions of
the first-mate and the captains have none and are never split between the issues. The roles come out as they are noted;
the page groups them.
"""

import sqlite3


def of(connection: sqlite3.Connection, project: str, issue: int | None) -> dict | None:
    """The cost of the issue: its known total, its share per role and its runs; None for a run without an issue."""
    if issue is None:
        return None
    by_role = _by_role(connection, project, issue)
    return {"issue": issue, "total_usd": sum(line["usd"] or 0 for line in by_role), "by_role": by_role,
            "runs": _runs(connection, project, issue)}


def _by_role(connection: sqlite3.Connection, project: str, issue: int) -> list[dict]:
    rows = connection.execute("""SELECT c.role AS name, sum(c.usd) AS usd FROM costs c JOIN runs r ON r.id = c.run_id
                                 WHERE r.project = ? AND r.issue = ? GROUP BY c.role ORDER BY c.role""",
                              (project, issue))
    return [dict(row) for row in rows]


def _runs(connection: sqlite3.Connection, project: str, issue: int) -> list[dict]:
    """The issue's runs, the most recent first, each with its known cost."""
    rows = connection.execute("""SELECT id, workflow, status, (SELECT sum(usd) FROM costs WHERE run_id = runs.id) AS usd
                                 FROM runs WHERE project = ? AND issue = ? ORDER BY started_at DESC, id DESC""",
                              (project, issue))
    return [dict(row) for row in rows]
