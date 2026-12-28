"""How far a run has gone: the distinct nodes it finished out of the nodes of its workflow, and the state of each
step of its path, in the words of the run page (`ok`, `no`, `on`, `q`, `to`)."""

from runwright.dashboard.flow import flow_of

# a result the workflow does not route forward is read by its name (the same names as the page)
# the state of the step a run is at, by the status of the run; a finished run is read from its results alone
STOPPED_AT = {"running": "on", "waiting": "on", "escalated": "q", "parked": "q", "failed": "no"}
GOOD = {"ok", "done", "approved", "approve", "merged", "green", "ready", "skipped", "clean", "published"}


def with_progress(connection, runs: list[dict]) -> list[dict]:
    """Each run with `progress`, from 0 to 1, and its `steps`; both None when its workflow cannot be read."""
    flows = {}  # a workflow is read once for all the runs that play it
    return [{**run, **_progress(connection, run, flows)} for run in runs]


def _progress(connection, run: dict, flows: dict) -> dict:
    key = (run["workflow"], run["project"])
    if key not in flows:
        flows[key] = _flow_of(run)
    flow = flows[key]
    if not flow:
        return {"progress": None, "steps": None}
    last = _last_results(connection, run["id"])
    names = {node["name"] for node in flow["nodes"]}
    return {"progress": len(names & set(last)) / len(names), "steps": _steps(flow, run, last)}


def _flow_of(run: dict) -> dict | None:
    """An unreadable config or workflow does not deprive the page of the rest."""
    try:
        return flow_of(run["workflow"], run["project"])
    except Exception:
        return None


def _last_results(connection, run_id: str) -> dict[str, str | None]:
    """The last result of each node that returned one, in the order they were played."""
    rows = connection.execute("SELECT node, json_extract(data_json, '$.result') FROM events "
                              "WHERE run_id = ? AND kind = 'node_result' ORDER BY id", (run_id,))
    return {node: result for node, result in rows}


def _steps(flow: dict, run: dict, last: dict) -> list[dict] | None:
    """The steps of the nominal path, each `{node, state}`; a step off the path shows only once it was played. A step
    the run went past without playing is left out (the workflow drawn is today's, the run may be older): what stays
    not played is only what is still to come. None for an interactive run, which does not walk its workflow."""
    if run.get("mode") == "interactive":
        return None
    path = _nominal(flow)
    order = path + [node["name"] for node in flow["nodes"] if node["name"] not in path and node["name"] in last]
    steps = [{"node": name, "state": _state(flow, path, run, name, last)} for name in order]
    reached = max((at for at, step in enumerate(steps) if step["state"] != "to"), default=-1)
    ahead = len(steps) if run.get("status") == "done" else reached
    return [step for at, step in enumerate(steps) if step["state"] != "to" or at > ahead]


def _nominal(flow: dict) -> list[str]:
    by_name, path, name = {node["name"]: node for node in flow["nodes"]}, [], flow["start"]
    while name in by_name and name not in path:
        path.append(name)
        moves = by_name[name]["on"]
        name = moves[0]["next"] if moves else None
    return path


def _state(flow: dict, path: list[str], run: dict, name: str, last: dict) -> str:
    if name == run.get("node") and run.get("status") in STOPPED_AT:
        return STOPPED_AT[run["status"]]
    if name not in last:
        return "to"
    return "ok" if _is_good(flow, path, name, last[name]) else "no"


def _is_good(flow: dict, path: list[str], name: str, result: str | None) -> bool:
    """A result is good when it moves the run forward on its path."""
    moves = next((node["on"] for node in flow["nodes"] if node["name"] == name), [])
    target = next((move["next"] for move in moves if move["result"] == result), None)
    if target not in path or name not in path:
        return result in GOOD
    return path.index(target) > path.index(name)
