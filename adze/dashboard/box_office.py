"""Le Box Office : où part l'argent, pour décider quoi alléger. Les runs d'un côté, le pilotage de l'autre.

Le module ne lit rien : il compte les lignes de coût (`costs`) et les runs que le serveur lui passe. Rien n'est deviné :
un run sans coût ou une ligne sans prix sont comptés dans la couverture, pas dans les dollars. Un run n'entre dans les
statistiques par run (médiane, distribution) que fini et chiffré.
"""

from datetime import date, timedelta
from statistics import mean, median

FINISHED = ("done", "parked", "failed")
BUCKETS = (1, 2, 3, 5, 8)  # les bornes en dollars de la distribution des runs finis
DAYS = 30
TOP = 10


def runs_report(runs: list[dict], rows: list[dict], today: str) -> dict:
    """Ce que coûtent les runs : couverture, totaux, par workflow, distribution, rôle, modèle, shaping, jour, top."""
    by_run = _usd_by_run(rows)
    finished = [run for run in runs if run["status"] in FINISHED and by_run.get(run["id"]) is not None]
    return {
        "coverage": {"runs": len(runs), "costed": sum(1 for usd in by_run.values() if usd is not None),
                     "unpriced_rows": sum(1 for row in rows if row["usd"] is None)},
        "totals": _totals(rows),
        "by_workflow": _by_workflow(runs, finished, by_run),
        "distribution": _distribution([by_run[run["id"]] for run in finished]),
        "by_role": _by_key(rows, "role"),
        "by_model": _by_key(rows, "model"),
        "shaping": _shaping(finished, by_run),
        "by_day": _by_day(rows, today),
        "top": _top(runs, by_run),
    }


def piloting_report(rows: list[dict], runs_usd: float, today: str) -> dict:
    """Ce que coûte l'orchestration (first-mate, captains) : total, part du tout, par agent, par jour."""
    usd = _sum(row["usd"] for row in rows)
    return {"usd": usd, "share": usd / (usd + runs_usd) if usd + runs_usd else 0.0, "totals": _totals(rows),
            "by_agent": _by_key(rows, "agent"), "by_day": _by_day(rows, today)}


# ---------- les morceaux ----------

def _usd_by_run(rows: list[dict]) -> dict:
    """Le coût connu de chaque run ; None pour un run dont aucune ligne n'a de prix."""
    found: dict = {}
    for row in rows:
        if row["usd"] is not None:
            found[row["run_id"]] = (found.get(row["run_id"]) or 0.0) + row["usd"]
        else:
            found.setdefault(row["run_id"], None)
    return found


def _totals(rows: list[dict]) -> dict:
    keys = ("tokens_in", "tokens_out", "cache_read", "cache_write", "responses")
    return {"usd": _sum(row["usd"] for row in rows), **{key: sum(row[key] or 0 for row in rows) for key in keys}}


def _by_workflow(runs: list[dict], finished: list[dict], by_run: dict) -> list[dict]:
    names = sorted({run["workflow"] for run in runs})
    found = [_workflow_line(name, runs, finished, by_run) for name in names]
    return sorted(found, key=lambda line: line["usd"], reverse=True)


def _workflow_line(name: str, runs: list[dict], finished: list[dict], by_run: dict) -> dict:
    spent = [by_run[run["id"]] for run in finished if run["workflow"] == name]
    return {"name": name, "runs": sum(1 for run in runs if run["workflow"] == name),
            "live": sum(1 for run in runs if run["workflow"] == name and run["status"] not in FINISHED),
            "finished": len(spent), "usd": _sum(by_run.get(run["id"]) for run in runs if run["workflow"] == name),
            "median": median(spent) if spent else None, "mean": mean(spent) if spent else None,
            "max": max(spent) if spent else None}


def _distribution(spent: list[float]) -> list[dict]:
    bounds = [0, *BUCKETS, None]
    return [{"label": _bucket_label(low, high),
             "count": sum(1 for usd in spent if usd >= low and (high is None or usd < high))}
            for low, high in zip(bounds, bounds[1:])]


def _bucket_label(low, high) -> str:
    if low == 0:
        return f"< ${high}"
    return f"≥ ${low}" if high is None else f"${low}–{high}"


def _by_key(rows: list[dict], key: str) -> list[dict]:
    groups: dict = {}
    for row in rows:
        groups.setdefault(row[key] or "—", []).append(row)
    lines = [{"name": name, **_totals(group)} for name, group in groups.items()]
    for line in lines:
        line["per_response"] = line["usd"] / line["responses"] if line["responses"] else None
    return sorted(lines, key=lambda line: line["usd"], reverse=True)


def _shaping(finished: list[dict], by_run: dict) -> list[dict]:
    """Le shaping interactif (la session du director) face à l'autopilot et à l'assisted : coût médian d'un run."""
    modes: dict = {}
    for run in finished:
        if run["workflow"] in ("shape", "frame"):
            modes.setdefault(run["mode"], []).append(by_run[run["id"]])
    return [{"name": mode, "runs": len(spent), "median": median(spent)} for mode, spent in sorted(modes.items())]


def _by_day(rows: list[dict], today: str) -> list[dict]:
    last = date.fromisoformat(today)
    days = [(last - timedelta(days=back)).isoformat() for back in range(DAYS - 1, -1, -1)]
    spent = {day: 0.0 for day in days}
    for row in rows:
        if row["day"] in spent and row["usd"] is not None:
            spent[row["day"]] += row["usd"]
    return [{"day": day, "usd": spent[day]} for day in days]


def _top(runs: list[dict], by_run: dict) -> list[dict]:
    costed = [{**run, "usd": by_run[run["id"]]} for run in runs if by_run.get(run["id"]) is not None]
    return sorted(costed, key=lambda run: run["usd"], reverse=True)[:TOP]


def _sum(values) -> float:
    return sum(value for value in values if value is not None)
