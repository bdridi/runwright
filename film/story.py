"""The story of the site's video on a copy of the busy machine: an issue becomes ready, its build runs to the merge.

    PYTHONPATH=<repo> python3 story.py <db> seed --port N     fill the database and serve it
    PYTHONPATH=<repo> python3 story.py <db> stage <0..6>      move the story to a stage
"""
import json, sqlite3, sys
from pathlib import Path
from tests.fixtures import studio_states as states

RUN, REPO, ISSUE, TITLE, PROJECT = "build-58-4c1e", "shop-web", 58, "Gift cards", states.SHOP
unit = lambda node, at: f"{RUN}:{node}:{at}:{REPO}"
# (stage that plays it, minute of the run, kind, node, data)
EVENTS = [
    (2, 0, "run_started", None, {}),
    (2, 0, "node_started", "home_worktree", {"passage": 1}), (2, 0, "node_result", "home_worktree", {"result": "ok"}),
    (2, 0, "node_started", "plan", {"passage": 1}), (2, 0, "worker_started", "plan", {"role": "architect"}),
    (3, 8, "worker_report", "plan", {"result": "done", "summary": "Plan written on #58: 5 tasks, one repo, C1 to C4 covered."}),
    (3, 8, "node_result", "plan", {"result": "done"}),
    (3, 8, "node_started", "plan_gate", {"passage": 1}), (3, 8, "gate", "plan_gate", {"gate": "plan", "policy": "skip"}),
    (3, 8, "node_result", "plan_gate", {"result": "approve"}),
    (3, 8, "node_started", "worktree", {"passage": 1}), (3, 9, "action_done", "worktree", {"key": unit("worktree", 1), "result": "ok"}),
    (3, 9, "node_result", "worktree", {"result": "ok"}),
    (3, 9, "node_started", "code", {"passage": 1}), (3, 9, "worker_started", "code", {"role": "developer", "repo": REPO}),
    (4, 21, "worker_report", "code", {"result": "done", "repo": REPO, "summary": "Gift card at checkout, 5 commits."}),
    (4, 21, "node_result", "code", {"result": "done"}),
    (4, 21, "node_started", "sync_base", {"passage": 1}), (4, 22, "action_done", "sync_base", {"key": unit("sync_base", 1), "result": "ok"}),
    (4, 22, "node_result", "sync_base", {"result": "ok"}),
    (4, 22, "node_started", "proof", {"passage": 1}),
    (4, 25, "action_done", "proof", {"key": unit("proof", 1), "result": "red", "data": {"failure": "test_partial_payment: expected 12.50, got 12.5"}}),
    (4, 25, "node_result", "proof", {"result": "red"}),
    (4, 25, "node_started", "code", {"passage": 2}), (4, 25, "worker_started", "code", {"role": "developer", "repo": REPO}),
    (5, 31, "worker_report", "code", {"result": "done", "repo": REPO, "summary": "Amounts keep two decimals."}),
    (5, 31, "node_result", "code", {"result": "done"}),
    (5, 31, "node_started", "sync_base", {"passage": 2}), (5, 32, "action_done", "sync_base", {"key": unit("sync_base", 2), "result": "ok"}),
    (5, 32, "node_result", "sync_base", {"result": "ok"}),
    (5, 32, "node_started", "proof", {"passage": 2}), (5, 35, "action_done", "proof", {"key": unit("proof", 2), "result": "ok"}),
    (5, 35, "node_result", "proof", {"result": "ok"}),
    (5, 35, "node_started", "publish", {"passage": 1}), (5, 35, "action_done", "publish", {"key": unit("publish", 1) + ":push", "result": "ok"}),
    (5, 36, "action_done", "publish", {"key": unit("publish", 1) + ":open_pull_request", "result": "ok"}),
    (5, 36, "node_result", "publish", {"result": "ok"}),
    (5, 36, "node_started", "review", {"passage": 1}), (5, 36, "worker_started", "review", {"role": "reviewer", "repo": REPO}),
    (6, 42, "worker_report", "review", {"result": "approved", "repo": REPO, "summary": "C1 to C4 are met, each by a test."}),
    (6, 42, "node_result", "review", {"result": "approved"}),
    (6, 42, "node_started", "wait_ci", {"passage": 1}), (6, 45, "action_done", "wait_ci", {"key": unit("wait_ci", 1), "result": "ok"}),
    (6, 45, "node_result", "wait_ci", {"result": "ok"}),
    (6, 45, "node_started", "choices", {"passage": 1}), (6, 45, "node_result", "choices", {"result": "ok"}),
    (6, 45, "node_started", "merge_gate", {"passage": 1}), (6, 45, "gate", "merge_gate", {"gate": "merge", "policy": "skip"}),
    (6, 45, "node_result", "merge_gate", {"result": "approve"}),
    (6, 45, "node_started", "merge", {"passage": 1}), (6, 46, "action_done", "merge", {"key": unit("merge", 1), "result": "ok"}),
    (6, 46, "node_result", "merge", {"result": "ok"}),
    (6, 46, "node_started", "cleanup", {"passage": 1}), (6, 46, "action_done", "cleanup", {"key": unit("cleanup", 1), "result": "ok"}),
    (6, 46, "node_result", "cleanup", {"result": "ok"}),
    (6, 46, "node_started", "home_cleanup", {"passage": 1}), (6, 47, "node_result", "home_cleanup", {"result": "ok"}),
    (6, 47, "run_finished", "home_cleanup", {"status": "done"})]
