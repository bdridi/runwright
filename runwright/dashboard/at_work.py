"""Qui tient un run vivant : l'agent d'un rôle, un script, ou celui qui doit décider (ADR 0003, décision 4 ; ADR 0004).

Rien n'est enregistré pour cela : tout se déduit de l'état du run, de sa dernière escalade et du dessin de son workflow
(`flow.py`). La connexion est celle du serveur (lecture seule, lignes nommées).
"""

import functools
import json
import sqlite3

from runwright.dashboard.flow import flow_of

PLAYING = ("running", "waiting")


def with_workers(connection: sqlite3.Connection, runs: list[dict]) -> list[dict]:
    """Chaque run avec son `worker`, sans le `state_json` qu'il apportait pour cela."""
    flows = functools.cache(_loadable_flow)  # pour cet appel seulement : un workflow peut changer sur le disque
    return [_with_worker(connection, run, flows) for run in runs]


def worker_of(run: dict, state: dict, escalation: dict | None, flow: dict | None) -> dict | None:
    """Qui tient `run` : celui qui doit décider, le rôle consulté, sinon ce que joue son nœud ; None quand rien ne le dit
    (run fini, gate en cours, workflow introuvable)."""
    if run["status"] == "escalated":
        return {"kind": "decision", "holder": holder_of(run, escalation), "cause": (escalation or {}).get("cause")}
    if run["status"] not in PLAYING:
        return None
    if consult := _consult_of(state):
        return {"kind": "agent", "role": consult["role"]}
    return _player_of(flow, run["node"])


def holder_of(run: dict, escalation: dict | None) -> str:
    """Qui doit décider (ADR 0004) : le director pour une gate, sinon le destinataire de l'escalade, à défaut le
    propriétaire du run."""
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
    """La cause et le destinataire (`to`) de la dernière escalade du run."""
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
    """Le dessin du workflow ; None quand il ne se lit pas : la config cassée d'un projet ne vide pas la page."""
    try:
        return flow_of(workflow, project)
    except Exception:
        return None
