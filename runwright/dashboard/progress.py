"""How far a live run has gone: the distinct nodes it finished out of the nodes of its workflow."""

from runwright.dashboard.flow import flow_of


def with_progress(connection, runs: list[dict]) -> list[dict]:
    """Each run with `progress`, from 0 to 1; None when its workflow cannot be read."""
    return [{**run, "progress": _progress(connection, run)} for run in runs]


def _progress(connection, run: dict) -> float | None:
    nodes = _nodes_of(run)
    return len(nodes & _finished(connection, run["id"])) / len(nodes) if nodes else None


def _nodes_of(run: dict) -> set[str]:
    """An unreadable config or workflow does not deprive the page of the rest."""
    try:
        flow = flow_of(run["workflow"], run["project"])
    except Exception:
        return set()
    return {node["name"] for node in flow["nodes"]} if flow else set()


def _finished(connection, run_id: str) -> set[str]:
    rows = connection.execute("SELECT DISTINCT node FROM events WHERE run_id = ? AND kind = 'node_result'", (run_id,))
    return {row[0] for row in rows}
