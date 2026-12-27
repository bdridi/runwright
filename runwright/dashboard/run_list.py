"""The list of the Workflows page: the runs of a scope (a project, or all), filtered, counted and paginated in SQL.

The connection is the server's (read-only, named rows). The query is that of `/api/runs`, as texts; a missing or empty
value filters nothing.
"""

import json
import sqlite3

from runwright.dashboard.at_work import with_workers

LIVE = ("running", "waiting", "escalated")
# The director's statuses (ADR 0003, decision 3); `active`, that of the old links, gathers the first two.
GROUPS = {"running": ("running", "waiting"), "needs": ("escalated",), "active": LIVE}
STATUS_CHOICES = ("", "running", "needs", "parked", "done", "failed")  # `""`: all
PER_PAGE = 10
MAX_PER_PAGE = 100
WITH_CHOICES = ("json_extract(state_json, '$.context.choices.url') IS NOT NULL", [])
FAMILY_ORDER = ("shaping", "building")  # then any other family, in alphabetical order


def choices_of(state: dict) -> dict | None:
    """The choices a run listed on its issue (`url` of the comment, count `by` author); None when there is none."""
    return (state.get("context") or {}).get("choices")


def page(connection: sqlite3.Connection, query: dict) -> dict:
    """One page of the list: the size of the scope, what runs in it, the number of runs that pass the filters and their
    rows. The banner of the active ones (`active`) ignores the filters; each
    facet applies all the filters but its own."""
    filters = _filters(query)
    total = _count(connection, filters)
    per_page = min(max(_number(query, "per_page", PER_PAGE), 1), MAX_PER_PAGE)
    number = min(max(_number(query, "page", 1), 1), max(1, -(-total // per_page)))
    project = query.get("project", "")
    scope = _filters({"project": project})
    rows = _rows_of_page(connection, filters, per_page, (number - 1) * per_page)
    return {
        "scope": {"project": project, "runs": _count(connection, scope)},
        "active": _active_band(connection, scope),
        "facets": _facets(connection, filters, scope),
        "total": total,
        "page": number,
        "per_page": per_page,
        "runs": with_workers(connection, _with_choices(rows)),
    }


def _active_band(connection: sqlite3.Connection, scope: dict) -> dict:
    """The active runs of the scope: running and waiting for a decision, then per family with their workflows (most
    played, then most recent, first)."""
    where, values = _where({**scope, "status": _status_filter("active")})
    rows = connection.execute(f"""SELECT status, family, workflow, count(*) AS runs, max(started_at) AS last_at
                                  FROM runs {where} GROUP BY status, family, workflow""", values).fetchall()
    latest = _latest_starts(rows)
    by_status = {status: sum(workflows.values()) for status, workflows in _totals(rows, "status").items()}
    return {**{group: sum(by_status.get(status, 0) for status in GROUPS[group]) for group in ("running", "needs")},
            "families": [_family_block(family, workflows, latest) for family, workflows
                         in sorted(_totals(rows, "family").items(), key=lambda item: _family_rank(item[0]))]}


def _facets(connection: sqlite3.Connection, filters: dict, scope: dict) -> dict:
    return {"status": _status_facet(connection, _without(filters, "status")),
            "family": _family_facet(connection, _without(filters, "family"), scope),
            "workflow": _workflow_facet(connection, _without(filters, "workflow"), scope, filters.get("family")),
            "choices": _count(connection, {**filters, "choices": WITH_CHOICES})}


def _status_facet(connection: sqlite3.Connection, filters: dict) -> dict:
    return {status: _count(connection, {**filters, "status": _status_filter(status)} if status else filters)
            for status in STATUS_CHOICES}


def _family_facet(connection: sqlite3.Connection, filters: dict, scope: dict) -> list[dict]:
    """All the families of the scope, even without a run that passes the filters."""
    counts = _counts_by(connection, "family", filters)
    families = sorted((family for family, in _counts_by(connection, "family", scope)), key=_family_rank)
    return [{"family": family, "runs": counts.get((family,), 0)} for family in families]


def _workflow_facet(connection: sqlite3.Connection, filters: dict, scope: dict, family: tuple | None) -> list[dict]:
    """The workflows of the scope, or of the chosen family only, filed by family."""
    listed = _counts_by(connection, "family, workflow", {**scope, "family": family} if family else scope)
    counts = _counts_by(connection, "family, workflow", filters)
    return [{"family": found, "workflow": workflow, "runs": counts.get((found, workflow), 0)}
            for found, workflow in sorted(listed, key=lambda key: (_family_rank(key[0]), key[1] or ""))]


def _counts_by(connection: sqlite3.Connection, columns: str, filters: dict) -> dict:
    where, values = _where(filters)
    rows = connection.execute(f"SELECT {columns}, count(*) FROM runs {where} GROUP BY {columns}", values)
    return {tuple(row)[:-1]: tuple(row)[-1] for row in rows}


def _without(filters: dict, name: str) -> dict:
    return {key: value for key, value in filters.items() if key != name}


def _totals(rows: list, key: str) -> dict:
    """For each value of `key`, the runs of each of its workflows."""
    found: dict = {}
    for row in rows:
        workflows = found.setdefault(row[key], {})
        workflows[row["workflow"]] = workflows.get(row["workflow"], 0) + row["runs"]
    return found


def _latest_starts(rows: list) -> dict:
    """The last start of each (family, workflow)."""
    found: dict = {}
    for row in rows:
        key = row["family"], row["workflow"]
        found[key] = max(found.get(key, ""), row["last_at"] or "")
    return found


def _family_block(family: str, workflows: dict, latest: dict) -> dict:
    by_name = sorted(workflows.items())
    ranked = sorted(by_name, key=lambda item: (item[1], latest[family, item[0]]), reverse=True)
    return {"family": family, "runs": sum(workflows.values()),
            "workflows": [{"workflow": workflow, "runs": runs} for workflow, runs in ranked]}


def _family_rank(family: str) -> tuple:
    return (FAMILY_ORDER.index(family) if family in FAMILY_ORDER else len(FAMILY_ORDER), family or "")


def _filters(query: dict) -> dict:
    """Each requested filter: its name, its SQL condition and its values."""
    found = {name: (f"{name} = ?", [query[name]]) for name in ("project", "family", "workflow") if query.get(name)}
    if query.get("status"):
        found["status"] = _status_filter(query["status"])
    if query.get("q"):
        found["q"] = _text_filter(query["q"])
    if query.get("choices"):
        found["choices"] = WITH_CHOICES
    return found


def _status_filter(status: str) -> tuple[str, list]:
    statuses = GROUPS.get(status, (status,))
    return f"status IN ({_marks(statuses)})", list(statuses)


def _text_filter(text: str) -> tuple[str, list]:
    """The text, as it is and regardless of case, in the id, the title, the request or `#<issue>`."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    columns = ("id", "title", "request", "'#' || issue")
    clause = " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in columns)
    return f"({clause})", [f"%{escaped}%"] * len(columns)


def _where(filters: dict) -> tuple[str, list]:
    clauses = " AND ".join(clause for clause, _ in filters.values())
    return f"WHERE {clauses}" if clauses else "", [value for _, values in filters.values() for value in values]


def _count(connection: sqlite3.Connection, filters: dict) -> int:
    where, values = _where(filters)
    return connection.execute(f"SELECT count(*) FROM runs {where}", values).fetchone()[0]


def _rows_of_page(connection: sqlite3.Connection, filters: dict, limit: int, offset: int) -> list[dict]:
    """The active ones first, then from the most recent to the oldest; costs are only read for the returned rows."""
    where, values = _where(filters)
    order = f"ORDER BY coalesce(status IN ({_marks(LIVE)}), 0) DESC, started_at DESC, id DESC"
    sql = f"""SELECT shown.*,
                     (SELECT sum(usd) FROM costs WHERE run_id = shown.id) AS cost_usd,
                     (SELECT count(*) FROM costs WHERE run_id = shown.id AND usd IS NOT NULL) AS priced
              FROM (SELECT id, workflow, family, project, issue, request, mission, owner, mode, node, status,
                           started_at, updated_at, title, state_json
                    FROM runs {where} {order} LIMIT ? OFFSET ?) AS shown {order}"""
    rows = connection.execute(sql, [*values, *LIVE, limit, offset, *LIVE])
    return [dict(row) for row in rows]


def _with_choices(rows: list[dict]) -> list[dict]:
    return [{**row, "choices": choices_of(json.loads(row["state_json"] or "{}"))} for row in rows]


def _number(query: dict, key: str, default: int) -> int:
    try:
        return int(query.get(key, default))
    except ValueError:
        return default


def _marks(values) -> str:
    return ",".join("?" * len(values))
