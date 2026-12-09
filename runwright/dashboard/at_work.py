"""Who holds a live run: the agent of a role, a script, or the one who must decide (ADR 0003, decision 4; ADR 0004).

Nothing is recorded for that: everything is deduced from the run's state, its last escalation and the drawing of its
workflow (`flow.py`). The connection is the server's (read-only, named rows).
"""

import functools
import json
import sqlite3

from runwright.dashboard.flow import flow_of

PLAYING = ("running", "waiting")


def with_workers(connection: sqlite3.Connection, runs: list[dict]) -> list[dict]:
    """Each run with its `worker`, without the `state_json` it brought for that."""
    flows = functools.cache(_loadable_flow)  # for this call only: a workflow may change on disk
    return [_with_worker(connection, run, flows) for run in runs]


def worker_of(run: dict, state: dict, escalation: dict | None, flow: dict | None) -> dict | None:
    """Who holds `run`: the one who must decide, the consulted role, else what its node plays; None when nothing says
    (finished run, gate in progress, workflow not found)."""
    if run["status"] == "escalated":
        return {"kind": "decision", "holder": holder_of(run, escalation), "cause": (escalation or {}).get("cause")}
    if run["status"] not in PLAYING:
        return None
    if consult := _consult_of(state):
        return {"kind": "agent", "role": consult["role"]}
    return _player_of(flow, run["node"])


def holder_of(run: dict, escalation: dict | None) -> str:
    """Who must decide (ADR 0004): the director for a gate, else the recipient of the escalation, failing that the run's
    owner."""
    escalation = escalation or {}
    if str(escalation.get("cause")).startswith("gate."):
        return "director"
    addressee = str(escalation.get("to") or run.get("owner") or "")
    if addressee.startswith("captain:"):
        return "captain"
    return "director" if addressee == "director" else "first-mate"


def _with_worker(connection: sqlite3.Connection, run: dict, flows) -> dict:
    row = {key: value for key, value in run.items() if key != "state_json"}
    if row["status"] == "escalated":
        return {**row, "worker": worker_of(row, {}, _last_escalation(connection, row["id"]), None)}
    if row["status"] not in PLAYING:
        return {**row, "worker": None}
    state = _json_of(run["state_json"])
    flow = None if _consult_of(state) else flows(row["workflow"], row["project"])
    return {**row, "worker": worker_of(row, state, None, flow)}


def _last_escalation(connection: sqlite3.Connection, run_id: str) -> dict | None:
    """The cause and the recipient (`to`) of the run's last escalation."""
    found = connection.execute("SELECT data_json FROM events WHERE run_id = ? AND kind = 'escalation' "
                               "ORDER BY id DESC LIMIT 1", (run_id,)).fetchone()
    if found is None:
        return None
    data = _json_of(found[0])
    return {"cause": data.get("body", data).get("cause"), "to": data.get("to")}


def _player_of(flow: dict | None, name: str) -> dict | None:
    node = next((node for node in (flow or {}).get("nodes", []) if node["name"] == name), None)
    if node and node["kind"] == "role":
        return {"kind": "agent", "role": node["target"]}
    if node and node["kind"] == "action":
        return {"kind": "script", "node": name}
    return None


def _consult_of(state: dict) -> dict | None:
    return (state.get("waiting") or {}).get("consult")


def _json_of(text: str | None) -> dict:
    try:
        return json.loads(text or "{}")
    except ValueError:
        return {}


def _loadable_flow(workflow: str, project: str | None) -> dict | None:
    """The drawing of the workflow; None when it cannot be read: a project's broken config does not empty the page."""
    try:
        return flow_of(workflow, project)
    except Exception:
        return None
