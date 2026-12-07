"""Une base de démonstration pour regarder le dashboard : les quatre workflows, une mission, une escalade, des coûts.

    python3 -m runwright.dashboard.demo /tmp/runwright-demo.db   # remplit la base
    python3 -m runwright.dashboard.server /tmp/runwright-demo.db
"""

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

from runwright.adapters.sqlite_store import SqliteStore

OPUS, SONNET = "claude-opus-4-7", "claude-sonnet-4-6"


def seed(db_path):
    """Remplit la base de démonstration (la crée si besoin) ; chaque appel ajoute un jeu complet."""
    SqliteStore(db_path).close()  # le schéma et ses migrations sont ceux de la vraie base
    with sqlite3.connect(db_path) as connection:
        clock = _Clock()
        _agents(connection, clock)
        _shape_runs(connection, clock)
        _build_runs(connection, clock)
        _quick_run(connection, clock)
        _live_shaping(connection, clock)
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
    _run(connection, clock, "shape-1", "shape", "shaping", "shop", None, "Add a wishlist to the shop", "done", "publish", 190, [
        ("node_started", "frame", {}, 190), ("worker_report", "frame", {"result": "done", "summary": "Feature drafted: wishlist, 2 criteria."}, 185),
        ("node_result", "frame", {"result": "done"}, 185), ("node_started", "advice", {}, 184),
        ("worker_report", "advice", {"result": "agreed", "summary": "Size M, one technical point: storage of the list."}, 180),
        ("node_result", "advice", {"result": "agreed"}, 180), ("node_started", "ready", {}, 179),
        ("gate", "ready", {"gate": "ready", "policy": "ask"}, 179), ("node_result", "ready", {"result": "approve"}, 170),
        ("node_started", "publish", {}, 169), ("action_done", "publish", {"key": "shape-1:publish:1", "result": "ok", "data": {"published": {"wishlist": 41}}}, 169),
        ("node_result", "publish", {"result": "ok"}, 169), ("run_finished", "publish", {"status": "done"}, 169)],
        [("product", OPUS, 21000, 4200, 0.62), ("architect", OPUS, 15000, 2900, 0.41)])
    _run(connection, clock, "frame-1", "frame", "shaping", "shop", None, "Payments capability", "waiting", "ready", 25, [
        ("node_started", "split", {}, 25), ("worker_report", "split", {"result": "done", "summary": "Five features in two slices each."}, 18),
        ("node_result", "split", {"result": "done"}, 18), ("node_started", "slice", {}, 17),
        ("worker_report", "slice", {"result": "agreed", "summary": "Consensus on the cut; ADR on the provider."}, 9),
        ("node_result", "slice", {"result": "agreed"}, 9), ("node_started", "ready", {}, 8),
        ("gate", "ready", {"gate": "ready", "policy": "ask"}, 8)],
        [("product", OPUS, 33000, 7100, 1.05), ("architect", OPUS, 28000, 6000, 0.88)])


def _build_runs(connection, clock):
    _run(connection, clock, "build-1", "build", "building", "shop", 41, None, "done", "cleanup", 140, [
        ("node_started", "worktree", {}, 140), ("node_result", "worktree", {"result": "ok"}, 139),
        ("node_started", "plan", {}, 139), ("worker_report", "plan", {"result": "done", "summary": "Plan: 3 tasks, wishlist table and endpoint."}, 130),
        ("node_result", "plan", {"result": "done"}, 130), ("node_started", "plan_gate", {}, 129), ("gate", "plan_gate", {"gate": "plan", "policy": "skip"}, 129),
        ("node_result", "plan_gate", {"result": "approve"}, 125),
        ("node_started", "code", {}, 125), ("worker_report", "code", {"result": "done", "summary": "3 commits, tests green."}, 100),
        ("node_result", "code", {"result": "done"}, 100), ("node_started", "proof", {}, 99), ("node_result", "proof", {"result": "ok"}, 97),
        ("node_started", "publish", {}, 97), ("node_result", "publish", {"result": "ok"}, 97),
        ("node_started", "review", {}, 96), ("worker_report", "review", {"result": "rejected", "summary": "Missing a test on the empty list."}, 90),
        ("node_result", "review", {"result": "rejected"}, 90), ("node_started", "code", {}, 89),
        ("worker_report", "code", {"result": "done", "summary": "Test added."}, 80), ("node_result", "code", {"result": "done"}, 80),
        ("node_started", "proof", {}, 79), ("node_result", "proof", {"result": "ok"}, 78), ("node_started", "review", {}, 77),
        ("worker_report", "review", {"result": "approved", "summary": "Approved."}, 70), ("node_result", "review", {"result": "approved"}, 70),
        ("node_started", "wait_ci", {}, 69), ("node_result", "wait_ci", {"result": "ok"}, 69),
        ("node_started", "merge", {}, 69), ("node_result", "merge", {"result": "ok"}, 68),
        ("node_started", "cleanup", {}, 68), ("node_result", "cleanup", {"result": "ok"}, 67), ("run_finished", "cleanup", {"status": "done"}, 67)],
        [("architect", OPUS, 40000, 5200, 0.9), ("developer", SONNET, 120000, 18000, 1.3), ("developer", SONNET, 40000, 6000, 0.45),
         ("reviewer", OPUS, 30000, 2500, 0.5), ("reviewer", OPUS, 28000, 1500, 0.4)], owner="captain:shop:v1.2", mission="v1.2")
    tried = {"retries": 2, "last_failure": "test_cart_total: expected 12.50, got 12.5"}
    _run(connection, clock, "build-2", "build", "building", "shop", 44, None, "escalated", "proof", 40, [
        ("node_started", "worktree", {}, 40), ("node_result", "worktree", {"result": "ok"}, 39), ("node_started", "code", {}, 39),
        ("worker_report", "code", {"result": "done", "summary": "Discount codes, 4 commits."}, 20), ("node_result", "code", {"result": "done"}, 20),
        ("node_started", "proof", {}, 19), ("node_result", "proof", {"result": "red"}, 17), ("node_started", "code", {}, 16),
        ("worker_report", "code", {"result": "done", "summary": "Fixed the rounding."}, 10), ("node_result", "code", {"result": "done"}, 10),
        ("node_started", "proof", {}, 9), ("node_result", "proof", {"result": "red"}, 7),
        ("escalation", "proof", {"item": "shop#44", "run": "build-2", "node": "proof", "cause": "proof.loop", "to": "captain:shop:v1.2",
                                 "context": "The proof stays red after two developer rounds.", "tried": tried,
                                 "recommendation": "Send back to the architect: the rounding rule is not in the plan."}, 7)],
        [("developer", SONNET, 150000, 22000, 1.7), ("developer", SONNET, 60000, 9000, 0.7)], owner="captain:shop:v1.2", mission="v1.2")


