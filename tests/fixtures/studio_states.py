"""The fake-data states of the studio page: a busy machine and a quiet one, with what the caller's providers give.

    PYTHONPATH=plugins/runwright python3 tests/fixtures/studio_states.py /tmp/studio/busy.db busy-machine --port 7931
    PYTHONPATH=plugins/runwright python3 tests/fixtures/studio_states.py /tmp/studio/quiet.db quiet-machine --port 7932

It fills the database (its folder too: the quota, the queue, the doctor report), then serves it on the port given;
without `--port` it only fills. The page is on `/`.

`busy-machine`: 8 products, 8 live runs (6 running, 2 needing a decision), a run on one repo that went back twice
(`build-9-d210`), a run on three repos (`build-73-3ae2`), a mission under way (`Quiet hours`), 2 issues waiting.
`quiet-machine`: the same products, the finished runs only, nothing waiting.
`run-journey`: the runs of `bakery` the journey canvas is read on: a `build` on two repos (specs, web) live at its
`proof` (`build-42-11fe`), done, failed at its proof and waiting at its plan gate; a done `qualify`, a done `heal`
that found no bug and a `shape` from a request; and a `build` whose `review` came back rejected, playing its `code`
again (`build-42-bac1`); one that went back four times, live (`build-42-c0de`), waiting on a decision
(`build-42-a5c0`) and done (`build-42-f1a7`), whose `plan` and `code` asked seven questions.
"""

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from runwright import cli, commands, shipyard
from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import server

SONNET, OPUS = "claude-sonnet-4-6", "claude-opus-4-7"
PRODUCTS = {"northwind/billing-specs": "billing", "acme-labs/calsync": "calsync", "acme-labs/toolkit": "toolkit",
            "acme-labs/pantry": "pantry", "acme-labs/nudge-app": "nudge", "acme-labs/harbor-api": "harbor",
            "acme-labs/shop-web": "shop", "acme-labs/scores": "scores"}
BILLING, CALSYNC, TOOLKIT, PANTRY, NUDGE, HARBOR, SHOP, SCORES = PRODUCTS
LANES = {HARBOR: (1, "project", 1, "project"), CALSYNC: (3, "project", 2, "plugin"), SCORES: (2, "plugin", 1, "project")}
MISSION = f"{NUDGE}#40"
BAKERY = "acme-labs/bakery"
STATES = ("busy-machine", "quiet-machine", "run-journey")
WENT_BACK_FOUR_TIMES = ("build-42-c0de", "build-42-a5c0", "build-42-f1a7")


def seed(db_path, state):
    """Fill the database and the files beside it; `state` is one of `STATES`."""
    home = Path(db_path).parent
    home.mkdir(parents=True, exist_ok=True)
    Path(db_path).unlink(missing_ok=True)
    SqliteStore(db_path).close()
    busy = state == "busy-machine"
    with sqlite3.connect(db_path) as connection:
        clock = _Clock()
        if state == "run-journey":
            _journey_runs(connection, clock)
        else:
            _agents(connection, clock)
            _finished_runs(connection, clock)
            if busy:
                _live_runs(connection, clock)
            _mission(connection, clock, busy)
    connection.close()
    _files(home, clock, busy)


def providers(db_path):
    """What the caller of the dashboard gives it besides the database: the files beside it and the fake providers."""
    home = Path(db_path).parent
    return {"dock_path": home / "dock.json", "lanes": _lanes, "doctor_path": home / "doctor.json",
            "aliases": lambda: PRODUCTS, "charter": _charter, "waiting_path": home / "waiting.json",
            "shipyard": _shipyard(db_path)}


def serve(db_path, port):
    """Serve the state; the machine's workflows are the ones of the folder of the database, never the real machine's."""
    os.environ["RUNWRIGHT_HOME"] = str(Path(db_path).parent)
    server.serve(db_path, port, **providers(db_path))


