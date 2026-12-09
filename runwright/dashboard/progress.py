"""Jusqu'où est allé un run vivant : les nœuds distincts qu'il a finis sur les nœuds de son workflow."""

from runwright.dashboard.flow import flow_of


def with_progress(connection, runs: list[dict]) -> list[dict]:
    """Chaque run avec `progress`, de 0 à 1 ; None quand son workflow ne se lit pas."""
    return [{**run, "progress": _progress(connection, run)} for run in runs]


def _progress(connection, run: dict) -> float | None:
    nodes = _nodes_of(run)
    return len(nodes & _finished(connection, run["id"])) / len(nodes) if nodes else None


def _nodes_of(run: dict) -> set[str]:
    """Une config ou un workflow illisible ne prive pas la page du reste."""
    try:
        flow = flow_of(run["workflow"], run["project"])
    except Exception:
        return set()
    return {node["name"] for node in flow["nodes"]} if flow else set()


def _finished(connection, run_id: str) -> set[str]:
    rows = connection.execute("SELECT DISTINCT node FROM events WHERE run_id = ? AND kind = 'node_result'", (run_id,))
    return {row[0] for row in rows}