def _quick_run(connection, clock):
    _run(connection, clock, "quick-1", "quick", "building", "blog", 12, None, "running", "code", 6, [
        ("node_started", "worktree", {}, 6), ("node_result", "worktree", {"result": "ok"}, 5), ("node_started", "code", {}, 5),
        ("worker_started", "code", {"role": "developer"}, 5)], [("developer", SONNET, 20000, 3000, 0.22)])


def _live_shaping(connection, clock):
    """Un shaping vivant dans le second projet : les deux familles se voient dans les couloirs."""
    _run(connection, clock, "frame-2", "frame", "shaping", "blog", None, "Newsletter capability", "running", "split", 4, [
        ("node_started", "split", {}, 4), ("worker_started", "split", {"role": "product"}, 3)],
        [("product", OPUS, 9000, 1500, 0.2)])


def _mission(connection, clock):
    orders = {"issues": [44, 45, 46], "budget_usd": 25,
              "charter": ["launch two issues at the same time", "touch the payment provider's configuration"]}
    report = "Two of three features in flight; #44 blocked on the rounding rule, waiting for the architect's answer."
    connection.execute("INSERT OR REPLACE INTO missions(id, project, milestone, captain, status, orders_json, budget_usd, "
                       "spent_usd, report, started_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       ("v1.2", "shop", "v1.2", "captain:shop:v1.2", "active", json.dumps(orders), 25.0, 4.8, report, clock.at(300), clock.at(3)))
    _event(connection, "build-2", clock.at(30), "decided_alone", "code",
           {"remedy": "answer", "instruction": "Round to 2 decimals, half up.", "decision": "Round to 2 decimals, half up.",
            "why": "The product owner left it open; cheapest option."})


def _run(connection, clock, run_id, workflow, family, project, issue, request, status, node, started, events, costs, owner="first-mate", mission=None,
         title=None):
    # la forme exacte de `RunState` (engine.py), telle que le moteur la sérialise
    history = [{"node": e[1], "result": e[2]["result"], "at": 0} for e in events if e[0] == "node_result"]
    state = {"id": run_id, "workflow": workflow, "family": family, "project": project, "issue": issue, "request": request,
             "mission": mission, "owner": owner, "mode": "assisted", "node": node, "status": status, "passes": {},
             "context": {}, "waiting": None, "history": history}
    connection.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (run_id, workflow, family, project, issue, request, mission, owner, "assisted", node, status, json.dumps(state),
                        None, None, clock.at(started), clock.at(min(e[3] for e in events)), title))
    for kind, event_node, data, ago in events:
        _event(connection, run_id, clock.at(ago), kind, event_node, data)
    for role, model, tokens_in, tokens_out, usd in costs:
        at = clock.at(started - 1)
        connection.execute("""INSERT INTO costs(source, run_id, node, role, model, day, tokens_in, tokens_out, cache_read,
                              cache_write, usd, responses, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (f"demo:{run_id}:{role}", run_id, role, role, model, at[:10], tokens_in, tokens_out,
                            tokens_in * 20, tokens_in * 2, usd, max(1, tokens_out // 2000), at))


def _event(connection, run_id, at, kind, node, data):
    connection.execute("INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?,?,?,?,?)",
                       (run_id, at, kind, node, json.dumps(data)))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 -m runwright.dashboard.demo <db>")
    seed(sys.argv[1])