def _shipyard(db_path):
    """The Shipyard as the CLI wires it; a write opens its own store, as each call answers in another thread."""
    def write(action):
        def call(body):
            store = SqliteStore(db_path)
            try:
                return action(store, body)
            except shipyard.Refused as error:
                raise server.Refused(str(error), error.runs) from error
            finally:
                store.close()
        return call

    return {"workflows": shipyard.workflows, "workflow": shipyard.workflow, "blocks": shipyard.blocks,
            "check": shipyard.check, "save": write(shipyard.save), "delete": write(shipyard.delete),
            "commands": lambda _project: commands.view(cli._parser())}


class _Clock:
    def __init__(self):
        self.now = datetime.now(timezone.utc)

    def at(self, minutes_ago):
        return (self.now - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")


# --- what the providers give ----------------------------------------------------------------------------------------

def _lanes():
    projects = {}
    for project in PRODUCTS:
        building, building_layer, shaping, shaping_layer = LANES.get(project, (2, "plugin", 2, "plugin"))
        projects[project] = {"mission": None, "building": {"lanes": building, "layer": building_layer},
                             "shaping": {"lanes": shaping, "layer": shaping_layer}}
    return {"machine": {"building": 10, "shaping": 10}, "machine_layer": {"building": "plugin", "shaping": "plugin"},
            "projects": projects, "findings": []}


def _charter(project, orders):
    return list((orders or {}).get("charter") or [])


def _files(home, clock, busy):
    waiting = [{"project": HARBOR, "issue": 10, "title": "Export invoices as CSV", "workflow": "build",
                "family": "building", "trust": {"level": "full", "source": "issue"},
                "url": "https://github.com/acme-labs/harbor-api/issues/10"},
               {"project": BILLING, "issue": 75, "title": "Export a statement as PDF", "workflow": "build",
                "family": "building", "trust": {"level": "review", "source": "default"},
                "url": "https://github.com/northwind/billing-specs/issues/75"}] if busy else []
    (home / "waiting.json").write_text(json.dumps({"captured_at": clock.at(1), "waiting": waiting}))
    (home / "dock.json").write_text(json.dumps({"state": "sailing"}))
    checks = [{"status": "ok", "scope": "machine", "name": "tmux", "detail": "tmux 3.5a", "fix": ""},
              {"status": "ok", "scope": "machine", "name": "gh", "detail": "signed in", "fix": ""},
              {"status": "warning", "scope": PRODUCTS[SCORES], "name": "proof command", "detail": "no proof command is set",
               "fix": "Set `proof` in `.runwright/config.toml`"}]
    checks += [{"status": "ok", "scope": alias, "name": "config", "detail": "valid", "fix": ""} for alias in PRODUCTS.values()]
    (home / "doctor.json").write_text(json.dumps({"captured_at": clock.at(42), "checks": checks}))
    (home / "capacity").mkdir(exist_ok=True)
    windows = {"five_hour": {"used_percent": 34.0, "resets_at": clock.at(-140)},
               "seven_day": {"used_percent": 59.0, "resets_at": clock.at(-3000)}}
    (home / "capacity" / "claude.json").write_text(json.dumps({"captured_at": clock.at(2), "windows": windows}))


# --- the rows -------------------------------------------------------------------------------------------------------

def _agents(connection, clock):
    rows = [("first-mate", "term-1", "running", OPUS, 1), ("captain:nudge:40", "term-2", "running", OPUS, 3),
            ("monitor", "term-3", "running", None, 1), ("dashboard", "term-4", "running", None, 4)]
    connection.executemany("INSERT OR REPLACE INTO agents VALUES (?,?,?,?,?)",
                           [(name, terminal, status, model, clock.at(ago)) for name, terminal, status, model, ago in rows])


def _finished_runs(connection, clock):
    done = [("build-100-0", "build", BILLING, 100, "Rename the export button", "done", "home_cleanup", 190, 24, 1.00),
            ("heal-136-c3d4", "heal", TOOLKIT, 136, "Ship a default config file", "failed", "proof", 260, 24, 1.35),
            ("build-41-a1c0", "build", NUDGE, 41, "Reminder settings", "done", "home_cleanup", 1500, 73, 3.55),
            ("quick-91-77aa", "quick", TOOLKIT, 91, "Prefixed log fields", "done", "home_cleanup", 1700, 18, 0.62),
            ("build-88-9bd1", "build", TOOLKIT, 88, "Lighter status block", "parked", "plan", 2100, 12, 0.40),
            ("shape-req-41", "shape", NUDGE, None, "Reminder settings and quiet hours", "done", "cleanup", 2400, 35, 1.03),
            ("build-5-1c2d", "build", HARBOR, 5, "Rate limit the public endpoints", "done", "home_cleanup", 3000, 61, 2.10),
            ("heal-19-aa01", "heal", CALSYNC, 19, "Duplicate events after a retry", "done", "report_outcome", 4000, 44, 1.80)]
    for run_id, workflow, project, issue, title, status, node, ago, minutes, usd in done:
        family = "shaping" if workflow == "shape" else "building"
        events = [("run_started", None, {}, ago), ("run_finished", node, {"status": status}, ago - minutes)]
        mission = MISSION if run_id in ("build-41-a1c0", "shape-req-41") else None
        _run(connection, clock, run_id, workflow, family, project, issue, title, status, node, ago, events,
             [("developer", SONNET, usd)], request=None if issue else title, mission=mission)


def _live_runs(connection, clock):
    _one_repo_with_detours(connection, clock)
    _three_repos(connection, clock)
    _plan_gate(connection, clock)
    _no_checks(connection, clock)
    simple = [("build-112-7a1e", "build", PANTRY, 112, "A shopping list can be closed by either member", "plan", 8, 0.60,
               [("node_started", "home_worktree", {"passage": 1}, 8), ("node_result", "home_worktree", {"result": "ok"}, 8),
                ("node_started", "plan", {"passage": 1}, 8), ("worker_started", "plan", {"role": "architect"}, 8)], "running"),
              ("heal-21-9c0d", "heal", CALSYNC, 21, "Sync fails when the calendar has an all-day event", "wait_ci", 19, 0.90,
               [("node_started", "wait_ci", {"passage": 1}, 3)], "waiting"),
              ("qualify-57-e5c1", "qualify", SHOP, 57, "Checkout button stays disabled after a coupon error", "draft", 4,
               0.30, [("node_started", "draft", {"passage": 1}, 4), ("worker_started", "draft", {"role": "product"}, 4)],
               "running"),
              ("shape-req-1bd5", "shape", TOOLKIT, None, "Onboarding: a first-run checklist", "frame", 52, 1.07,
               [("node_started", "worktree", {"passage": 1}, 52), ("node_result", "worktree", {"result": "ok"}, 52),
                ("node_started", "frame", {"passage": 1}, 52), ("worker_started", "frame", {"role": "product"}, 52)],
               "running")]
    for run_id, workflow, project, issue, title, node, ago, usd, events, status in simple:
        family = "shaping" if workflow in ("shape", "qualify") else "building"
        _run(connection, clock, run_id, workflow, family, project, issue, title, status, node, ago, events,
             [("developer", SONNET, usd)], request=None if issue else title)


def _one_repo_with_detours(connection, clock):
    """`build-9-d210`: a red proof, then a rejected review; the developer is on its third pass."""
    run, repo = "build-9-d210", "harbor-api"
    unit = lambda node, at: f"{run}:{node}:{at}:{repo}"
    events = [
        ("node_started", "home_worktree", {"passage": 1}, 58), ("node_result", "home_worktree", {"result": "ok"}, 58),
        ("node_started", "plan", {"passage": 1}, 58), ("worker_started", "plan", {"role": "architect"}, 58),
        ("worker_report", "plan", {"result": "done", "summary": "Plan written on #9: 4 tasks, one repo."}, 50),
        ("node_result", "plan", {"result": "done"}, 50),
        ("node_started", "plan_gate", {"passage": 1}, 50), ("gate", "plan_gate", {"gate": "plan", "policy": "skip"}, 50),
        ("node_result", "plan_gate", {"result": "approve"}, 50),
        ("node_started", "worktree", {"passage": 1}, 50), ("action_done", "worktree", {"key": unit("worktree", 1), "result": "ok"}, 49),
        ("node_result", "worktree", {"result": "ok"}, 49),
        ("node_started", "code", {"passage": 1}, 49), ("worker_started", "code", {"role": "developer", "repo": repo}, 49),
        ("worker_report", "code", {"result": "done", "repo": repo, "summary": "Pagination on /invoices, 3 commits."}, 36),
        ("node_result", "code", {"result": "done"}, 36),
        ("node_started", "sync_base", {"passage": 1}, 36), ("action_done", "sync_base", {"key": unit("sync_base", 1), "result": "ok"}, 35),
        ("node_result", "sync_base", {"result": "ok"}, 35),
        ("node_started", "proof", {"passage": 1}, 35),
        ("action_done", "proof", {"key": unit("proof", 1), "result": "red", "data": {"failure": "test_invoices_page_size failed"}}, 31),
        ("node_result", "proof", {"result": "red"}, 31),
        ("node_started", "code", {"passage": 2}, 31), ("worker_started", "code", {"role": "developer", "repo": repo}, 31),
        ("worker_report", "code", {"result": "done", "repo": repo, "summary": "Fixed the page size bound."}, 22),
        ("node_result", "code", {"result": "done"}, 22),
        ("node_started", "sync_base", {"passage": 2}, 22), ("action_done", "sync_base", {"key": unit("sync_base", 2), "result": "ok"}, 21),
        ("node_result", "sync_base", {"result": "ok"}, 21),
        ("node_started", "proof", {"passage": 2}, 21), ("action_done", "proof", {"key": unit("proof", 2), "result": "ok"}, 19),
        ("node_result", "proof", {"result": "ok"}, 19),
        ("node_started", "publish", {"passage": 1}, 19), ("action_done", "publish", {"key": unit("publish", 1) + ":push", "result": "ok"}, 19),
        ("action_done", "publish", {"key": unit("publish", 1) + ":open_pull_request", "result": "ok"}, 18),
        ("node_result", "publish", {"result": "ok"}, 18),
        ("node_started", "review", {"passage": 1}, 18), ("worker_started", "review", {"role": "reviewer", "repo": repo}, 18),
        ("worker_report", "review", {"result": "rejected", "repo": repo, "summary": "Missing a test on the empty page."}, 6),
        ("node_result", "review", {"result": "rejected"}, 6),
        ("node_started", "code", {"passage": 3}, 6), ("worker_started", "code", {"role": "developer", "repo": repo}, 6)]
    context = {"repos": {repo: {"branch": "runwright/9-paginate-the-invoices-endpoint", "project": HARBOR, "pr": 31,
                                "url": "https://github.com/acme-labs/harbor-api"}}, "in_play": [repo], "focus": [repo]}
    waiting = {"units": [{"key": unit("code", 3), "node": "code", "repo": {"name": repo}, "result": None, "worker": "w-9"}]}
    _run(connection, clock, run, "build", "building", HARBOR, 9, "Paginate the invoices endpoint", "running", "code", 58,
         events, [("architect", OPUS, 0.90), ("developer", SONNET, 2.60), ("reviewer", OPUS, 0.60)],
         state={"passes": {"code": 3, "sync_base": 2, "proof": 2}, "context": context, "waiting": waiting,
                "gates": {"plan": "skip", "merge": "skip"}})


def _three_repos(connection, clock):
    """`build-73-3ae2`: the home and two code repos; the web repo replayed its code after a red proof; in review."""
    run, repos = "build-73-3ae2", ["billing-specs", "billing-api", "billing-web"]
    unit = lambda node, at, repo: f"{run}:{node}:{at}:{repo}"
    events = [("node_started", "home_worktree", {"passage": 1}, 41), ("node_result", "home_worktree", {"result": "ok"}, 41),
              ("node_started", "plan", {"passage": 1}, 41), ("worker_started", "plan", {"role": "architect"}, 41),
              ("worker_report", "plan", {"result": "done", "summary": "Plan on #73, one section per repo; the contract "
                                         "is committed in the home.", "data": {"repos": repos}}, 36),
              ("node_result", "plan", {"result": "done"}, 36),
              ("node_started", "plan_gate", {"passage": 1}, 36), ("gate", "plan_gate", {"gate": "plan", "policy": "ask"}, 36),
              ("node_result", "plan_gate", {"result": "approve"}, 34)]
    ago = 34

    def play(node, at, results, role=None, minutes=1, summaries=None):
        nonlocal ago
        events.append(("node_started", node, {"passage": at}, ago))
        for repo, result in results.items():
            if role:
                events.append(("worker_started", node, {"role": role, "repo": repo}, ago))
                ago -= minutes
                events.append(("worker_report", node, {"result": result, "repo": repo,
                                                       "summary": (summaries or {}).get(repo, "Done.")}, ago))
            else:
                events.append(("action_done", node, {"key": unit(node, at, repo), "result": result}, ago))
        events.append(("node_result", node, {"result": next((r for r in results.values() if r not in ("ok", "done", "approved")),
                                                            list(results.values())[0])}, ago))

    everywhere = lambda result: {repo: result for repo in repos}
    play("worktree", 1, everywhere("ok"))
    play("code", 1, everywhere("done"), "developer", 3, {"billing-specs": "Contract updated: tax region in the profile.",
                                                         "billing-api": "Tax computed by region, 3 commits.",
                                                         "billing-web": "Form and result screen, 4 commits."})
    play("sync_base", 1, everywhere("ok"))
    play("proof", 1, {"billing-specs": "ok", "billing-api": "ok", "billing-web": "red"})
    play("code", 2, {"billing-web": "done"}, "developer", 3, {"billing-web": "Fixed the rounding test."})
    play("sync_base", 2, {"billing-web": "ok"})
    play("proof", 2, {"billing-web": "ok"})
    play("publish", 1, everywhere("ok"))
    events.append(("node_started", "review", {"passage": 1}, ago))
    for repo in repos[:2]:
        events.append(("worker_started", "review", {"role": "reviewer", "repo": repo}, ago))
        ago -= 3
        events.append(("worker_report", "review", {"result": "approved", "repo": repo, "summary": "Approved."}, ago))
    events.append(("worker_started", "review", {"role": "reviewer", "repo": repos[2]}, ago))
    prs = {"billing-specs": 212, "billing-api": 88, "billing-web": 140}
    context = {"repos": {repo: {"branch": "runwright/73-invoices-by-tax-region", "project": BILLING, "pr": prs[repo],
                                "url": f"https://github.com/northwind/{repo}"} for repo in repos},
               "in_play": repos, "focus": []}
    units = [{"key": unit("review", 1, repo), "node": "review", "repo": {"name": repo},
              "result": None if repo == repos[2] else "approved", "worker": f"w-{repo}"} for repo in repos]
    _run(connection, clock, run, "build", "building", BILLING, 73, "Invoices follow the customer's tax region", "running", "review",
         41, events, [("architect", OPUS, 0.70), ("developer", SONNET, 1.80), ("reviewer", OPUS, 0.70)],
         state={"passes": {"code": 2, "sync_base": 2, "proof": 2}, "context": context, "waiting": {"units": units},
                "gates": {"plan": "ask", "merge": "ask"}})


def _plan_gate(connection, clock):
    """`build-44-b7f3`: the plan waits for the director at its gate, in the mission."""
    escalation = {"item": f"{NUDGE}#44", "run": "build-44-b7f3", "node": "plan_gate", "cause": "gate.plan", "to": "director",
                  "context": "The plan is written on #44 and waits for the director before any code is written.",
                  "recommendation": "Read the plan on #44, then approve it or ask for a revision."}
    events = [("node_started", "home_worktree", {"passage": 1}, 27), ("node_result", "home_worktree", {"result": "ok"}, 27),
              ("node_started", "plan", {"passage": 1}, 27), ("worker_started", "plan", {"role": "architect"}, 27),
              ("worker_report", "plan", {"result": "done", "summary": "Plan written on #44: 3 tasks."}, 4),
              ("node_result", "plan", {"result": "done"}, 4), ("node_started", "plan_gate", {"passage": 1}, 4),
              ("gate", "plan_gate", {"gate": "plan", "policy": "ask"}, 4), ("escalation", "plan_gate", escalation, 3)]
    context = {"repos": {"nudge-app": {"branch": "runwright/44-daily-reminder-respects-quiet-hours", "project": NUDGE,
                                      "url": "https://github.com/acme-labs/nudge-app"}}, "in_play": ["nudge-app"]}
    _run(connection, clock, "build-44-b7f3", "build", "building", NUDGE, 44, "Daily reminder respects quiet hours",
         "escalated", "plan_gate", 27, events, [("architect", OPUS, 1.50)], owner="captain:nudge:40", mission=MISSION,
         state={"context": context, "gates": {"plan": "ask", "merge": "ask"}})


def _no_checks(connection, clock):
    """`strict-quick-136-fc2f`: the CI has no check; the first-mate holds the decision."""
    escalation = {"item": f"{TOOLKIT}#136", "run": "strict-quick-136-fc2f", "node": "wait_ci", "cause": "wait_ci.no_checks",
                  "to": "first-mate", "context": "node wait_ci returned 'no_checks'", "tried": {"passes": 2},
                  "recommendation": "Check the repo has a CI workflow on this branch, then run runwright remedy with retry."}
    events = [("node_started", "code", {"passage": 1}, 36), ("node_result", "code", {"result": "done"}, 20),
              ("node_started", "wait_ci", {"passage": 1}, 12), ("node_result", "wait_ci", {"result": "no_checks"}, 9),
              ("node_started", "wait_ci", {"passage": 2}, 9), ("node_result", "wait_ci", {"result": "no_checks"}, 6),
              ("escalation", "wait_ci", escalation, 6)]
    context = {"repos": {"toolkit": {"branch": "runwright/136-ship-a-default-config-file", "project": TOOLKIT,
                                       "pr": 141, "url": "https://github.com/acme-labs/toolkit"}}, "in_play": ["toolkit"]}
    _run(connection, clock, "strict-quick-136-fc2f", "strict-quick", "building", TOOLKIT, 136,
         "Ship a default config file", "escalated", "wait_ci", 36, events, [("developer", SONNET, 3.65)],
         state={"passes": {"wait_ci": 2}, "context": context})


def _mission(connection, clock, busy):
    orders = {"objective": "Reminders that respect the night.", "budget_usd": 25,
              "charter": ["launch two issues at the same time", "touch the notification provider's configuration"]}
    issues = [{"number": 41, "title": "Reminder settings", "blocked_by": [], "state": "closed"},
              {"number": 44, "title": "Daily reminder respects quiet hours", "blocked_by": [], "state": "open"},
              {"number": 45, "title": "Snooze a reminder", "blocked_by": [44], "state": "open"},
              {"number": 46, "title": "Weekend schedule", "blocked_by": [45], "state": "open"}]
    report = "One item merged; the plan of #44 is on the issue. Nothing else can start: the orders play one item at a time."
    connection.execute("""INSERT OR REPLACE INTO missions(id, project, issue, title, captain, status, orders_json, issues_json,
                          budget_usd, spent_usd, report, started_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (MISSION, NUDGE, 40, "Quiet hours", "captain:nudge:40", "active" if busy else "done", json.dumps(orders),
                        json.dumps(issues), 25.0, 5.05, report, clock.at(300), clock.at(3)))
    _event(connection, "build-41-a1c0", clock.at(1440), "decided_alone", "code",
           {"remedy": "answer", "instruction": "Keep the existing time picker for the quiet hours.",
            "decision": "Kept the existing time picker for the quiet hours.",
            "why": "The product role left it open; cheapest option."})


# --- the runs the journey canvas is read on --------------------------------------------------------------------------

def _journey_runs(connection, clock):
    on_both = lambda result: {"specs": result, "web": result}
    before_proof = [("home_worktree", "ok"), ("plan", "done"), ("plan_gate", "approve"), ("worktree", on_both("ok")),
                    ("code", on_both("done")), ("sync_base", on_both("ok"))]
    built = before_proof + [("proof", on_both("ok")), ("publish", on_both("ok")), ("review", on_both("approved")),
                            ("wait_ci", on_both("ok")), ("choices", "ok"), ("merge_gate", "approve"),
                            ("merge", on_both("ok")), ("cleanup", on_both("ok")), ("home_cleanup", "ok")]
    studied = [("draft", "done"), ("advice", "agreed"), ("verdict", "done"), ("label", "ok"), ("report", "ok"),
               ("mark", "ok")]
    no_bug = [("home_worktree", "ok"), ("worktree", {"web": "ok"}), ("diagnose", {"web": "not_a_bug"}),
              ("report_outcome", "ok"), ("drop_worktree", {"web": "ok"}), ("home_cleanup", "ok")]
    reviewed = before_proof + [("proof", on_both("ok")), ("publish", on_both("ok")),
                               ("review", {"specs": "approved", "web": "rejected"})]
    went_back = _four_returns(before_proof, on_both)
    finished = went_back + [("code", on_both("done"))] + built[built.index(("code", on_both("done"))) + 1:]
    for run_id, workflow, issue, title, status, played in [
            ("build-42-bac1", "build", 42, "Order a cake online", "running", reviewed + [("code", None)]),
            ("build-42-c0de", "build", 42, "Order a cake online", "running", went_back + [("code", None)]),
            ("build-42-a5c0", "build", 42, "Order a cake online", "escalated", went_back + [("code", None)]),
            ("build-42-f1a7", "build", 42, "Order a cake online", "done", finished),
            ("build-42-11fe", "build", 42, "Order a cake online", "running", before_proof + [("proof", None)]),
            ("build-42-d07e", "build", 42, "Order a cake online", "done", built),
            ("build-42-fa11", "build", 42, "Order a cake online", "failed", before_proof + [("proof", {"specs": "red"})]),
            ("build-42-9a7e", "build", 42, "Order a cake online", "escalated",
             [("home_worktree", "ok"), ("plan", "done"), ("plan_gate", None)]),
            ("qualify-43-0b1e", "qualify", 43, "Gift cards", "done", studied),
            ("heal-44-0ab9", "heal", 44, "The basket empties itself", "done", no_bug),
            ("shape-req-ba4e", "shape", None, "A loyalty card", "running", [("worktree", "ok"), ("frame", None)])]:
        repos = ["web"] if workflow == "heal" else ["specs", "web"] if workflow == "build" else []
        asked = _seven_questions() if run_id in WENT_BACK_FOUR_TIMES else {}
        _journey_run(connection, clock, run_id, workflow, issue, title, status, played, repos, asked)


def _four_returns(before_proof, on_both):
    """What a `build` played when it went back to `code` four times: `review` twice, then `proof`, then `wait_ci`."""
    code_again = [("code", on_both("done")), ("sync_base", on_both("ok"))]
    published = [("proof", on_both("ok")), ("publish", on_both("ok"))]
    rejected = [("review", {"specs": "approved", "web": "rejected"})]
    red_ci = [("review", on_both("approved")), ("wait_ci", {"specs": "ok", "web": "red"})]
    return (before_proof + published + rejected + code_again + published + rejected + code_again
            + [("proof", {"specs": "red"})] + code_again + published + red_ci)


def _seven_questions():
    """The questions of a run that went back four times, under the passage of a step they were asked in: `plan` asked
    product twice and the owner once (the director answered), the last `code` asked the architect three times and product
    once, a question still open."""
    plan = [*_asked("plan", "product", "p1"), *_asked("plan", "product", "p2"),
            ("question", "plan", {"to": "owner", "question": "Which one?", "ask_id": "o1"}),
            ("escalation", "plan", {"cause": "question", "to": "first-mate", "context": "architect asks owner"}),
            ("remedy", "plan", {"remedy": "answer", "answer": "That one."}),
            ("answer", "plan", {"ask_id": "o1", "by": "owner", "answer": "That one."})]
    code = [*_asked("code", "architect", "a1"), *_asked("code", "architect", "a2"), *_asked("code", "architect", "a3"),
            ("question", "code", {"to": "product", "question": "Which one?", "ask_id": "p3"})]
    return {("plan", 1): plan, ("code", 5): code}


def _asked(node, role, ask_id):
    """A question to a role and its answer."""
    return [("question", node, {"to": role, "question": "Which one?", "ask_id": ask_id}),
            ("answer", node, {"ask_id": ask_id, "by": role, "answer": "That one."})]


def _journey_run(connection, clock, run_id, workflow, issue, title, status, played, repos, asked):
    """A run of `bakery` from the steps it played; the last one has no result yet while it is being played."""
    node = played[-1][0]
    started = max(40, 2 * len(played) + 2)
    events = _journey_events(run_id, status, played, started, asked)
    context = {"repos": {repo: {"branch": "runwright/42-order-a-cake-online", "project": BAKERY} for repo in repos},
               "in_play": repos}
    units = [{"key": f"{run_id}:{node}:1:{repo}", "node": node, "repo": {"name": repo}, "result": None,
              "worker": f"w-{repo}"} for repo in repos[:1]]
    state = {"context": context, "gates": {"plan": "skip", "merge": "ask"},
             "waiting": {"units": units} if status == "running" else None}
    family = "shaping" if workflow in ("shape", "qualify") else "building"
    _run(connection, clock, run_id, workflow, family, BAKERY, issue, title, status, node, started, events,
         [("developer", SONNET, 1.00)], request=None if issue else title, state=state)


def _journey_events(run_id, status, played, started, asked):
    events, ago, passages = [("run_started", None, {}, started)], started, {}
    for node, result in played:
        passage = passages[node] = passages.get(node, 0) + 1
        events.append(("node_started", node, {"passage": passage}, ago))
        events += [(*event, ago) for event in asked.get((node, passage), [])]
        if node.endswith("_gate"):
            gate = node.removesuffix("_gate")
            events.append(("gate", node, {"gate": gate, "policy": "skip" if result else "ask"}, ago))
        if isinstance(result, dict):
            events += [("action_done", node, {"key": f"{run_id}:{node}:{passage}:{repo}", "result": word}, ago - 1)
                       for repo, word in result.items()]
            result = list(result.values())[-1]
        if result:
            events.append(("node_result", node, {"result": result}, ago - 1))
        ago -= 2
    if status == "escalated":
        node = played[-1][0]
        cause, to, context = (("gate.plan", "director", "The plan waits for the director.") if node == "plan_gate"
                              else (f"{node}.blocked", "first-mate", "The developer is blocked."))
        events.append(("escalation", node, {"run": run_id, "node": node, "cause": cause, "to": to, "context": context},
                       ago))
    return events


def _run(connection, clock, run_id, workflow, family, project, issue, title, status, node, started, events, costs,
         owner="first-mate", mission=None, request=None, state=None):
    """A run in the shape the engine serialises (`RunState`), with its events and its costs per role."""
    history = [{"node": e[1], "result": e[2]["result"], "at": 0} for e in events if e[0] == "node_result"]
    full = {"id": run_id, "workflow": workflow, "family": family, "project": project, "issue": issue, "request": request,
            "mission": mission, "owner": owner, "mode": "assisted", "node": node, "status": status, "passes": {},
            "context": {}, "waiting": None, "history": history, **(state or {})}
    connection.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (run_id, workflow, family, project, issue, request, mission, owner, "assisted", node, status,
                        json.dumps(full), None, None, clock.at(started), clock.at(min(e[3] for e in events)), title))
    for kind, event_node, data, ago in events:
        _event(connection, run_id, clock.at(ago), kind, event_node, data)
    for role, model, usd in costs:
        at = clock.at(max(started - 1, 0))
        tokens = int(usd * 60000)
        connection.execute("""INSERT INTO costs(source, run_id, node, role, model, day, tokens_in, tokens_out, cache_read,
                              cache_write, usd, responses, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (f"studio:{run_id}:{role}", run_id, role, role, model, at[:10], tokens, tokens // 7,
                            tokens * 20, tokens * 2, usd, max(1, int(usd * 4)), at))


def _event(connection, run_id, at, kind, node, data):
    connection.execute("INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?,?,?,?,?)",
                       (run_id, at, kind, node, json.dumps(data)))


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2 or args[1] not in STATES:
        sys.exit(f"usage: python3 tests/fixtures/studio_states.py <db> {'|'.join(STATES)} [--port N]")
    seed(args[0], args[1])
    if "--port" in args:
        serve(args[0], int(args[args.index("--port") + 1]))
