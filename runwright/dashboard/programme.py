"""Le programme d'une mission : les issues de sa Préparation et de son milestone, et où en est chacune.

Une ligne par draft des runs de shaping (avec son numéro une fois publié), puis chaque issue du milestone qui n'est pas
déjà une ligne, puis chaque issue d'un run building encore absente (une issue ajoutée en route par le captain). Une issue
est terminée quand un run building a fini sur elle (`done`) ou qu'elle est fermée sur GitHub. Tout se lit dans la base
(les issues du milestone sont notées sur la mission) : le dashboard n'appelle jamais GitHub.

États d'une ligne : done, running, waiting, escalated (le run building en cours), stopped (son dernier run a échoué ou
est parqué), draft (pas encore publiée), blocked (publiée, un bloquant du programme n'est pas terminé), todo (publiée, prête).
"""

LIVE = ("running", "waiting", "escalated")


def items(shaping_runs: list[dict], building_runs: list[dict], milestone_issues=()) -> list[dict]:
    """Les lignes du programme ; `shaping_runs` portent leur `state` lu, `building_runs` vont du plus ancien au plus récent,
    `milestone_issues` sont celles notées sur la mission."""
    rows = _from_drafts(shaping_runs)
    rows += [_from_milestone(issue) for issue in milestone_issues if issue["number"] not in _numbers(rows)]
    rows += [_added_on_the_way(issue) for issue in _issues_of(building_runs) if issue not in _numbers(rows)]
    runs_by_issue = _runs_by_issue(building_runs)
    done = {issue for issue, runs in runs_by_issue.items() if any(run["status"] == "done" for run in runs)}
    done |= _closed(milestone_issues)
    pending = {_identity(row) for row in rows} - done
    return [_with_state(row, runs_by_issue.get(row["issue"], []), done, pending) for row in rows]


def progress(programme: list[dict]) -> dict:
    """Les issues terminées sur les issues du programme."""
    return {"done": sum(row["state"] == "done" for row in programme), "total": len(programme)}


def drafts_of(state: dict) -> list[dict]:
    """Les drafts qu'un run de shaping a rendus (dans son contexte, dès que product a fini)."""
    return list((state.get("context") or {}).get("drafts") or [])


# --- les lignes -----------------------------------------------------------------------------------------------------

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
    """Ce par quoi une autre ligne la désigne comme bloquant : son numéro, sinon la clé de son draft."""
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
