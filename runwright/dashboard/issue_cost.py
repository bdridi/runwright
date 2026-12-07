"""Ce qu'a coûté une issue, tous ses runs réunis, par rôle (clé projet + issue, ADR 0003, décision 5).

La connexion est celle du serveur (lecture seule, lignes nommées). Seules les lignes de coût rattachées à un run
comptent : les sessions du first-mate et des captains n'en ont pas et ne sont jamais réparties entre les issues. Les
rôles sortent tels qu'ils sont notés ; la page les regroupe.
"""

import sqlite3


def of(connection: sqlite3.Connection, project: str, issue: int | None) -> dict | None:
    """Le coût de l'issue : son total connu, sa part par rôle et ses runs ; None pour un run sans issue."""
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
    """Les runs de l'issue, le plus récent d'abord, chacun avec son coût connu."""
    rows = connection.execute("""SELECT id, workflow, status, (SELECT sum(usd) FROM costs WHERE run_id = runs.id) AS usd
                                 FROM runs WHERE project = ? AND issue = ? ORDER BY started_at DESC, id DESC""",
                              (project, issue))
    return [dict(row) for row in rows]