# stage -> (minutes since the start, node, status, passes, waiting unit, pr, costs)
STAGES = {2: (3, "plan", "running", {}, None, None, [("architect", states.OPUS, 0.20)]),
          3: (14, "code", "running", {"code": 1}, ("code", 1), None, [("architect", states.OPUS, 0.84), ("developer", states.SONNET, 0.35)]),
          4: (28, "code", "running", {"code": 2, "sync_base": 1, "proof": 1}, ("code", 2), None, [("architect", states.OPUS, 0.84), ("developer", states.SONNET, 1.42)]),
          5: (39, "review", "running", {"code": 2, "sync_base": 2, "proof": 2}, ("review", 1), 64, [("architect", states.OPUS, 0.84), ("developer", states.SONNET, 2.05), ("reviewer", states.OPUS, 0.19)]),
          6: (47, "home_cleanup", "done", {"code": 2, "sync_base": 2, "proof": 2}, None, 64, [("architect", states.OPUS, 0.84), ("developer", states.SONNET, 2.05), ("reviewer", states.OPUS, 0.65)])}


def stage(db_path, number):
    home, clock = Path(db_path).parent, states._Clock()
    waiting = json.loads((home / "waiting.json").read_text())
    waiting["waiting"] = [w for w in waiting["waiting"] if w["issue"] != ISSUE]
    if number == 1:
        waiting["waiting"].append({"project": PROJECT, "issue": ISSUE, "title": TITLE, "workflow": "build", "url": f"https://github.com/{PROJECT}/issues/{ISSUE}"})
    waiting["captured_at"] = clock.at(0)
    (home / "waiting.json").write_text(json.dumps(waiting))
    with sqlite3.connect(db_path) as connection:
        for table in ("events", "costs"):
            connection.execute(f"DELETE FROM {table} WHERE run_id = ?", (RUN,))
        connection.execute("DELETE FROM runs WHERE id = ?", (RUN,))
        if number >= 2:
            elapsed, node, status, passes, waits, pr, costs = STAGES[number]
            events = [(kind, at_node, data, elapsed - minute) for upto, minute, kind, at_node, data in EVENTS if upto <= number]
            repo = {"branch": "runwright/58-gift-cards", "project": PROJECT, "url": f"https://github.com/{PROJECT}"}
            if pr:
                repo.update(pr=pr, pr_url=f"https://github.com/{PROJECT}/pull/{pr}")
            state = {"passes": passes, "context": {"repos": {REPO: repo}, "in_play": [REPO], "focus": [REPO]}, "gates": {"plan": "skip", "merge": "skip"},
                     "waiting": {"units": [{"key": unit(*waits), "node": waits[0], "repo": {"name": REPO}, "result": None, "worker": "w-58"}]} if waits else None}
            states._run(connection, clock, RUN, "build", "building", PROJECT, ISSUE, TITLE, status, node, elapsed, events, costs, state=state)
    connection.close()


if __name__ == "__main__":
    db, what = sys.argv[1], sys.argv[2]
    if what == "seed":
        states.seed(db, "busy-machine")
        stage(db, 0)
        states.serve(db, int(sys.argv[sys.argv.index("--port") + 1]))
    else:
        stage(db, int(sys.argv[3]))
