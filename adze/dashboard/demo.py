"""Une base de démonstration pour regarder le dashboard : les quatre workflows, une mission, une escalade, des coûts.

    python3 -m adze.dashboard.demo /tmp/adze-demo.db   # remplit la base
    python3 -m adze.dashboard.server /tmp/adze-demo.db
"""

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
    mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT, pid INTEGER, terminal TEXT,
    started_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at TEXT, kind TEXT, node TEXT, data_json TEXT);
CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, run_id TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS missions(id TEXT PRIMARY KEY, project TEXT, milestone TEXT, captain TEXT, status TEXT, orders_json TEXT,
    budget_usd REAL, spent_usd REAL, report TEXT, started_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS costs(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, node TEXT, role TEXT, model TEXT,
    tokens_in INTEGER, tokens_out INTEGER, usd REAL, at TEXT);
CREATE TABLE IF NOT EXISTS agents(name TEXT PRIMARY KEY, terminal TEXT, status TEXT, model TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS schema_version(version INTEGER);
"""

OPUS, SONNET = "claude-opus-4-7", "claude-sonnet-4-6"


def seed(db_path):
    """Remplit la base de démonstration (la crée si besoin) ; chaque appel ajoute un jeu complet."""
    with sqlite3.connect(db_path) as connection:
        connection.executescript(SCHEMA)
        clock = _Clock()
        _agents(connection, clock)
        _shape_runs(connection, clock)
        _build_runs(connection, clock)
        _quick_run(connection, clock)
        _mission(connection, clock)
    connection.close()


class _Clock:
    """Une horloge qui recule depuis maintenant : `at(minutes)` rend l'instant « il y a N minutes »."""

    def __init__(self):
        self.now = datetime.now(timezone.utc)

    def at(self, minutes_ago):
        return (self.now - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")


def _agents(connection, clock):
    rows = [("first-mate", "term-1", "running", OPUS), ("captain:shop:v1.2", "term-2", "running", OPUS),
            ("captain:blog:v0.4", "term-3", "stopped", OPUS), ("monitor", "term-4", "running", None)]
    connection.executemany("INSERT OR REPLACE INTO agents VALUES (?,?,?,?,?)", [(*row, clock.at(1)) for row in rows])


def _shape_runs(connection, clock):
    _run(connection, clock, "shape-1", "shape", "shaping", "shop", None, "Add a wishlist to the shop", "done", "done", 190, [
        ("node_started", "product", {}, 190), ("worker_report", "product", {"result": "done", "summary": "Feature drafted: wishlist, 2 criteria."}, 185),
        ("node_result", "product", {"result": "done"}, 185), ("node_started", "architect_advice", {}, 184),
        ("worker_report", "architect_advice", {"result": "done", "summary": "Size M, one technical point: storage of the list."}, 180),
        ("node_result", "architect_advice", {"result": "done"}, 180), ("node_started", "ready", {}, 179),
        ("gate", "ready", {"gate": "ready", "mode": "assisted", "decision": "approve"}, 170), ("node_result", "ready", {"result": "approve"}, 170),
        ("node_started", "publish_issues", {}, 169), ("action_done", "publish_issues", {"issues": [41]}, 169), ("node_result", "publish_issues", {"result": "ok"}, 169)],
        [("product", OPUS, 21000, 4200, 0.62), ("architect", OPUS, 15000, 2900, 0.41)])
    _run(connection, clock, "frame-1", "frame", "shaping", "shop", None, "Payments capability", "waiting", "ready", 25, [
        ("node_started", "product", {}, 25), ("worker_report", "product", {"result": "done", "summary": "Five features in two slices each."}, 18),
        ("node_result", "product", {"result": "done"}, 18), ("node_started", "consensus", {}, 17),
        ("worker_report", "consensus", {"result": "agreed", "summary": "Consensus on the cut; ADR on the provider."}, 9),
        ("node_result", "consensus", {"result": "agreed"}, 9), ("node_started", "ready", {}, 8)],
        [("product", OPUS, 33000, 7100, 1.05), ("architect", OPUS, 28000, 6000, 0.88)])


def _build_runs(connection, clock):
    _run(connection, clock, "build-1", "build", "building", "shop", 41, None, "done", "done", 140, [
        ("node_started", "worktree", {}, 140), ("node_result", "worktree", {"result": "ok"}, 139),
        ("node_started", "plan", {}, 139), ("worker_report", "plan", {"result": "done", "summary": "Plan: 3 tasks, wishlist table and endpoint."}, 130),
        ("node_result", "plan", {"result": "done"}, 130), ("node_started", "plan_gate", {}, 129), ("node_result", "plan_gate", {"result": "approve"}, 125),
        ("node_started", "code", {}, 125), ("worker_report", "code", {"result": "done", "summary": "3 commits, tests green."}, 100),
        ("node_result", "code", {"result": "done"}, 100), ("node_started", "proof", {}, 99), ("node_result", "proof", {"result": "ok"}, 97),
        ("node_started", "review", {}, 96), ("worker_report", "review", {"result": "revise", "summary": "Missing a test on the empty list."}, 90),
        ("node_result", "review", {"result": "revise"}, 90), ("node_started", "code", {}, 89),
        ("worker_report", "code", {"result": "done", "summary": "Test added."}, 80), ("node_result", "code", {"result": "done"}, 80),
        ("node_started", "proof", {}, 79), ("node_result", "proof", {"result": "ok"}, 78), ("node_started", "review", {}, 77),
        ("worker_report", "review", {"result": "approved", "summary": "Approved."}, 70), ("node_result", "review", {"result": "approved"}, 70),
        ("node_started", "merge", {}, 69), ("node_result", "merge", {"result": "ok"}, 68), ("run_finished", None, {"status": "done"}, 67)],
        [("architect", OPUS, 40000, 5200, 0.9), ("developer", SONNET, 120000, 18000, 1.3), ("developer", SONNET, 40000, 6000, 0.45),
         ("reviewer", OPUS, 30000, 2500, 0.5), ("reviewer", OPUS, 28000, 1500, 0.4)], owner="captain:shop:v1.2", mission="v1.2")
    tried = {"retries": 2, "last_failure": "test_cart_total: expected 12.50, got 12.5"}
    _run(connection, clock, "build-2", "build", "building", "shop", 44, None, "escalated", "proof", 40, [
        ("node_started", "worktree", {}, 40), ("node_result", "worktree", {"result": "ok"}, 39), ("node_started", "code", {}, 39),
        ("worker_report", "code", {"result": "done", "summary": "Discount codes, 4 commits."}, 20), ("node_result", "code", {"result": "done"}, 20),
        ("node_started", "proof", {}, 19), ("node_result", "proof", {"result": "red"}, 17), ("node_started", "code", {}, 16),
        ("worker_report", "code", {"result": "done", "summary": "Fixed the rounding."}, 10), ("node_result", "code", {"result": "done"}, 10),
        ("node_started", "proof", {}, 9), ("node_result", "proof", {"result": "red"}, 7),
        ("escalation", "proof", {"item": "#44", "run": "build-2", "node": "proof", "cause": "proof.loop",
                                 "context": "The proof stays red after two developer rounds.", "tried": tried,
                                 "recommendation": "Send back to the architect: the rounding rule is not in the plan."}, 7)],
        [("developer", SONNET, 150000, 22000, 1.7), ("developer", SONNET, 60000, 9000, 0.7)], owner="captain:shop:v1.2", mission="v1.2")


def _quick_run(connection, clock):
    _run(connection, clock, "quick-1", "quick", "building", "blog", 12, None, "running", "code", 6, [
        ("node_started", "worktree", {}, 6), ("node_result", "worktree", {"result": "ok"}, 5), ("node_started", "code", {}, 5),
        ("worker_started", "code", {"role": "developer"}, 5)], [("developer", SONNET, 20000, 3000, 0.22)])


def _mission(connection, clock):
    orders = {"issues": [44, 45, 46], "budget_usd": 25, "charter": "default"}
    report = "Two of three features in flight; #44 blocked on the rounding rule, waiting for the architect's answer."
    connection.execute("INSERT OR REPLACE INTO missions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       ("v1.2", "shop", "v1.2", "captain:shop:v1.2", "active", json.dumps(orders), 25.0, 4.8, report, clock.at(300), clock.at(3)))
    _event(connection, "build-2", clock.at(30), "decided_alone", "code",
           {"remedy": "answer", "decision": "Round to 2 decimals, half up.", "why": "The product owner left it open; cheapest option."})


def _run(connection, clock, run_id, workflow, family, project, issue, request, status, node, started, events, costs, owner="first-mate", mission=None):
    state = {"id": run_id, "workflow": workflow, "node": node, "status": status, "history": [e[1] for e in events if e[0] == "node_started"]}
    connection.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (run_id, workflow, family, project, issue, request, mission, owner, "assisted", node, status, json.dumps(state),
                        None, None, clock.at(started), clock.at(min(e[3] for e in events))))
    for kind, event_node, data, ago in events:
        _event(connection, run_id, clock.at(ago), kind, event_node, data)
    for role, model, tokens_in, tokens_out, usd in costs:
        connection.execute("INSERT INTO costs(run_id, node, role, model, tokens_in, tokens_out, usd, at) VALUES (?,?,?,?,?,?,?,?)",
                           (run_id, role, role, model, tokens_in, tokens_out, usd, clock.at(started - 1)))


def _event(connection, run_id, at, kind, node, data):
    connection.execute("INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?,?,?,?,?)",
                       (run_id, at, kind, node, json.dumps(data)))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 -m adze.dashboard.demo <db>")
    seed(sys.argv[1])
