"""A mission's programme: the issues of its Preparation and of its milestone, and where each one stands.

One row per draft of the shaping runs (with its number once published), then each issue of the milestone that is not
already a row, then each issue of a building run still missing (an issue the captain added on the way). An issue is
finished when a building run has ended on it (`done`) or it is closed on GitHub. Everything is read in the database
(the milestone issues are noted on the mission): the dashboard never calls GitHub.

States of a row: done, running, waiting, escalated (the current building run), stopped (its last run failed or is
parked), draft (not yet published), blocked (published, a blocker of the programme is not finished), todo (published,
ready).
"""

LIVE = ("running", "waiting", "escalated")


def items(shaping_runs: list[dict], building_runs: list[dict], milestone_issues=()) -> list[dict]:
    """The rows of the programme; `shaping_runs` hold their read `state`, `building_runs` go from the oldest to the most
    recent, `milestone_issues` are those noted on the mission."""
    rows = _from_drafts(shaping_runs)
    rows += [_from_milestone(issue) for issue in milestone_issues if issue["number"] not in _numbers(rows)]
    rows += [_added_on_the_way(issue) for issue in _issues_of(building_runs) if issue not in _numbers(rows)]
    runs_by_issue = _runs_by_issue(building_runs)
    done = {issue for issue, runs in runs_by_issue.items() if any(run["status"] == "done" for run in runs)}
    done |= _closed(milestone_issues)
    pending = {_identity(row) for row in rows} - done
    return [_with_state(row, runs_by_issue.get(row["issue"], []), done, pending) for row in rows]


def progress(programme: list[dict]) -> dict:
    """The finished issues out of the programme's issues."""
    return {"done": sum(row["state"] == "done" for row in programme), "total": len(programme)}


def drafts_of(state: dict) -> list[dict]:
    """The drafts a shaping run returned (in its context, as soon as product finished)."""
    return list((state.get("context") or {}).get("drafts") or [])


# --- the rows -------------------------------------------------------------------------------------------------------

def _from_drafts(shaping_runs: list[dict]) -> list[dict]:
    rows, seen = [], set()
    for run in shaping_runs:
        published = (run["state"].get("context") or {}).get("published") or {}
        for draft in drafts_of(run["state"]):
            issue = published.get(draft.get("key"))
            if issue is not None and issue in seen:
                continue
            seen.add(issue)
            rows.append(_row(issue, draft.get("title"), draft.get("key"), run["id"],
                             [published.get(key, key) for key in draft.get("blocked_by") or []]))
    return rows


def _from_milestone(issue: dict) -> dict:
    return _row(issue["number"], issue["title"], None, "milestone", issue["blocked_by"])


def _added_on_the_way(issue: int) -> dict:
    return _row(issue, None, None, None, [])


def _row(issue, title, key, source, blocked_by) -> dict:
    return {"issue": issue, "title": title, "key": key, "source": source, "blocked_by": blocked_by}


def _identity(row: dict):
    """What another row designates it by as a blocker: its number, else the key of its draft."""
    return row["key"] if row["issue"] is None else row["issue"]


def _with_state(row: dict, runs: list[dict], done: set, pending: set) -> dict:
    latest = runs[-1] if runs else None
    run = {"run": latest["id"], "workflow": latest["workflow"], "node": latest["node"],
           "worker": latest.get("worker")} if latest else {"run": None, "workflow": None, "node": None, "worker": None}
    return {**row, **run, "state": _state(row, latest, done, pending)}


def _state(row: dict, latest: dict | None, done: set, pending: set) -> str:
    if row["issue"] in done:
        return "done"
    if latest and latest["status"] in LIVE:
        return latest["status"]
    if latest:
        return "stopped"
    if row["issue"] is None:
        return "draft"
    return "blocked" if any(blocker in pending for blocker in row["blocked_by"]) else "todo"


def _numbers(rows: list[dict]) -> set[int]:
    return {row["issue"] for row in rows if row["issue"] is not None}


def _closed(milestone_issues) -> set[int]:
    return {issue["number"] for issue in milestone_issues if issue["state"] == "closed"}


def _issues_of(building_runs: list[dict]) -> list[int]:
    return list(dict.fromkeys(run["issue"] for run in building_runs if run["issue"] is not None))


def _runs_by_issue(building_runs: list[dict]) -> dict:
    grouped = {}
    for run in building_runs:
        if run["issue"] is not None:
            grouped.setdefault(run["issue"], []).append(run)
    return grouped
