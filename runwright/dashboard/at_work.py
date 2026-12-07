"""Qui tient un run vivant : l'agent d'un rôle, ou un script (ADR 0003, décision 4).

Rien n'est enregistré pour cela : tout se déduit de l'état du run et du dessin de son workflow (`flow.py`). La connexion
est celle du serveur (lecture seule, lignes nommées).
"""

import functools
import json
import sqlite3

from runwright.dashboard.flow import flow_of

PLAYING = ("running", "waiting")


def with_workers(connection: sqlite3.Connection, runs: list[dict]) -> list[dict]:
    """Chaque run avec son `worker`, sans le `state_json` qu'il apportait pour cela."""
    flows = functools.cache(_loadable_flow)  # pour cet appel seulement : un workflow peut changer sur le disque
    return [_with_worker(run, flows) for run in runs]


def worker_of(run: dict, state: dict, flow: dict | None) -> dict | None:
    """Qui tient `run` : le rôle consulté, sinon ce que joue son nœud ; None quand rien ne le dit (run fini, gate,
    workflow introuvable)."""
    if run["status"] not in PLAYING:
        return None
    if consult := _consult_of(state):
        return {"kind": "agent", "role": consult["role"]}
    return _player_of(flow, run["node"])


def _with_worker(run: dict, flows) -> dict:
    row = {key: value for key, value in run.items() if key != "state_json"}
    if row["status"] not in PLAYING:
        return {**row, "worker": None}
    state = _state_of(run["state_json"])
    flow = None if _consult_of(state) else flows(row["workflow"], row["project"])
    return {**row, "worker": worker_of(row, state, flow)}


def _player_of(flow: dict | None, name: str) -> dict | None:
    node = next((node for node in (flow or {}).get("nodes", []) if node["name"] == name), None)
    if node and node["kind"] == "role":
        return {"kind": "agent", "role": node["target"]}
    if node and node["kind"] == "action":
        return {"kind": "script", "node": name}
    return None


def _consult_of(state: dict) -> dict | None:
    return (state.get("waiting") or {}).get("consult")


def _state_of(text: str | None) -> dict:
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
