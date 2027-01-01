"""Tests of the dashboard: a temporary database with the schema of architecture §7, the server in a thread, the JSON
answers."""

import json
from datetime import datetime, timezone
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from runwright.dashboard import demo
from runwright.dashboard.flow import flow_of
from runwright.dashboard.server import make_server, overview, run_detail
from tests import PLUGIN

SCHEMA = """
CREATE TABLE runs(id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
    mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT, pid INTEGER, terminal TEXT,
    started_at TEXT, updated_at TEXT, title TEXT);
CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at TEXT, kind TEXT, node TEXT, data_json TEXT);
CREATE TABLE messages(id TEXT PRIMARY KEY, run_id TEXT, at TEXT);
CREATE TABLE missions(id TEXT PRIMARY KEY, project TEXT, milestone TEXT, captain TEXT, status TEXT, orders_json TEXT,
    budget_usd REAL, spent_usd REAL, report TEXT, started_at TEXT, updated_at TEXT, issue INTEGER, title TEXT);
CREATE TABLE costs(id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, run_id TEXT, agent TEXT, unit TEXT, node TEXT,
    role TEXT, model TEXT, day TEXT, tokens_in INTEGER, tokens_out INTEGER, cache_read INTEGER, cache_write INTEGER,
    usd REAL, responses INTEGER, at TEXT);
CREATE TABLE agents(name TEXT PRIMARY KEY, terminal TEXT, status TEXT, model TEXT, updated_at TEXT);
CREATE TABLE sleeps(id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, ended_at TEXT);
CREATE TABLE schema_version(version INTEGER);
"""


# A frame attached to the mission: a and b published, c not yet. Drafts name a milestone, which is a release.
FRAME_STATE = {"context": {
    "drafts": [{"key": "a", "title": "Basket", "milestone": "v1"},
               {"key": "b", "title": "Payment", "milestone": "v1", "blocked_by": ["a"]},
               {"key": "c", "title": "Receipt", "milestone": "v1", "blocked_by": ["b"]}],
    "published": {"a": 41, "b": 43}}}


def _fill(file_path):
    base = sqlite3.connect(file_path)
    base.executescript(SCHEMA)
    runs = [
        ("r1", "build", "building", "shop", 41, None, "shop#40", "captain:shop:40", "assisted", "merge", "done", "2026-01-01T10:00:00", "2026-01-01T11:00:00"),
        ("r2", "build", "building", "shop", 42, None, "shop#40", "captain:shop:40", "assisted", "proof", "escalated", "2026-01-01T12:00:00", "2026-01-01T12:30:00"),
        ("r3", "shape", "shaping", "blog", None, "An idea", None, "first-mate", "autopilot", "product", "running", "2026-01-01T13:00:00", "2026-01-01T13:01:00"),
        ("r4", "deploy", "building", "blog", 7, None, None, "first-mate", "assisted", "ship", "done", "2026-01-01T09:00:00", "2026-01-01T09:30:00"),
    ]
    base.executemany("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,'{\"id\":\"x\"}',NULL,NULL,?,?,NULL)", runs)
    base.execute("INSERT INTO runs VALUES ('f1','frame','shaping','shop',NULL,'Frame v1','shop#40',NULL,'autopilot','cleanup','done',?,"
                 "NULL,NULL,'2026-01-01T07:00:00','2026-01-01T07:30:00',NULL)", [json.dumps(FRAME_STATE)])
    # a shaping outside the mission whose draft names the milestone v1: a release, so not part of the mission
    outside = {"context": {"drafts": [{"key": "z", "title": "Outside", "milestone": "v1"}], "published": {}}}
    base.execute("INSERT INTO runs VALUES ('f0','frame','shaping','shop',NULL,'Frame outside',NULL,NULL,'autopilot','cleanup','done',?,"
                 "NULL,NULL,'2026-01-01T06:00:00','2026-01-01T06:30:00',NULL)", [json.dumps(outside)])
    events = [
        ("r1", "node_started", "code", {}), ("r1", "worker_report", "code", {"result": "done", "summary": "Done."}),
        ("r1", "node_result", "code", {"result": "done"}),
        ("r2", "node_started", "proof", {}),
        ("r2", "escalation", "proof", {"cause": "proof.loop", "context": "Red twice.", "tried": {"retries": 2}, "recommendation": "Review the plan."}),
        ("r1", "decided_alone", "code", {"decision": "Rounded to the cent."}),
    ]
    base.executemany("INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?, '2026-01-01T10:05:00', ?, ?, ?)",
                     [(run, kind, node_name, json.dumps(data)) for run, kind, node_name, data in events])
    today = datetime.now(timezone.utc).date().isoformat()
    costs = [("s1", "r1", None, "code", "developer", "2026-01-01", 1.0, 3), ("s1", "r1", None, "code", "developer", today, 0.5, 2),
             ("s2", None, "first-mate", "", "first-mate", today, 0.25, 4)]
    base.executemany("""INSERT INTO costs(source, run_id, agent, unit, node, role, model, day, tokens_in, tokens_out,
                        cache_read, cache_write, usd, responses, at) VALUES (?,?,?,'',?,?,'m',?,100,50,1000,200,?,?,'2026-01-01T10:10:00')""", costs)
    base.execute("INSERT INTO missions VALUES ('shop#40','shop',NULL,'captain:shop:40','active','{\"objective\":\"Ship v1\",\"issues\":[41,42]}',20.0,1.5,'Report','2026-01-01T08:00:00','2026-01-01T12:00:00',40,'Release one')")
    base.execute("INSERT INTO agents VALUES ('first-mate','t1','running','opus','2026-01-01T12:00:00')")
    base.commit()
    base.close()


class TestLanes(unittest.TestCase):
    """`overview.capacity`: the config comes from the `lanes` provider, the usage from the database."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = str(Path(folder.name) / "runwright.db")
        _fill(self.base)
        self.given = {"machine": {"building": 10, "shaping": 10}, "projects": {}, "findings": []}
        self.connection = sqlite3.connect(self.base)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def run_of(self, run_id, family, project, status="running", mode="review", mission=None):
        self.connection.execute("INSERT INTO runs(id, family, project, status, mode, mission) VALUES (?,?,?,?,?,?)",
                                (run_id, family, project, status, mode, mission))

    def test_the_usage_counts_the_live_runs_per_project_and_per_family(self):
        self.run_of("m1", "building", "shop", "waiting", mission="shop#40")  # a mission run: in its project
        self.run_of("live", "shaping", "shop", mode="interactive")  # live shaping: never counted
        view = overview(self.connection, lanes=lambda: self.given)["capacity"]
        self.assertEqual({"blog": {"shaping": 1}, "shop": {"building": 2}}, view["used"])
        self.assertEqual(self.given["machine"], view["machine"])

    def test_without_a_provider_the_capacity_is_null(self):
        self.assertIsNone(overview(self.connection)["capacity"])

    def test_a_config_change_changes_the_version(self):
        before = overview(self.connection, lanes=lambda: self.given)["version"]
        self.assertTrue(overview(self.connection, before, lanes=lambda: self.given).get("unchanged"))
        changed = {**self.given, "machine": {"building": 4, "shaping": 4}}
        self.assertNotEqual(before, overview(self.connection, before, lanes=lambda: changed)["version"])

    def test_the_server_returns_what_its_provider_gives(self):
        server = make_server(self.base, 0, lanes=lambda: self.given)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_address[1]}/api/overview") as reply:
            self.assertEqual(self.given["machine"], json.loads(reply.read())["capacity"]["machine"])


class ChoicesOfARunTest(unittest.TestCase):
    """The detail of a run says which choices are listed on its issue."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = str(Path(folder.name) / "runwright.db")
        _fill(base)
        self.connection = sqlite3.connect(base)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def test_a_run_carries_the_choices_listed_on_its_issue(self):
        listed = {"url": "https://github.com/shop/issues/41#issuecomment-7", "by": {"product": 2, "director": 1}}
        self.connection.execute("UPDATE runs SET state_json = ? WHERE id = 'r1'",
                                [json.dumps({"context": {"choices": listed}})])
        self.assertEqual(listed, run_detail(self.connection, "r1")["run"]["choices"])

    def test_a_run_without_choices_carries_null(self):
        self.assertIsNone(run_detail(self.connection, "r1")["run"]["choices"])


class TestDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_folder = tempfile.TemporaryDirectory()
        cls.base = str(Path(cls.tmp_folder.name) / "runwright.db")
        _fill(cls.base)
        cls.http_server = make_server(cls.base, 0)
        cls.port = cls.http_server.server_address[1]
        threading.Thread(target=cls.http_server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http_server.shutdown()
        cls.http_server.server_close()
        cls.tmp_folder.cleanup()

    def _get(self, file_path, as_bytes=False):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{file_path}") as http_reply:
            payload = http_reply.read()
            return payload if as_bytes else json.loads(payload)

    def test_the_server_only_listens_on_127_0_0_1(self):
        self.assertEqual(self.http_server.server_address[0], "127.0.0.1")

    def test_the_overview_gives_the_live_runs_and_the_agents(self):
        page_data = self._get("/api/overview")
        self.assertEqual({r["id"] for r in page_data["live"]}, {"r2", "r3"})
        self.assertEqual(page_data["agents"][0]["name"], "first-mate")
        self.assertEqual(page_data["projects"], ["blog", "shop"])

    def test_the_overview_gives_the_version_of_the_plugin_serving_it(self):
        expected = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
        self.assertEqual(self._get("/api/overview")["plugin_version"], expected)

    def test_an_open_escalation_has_its_cause_and_its_recommendation(self):
        escalations = self._get("/api/overview")["escalations"]
        self.assertEqual(len(escalations), 1)
        self.assertEqual(escalations[0]["run"], "r2")
        self.assertEqual(escalations[0]["cause"], "proof.loop")
        self.assertEqual(escalations[0]["recommendation"], "Review the plan.")
        self.assertEqual(escalations[0]["tried"], {"retries": 2})

    def test_the_workflows_come_from_the_database_without_a_hard_coded_name(self):
        name_list = {w["name"]: w for w in self._get("/api/overview")["workflows"]}
        self.assertEqual(set(name_list), {"build", "shape", "deploy", "frame"})
        self.assertEqual(name_list["build"]["runs"], 2)
        self.assertEqual(name_list["build"]["escalated"], 1)

    def test_the_costs_say_how_many_runs_are_priced(self):
        costs = self._get("/api/overview")["costs"]
        self.assertEqual((costs["priced"], costs["runs"]), (1, 6))
        self.assertAlmostEqual(costs["usd"], 1.75)
        self.assertEqual((costs["cache_read"], costs["cache_write"]), (3000, 600))

    def test_the_periods_count_the_recent_days_and_the_steering_apart(self):
        periods = self._get("/api/overview")["costs"]["periods"]
        self.assertAlmostEqual(periods["today"]["usd"], 0.75)
        self.assertAlmostEqual(periods["today"]["piloting"], 0.25)
        self.assertAlmostEqual(periods["month"]["usd"], 0.75)

    def test_the_costs_page_returns_the_box_office_of_the_runs_and_the_steering(self):
        costs = self._get("/api/costs")
        self.assertEqual(costs["runs"]["coverage"]["costed"], 1)
        self.assertAlmostEqual(costs["runs"]["totals"]["usd"], 1.5)
        self.assertAlmostEqual(costs["piloting"]["usd"], 0.25)
        self.assertEqual(len(costs["runs"]["by_day"]), 30)

    def test_the_costs_page_of_a_project_keeps_the_machine_first_mate(self):
        costs = self._get("/api/costs?project=blog")
        self.assertEqual((costs["runs"]["coverage"]["runs"], costs["runs"]["totals"]["usd"]), (2, 0))
        self.assertAlmostEqual(costs["piloting"]["usd"], 0.25)

    def test_the_quota_noted_beside_the_database_is_returned(self):
        self.assertIsNone(self._get("/api/costs")["quota"])
        capacity = Path(self.base).parent / "capacity"
        capacity.mkdir(exist_ok=True)
        (capacity / "claude.json").write_text(json.dumps({"captured_at": "2026-01-01T10:00:00+00:00",
                                                          "windows": {"five_hour": {"used_percent": 42.0, "resets_at": ""}}}))
        self.addCleanup((capacity / "claude.json").unlink)
        quota = self._get("/api/overview")["quota"]
        self.assertEqual((quota["windows"]["five_hour"]["used_percent"], quota["stale"]), (42.0, True))

    def test_steering_is_an_item_of_the_workflows(self):
        by_workflow = {g["name"]: g for g in self._get("/api/overview")["costs"]["by_workflow"]}
        self.assertAlmostEqual(by_workflow["pilotage"]["usd"], 0.25)
        self.assertEqual(by_workflow["build"]["turns"], 5)

    def test_the_version_does_not_change_while_the_database_has_not_moved(self):
        version = self._get("/api/overview")["version"]
        self.assertEqual(self._get(f"/api/overview?since={version}"), {"version": version, "unchanged": True})

    def test_the_version_changes_when_the_database_moves(self):
        version = self._get("/api/overview")["version"]
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO events(run_id, at, kind, node, data_json) VALUES ('r3','2026-01-01T13:02:00','node_started','product','{}')")
        base.commit()
        base.close()
        self.assertNotEqual(self._get(f"/api/overview?since={version}")["version"], version)

    def test_the_runs_filter_by_workflow_and_by_project(self):
        self.assertEqual({r["id"] for r in self._get("/api/runs?workflow=build")["runs"]}, {"r1", "r2"})
        self.assertEqual({r["id"] for r in self._get("/api/runs?workflow=deploy&project=blog")["runs"]}, {"r4"})
        self.assertEqual(self._get("/api/runs?workflow=build&project=blog")["runs"], [])

    def test_a_run_returns_its_state_events_reports_and_costs(self):
        detail = self._get("/api/run/r1")
        self.assertEqual(detail["run"]["status"], "done")
        self.assertEqual(detail["state"], {"id": "x"})
        self.assertIn("worker_report", [e["kind"] for e in detail["events"]])
        self.assertEqual(detail["reports"][0]["summary"], "Done.")
        self.assertAlmostEqual(detail["run"]["cost_usd"], 1.5)
        (line,) = detail["costs"]  # the days of a same node, role and model are grouped
        self.assertEqual((line["node"], line["responses"], line["cache_read"]), ("code", 5, 2000))

    def test_a_run_returns_the_title_of_its_issue(self):
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO runs(id, workflow, family, project, issue, status, state_json, title) "
                     "VALUES ('t1','build','building','titles',8,'done','{}','Offline notes')")
        base.commit()
        base.close()
        self.addCleanup(self._forget, "t1")
        self.assertEqual("Offline notes", self._get("/api/run/t1")["run"]["title"])

    def _forget(self, run_id):
        base = sqlite3.connect(self.base)
        base.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        base.commit()
        base.close()

    def test_the_list_of_runs_is_read_over_http_with_its_counts(self):
        answer = self._get("/api/runs?project=shop&status=done&per_page=1&page=2")
        self.assertEqual((1, 2, 1), (answer["per_page"], answer["page"], len(answer["runs"])))
        self.assertEqual(answer["total"], answer["facets"]["status"]["done"])
        self.assertEqual({"project": "shop", "runs": answer["facets"]["status"][""]}, answer["scope"])

    def test_a_run_returns_its_workflow_drawn_ahead(self):
        flow = self._get("/api/run/r1")["flow"]
        node_map = {n["name"]: n for n in flow["nodes"]}
        self.assertEqual(flow["start"], "home_worktree")
        self.assertEqual(node_map["code"]["for_each"], "repos")
        self.assertIn({"result": "red", "next": "code", "max": 2}, node_map["proof"]["on"])

    def test_a_workflow_not_found_has_no_drawing(self):
        self.assertIsNone(self._get("/api/run/r4")["flow"])

    def test_a_multi_repo_run_returns_one_row_per_repo_and_the_repos_in_play(self):
        context = {"repos": {"api": {"branch": "feat/a", "pr": 12, "url": "https://github.com/acme/api/"},
                              "web": {"branch": "feat/w", "pr": 5}},
                    "in_play": ["api", "web"], "focus": ["web"]}
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO runs VALUES ('r5','build','building','flow',9,NULL,NULL,'o','assisted','review','running',?,NULL,NULL,'2026-01-02T10:00:00','2026-01-02T10:01:00',NULL)",
                     (json.dumps({"context": context}),))
        base.execute("INSERT INTO events(run_id, at, kind, node, data_json) VALUES ('r5','2026-01-02T10:00:30','node_result','review',?)",
                     (json.dumps({"result": "approved", "repo": "api"}),))
        base.commit()
        base.close()
        self.addCleanup(self._forget, "r5")
        detail = self._get("/api/run/r5")
        api, web = detail["repos"]
        self.assertEqual((api["name"], api["branch"], api["pr_url"], api["in_play"], api["focus"]),
                         ("api", "feat/a", "https://github.com/acme/api/pull/12", True, False))
        self.assertEqual((web["pr"], web["pr_url"], web["focus"]), (5, None, True))
        self.assertEqual(detail["events"][0]["data"]["repo"], "api")

    def test_a_run_in_the_old_shape_keeps_its_flat_pr(self):
        base = sqlite3.connect(self.base)
        base.execute("INSERT INTO runs VALUES ('r6','build','building','shop',3,NULL,NULL,'o','assisted','merge','done',?,NULL,NULL,'2026-01-03T10:00:00','2026-01-03T10:01:00',NULL)",
                     (json.dumps({"context": {"branch": "feat/x", "pr": 7}}),))
        base.commit()
        base.close()
        self.addCleanup(self._forget, "r6")
        self.assertEqual(self._get("/api/run/r6")["repos"], [{"name": None, "branch": "feat/x", "pr": 7, "pr_url": None,
                                                              "in_play": False, "focus": False}])

    def test_an_escalated_run_has_its_escalation(self):
        self.assertEqual(self._get("/api/run/r2")["escalation"]["cause"], "proof.loop")

    def test_an_unknown_run_is_refused(self):
        with self.assertRaises(urllib.error.HTTPError) as refused_http:
            self._get("/api/run/absent")
        refused_http.exception.close()
        self.assertEqual(refused_http.exception.code, 404)

    def test_a_mission_returns_its_progress_budget_and_decisions_alone(self):
        mission = self._get("/api/missions")["missions"][0]
        self.assertEqual(mission["progress"], {"done": 1, "total": 4})
        self.assertEqual((mission["budget_usd"], mission["spent_usd"]), (20.0, 1.5))
        self.assertEqual(mission["report"], "Report")
        self.assertEqual(mission["decided_alone"][0]["data"]["decision"], "Rounded to the cent.")

    def test_a_mission_returns_its_objective_and_its_two_phases(self):
        mission = self._get("/api/missions")["missions"][0]
        self.assertEqual((mission["objective"], mission["name"]), ("Ship v1", "Release one"))
        self.assertEqual([run["id"] for run in mission["phases"]["shaping"]], ["f1"])
        self.assertEqual(mission["phases"]["shaping"][0]["drafts"], 3)
        self.assertEqual([run["id"] for run in mission["phases"]["building"]], ["r1", "r2"])

    def test_the_programme_follows_the_frame_drafts_then_the_issues_added_on_the_way(self):
        lines = self._get("/api/missions")["missions"][0]["programme"]
        self.assertEqual([(l["issue"], l["title"], l["state"]) for l in lines],
                         [(41, "Basket", "done"), (43, "Payment", "todo"), (None, "Receipt", "draft"), (42, None, "escalated")])

    def test_a_programme_line_is_blocked_while_its_blocker_is_not_finished(self):
        lines = self._get("/api/missions")["missions"][0]["programme"]
        self.assertEqual(lines[1]["blocked_by"], [41])
        self.assertEqual(lines[2]["blocked_by"], [43])
        self.assertEqual(lines[2]["state"], "draft")

    def test_the_run_of_a_frame_returns_the_outcome_of_its_drafts(self):
        outcome = self._get("/api/run/f1")["outcome"]
        self.assertEqual([(l["issue"], l["state"], l["run"]) for l in outcome],
                         [(41, "done", "r1"), (43, "todo", None), (None, "draft", None)])

    def test_a_building_run_has_no_outcome(self):
        self.assertIsNone(self._get("/api/run/r1")["outcome"])

    def test_the_page_and_the_vendor_files_are_served(self):
        self.assertIn(b"Runwright", self._get("/", as_bytes=True))
        self.assertGreater(len(self._get("/vendor/geist/geist-latin-wght-normal.woff2", as_bytes=True)), 1000)

    def test_a_path_outside_the_page_and_vendor_is_refused(self):
        for file_path in ("/server.py", "/vendor/../server.py"):
            with self.assertRaises(urllib.error.HTTPError) as refused_http:
                self._get(file_path)
            refused_http.exception.close()
            self.assertEqual(refused_http.exception.code, 404)

    def test_the_database_is_read_in_read_only(self):
        server_database = self.http_server.db_path
        from runwright.dashboard.server import _read_only
        db_link = _read_only(server_database)
        with self.assertRaises(sqlite3.OperationalError):
            db_link.execute("DELETE FROM runs")
        db_link.close()

    def test_the_demo_database_gives_the_four_workflows_and_an_escalation(self):
        with tempfile.TemporaryDirectory() as tmp_folder:
            file_path = str(Path(tmp_folder) / "demo.db")
            demo.seed(file_path)
            http_server = make_server(file_path, 0)
            threading.Thread(target=http_server.serve_forever, daemon=True).start()
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{http_server.server_address[1]}/api/overview") as http_reply:
                    page_data = json.loads(http_reply.read())
            finally:
                http_server.shutdown()
                http_server.server_close()
        self.assertEqual({w["name"] for w in page_data["workflows"]}, {"shape", "build", "quick"})
        self.assertEqual(len(page_data["escalations"]), 1)
        self.assertEqual(len(page_data["missions"]), 1)


class TestWaiting(unittest.TestCase):
    """#194: the overview returns the snapshot of the waiting issues, minus those that already have a live run."""

    def setUp(self):
        tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_folder.cleanup)
        self.base = str(Path(tmp_folder.name) / "runwright.db")
        _fill(self.base)  # r2 (shop#42) escalated, r3 running, r1 (shop#41) finished
        self.file = Path(tmp_folder.name) / "waiting.json"
        self.db_link = sqlite3.connect(self.base)
        self.db_link.row_factory = sqlite3.Row
        self.addCleanup(self.db_link.close)

    def note(self, *issues, captured_at="2026-12-09T12:00:00+00:00"):
        lines = [{"project": project, "issue": issue, "title": f"Issue {issue}", "url": "", "workflow": "build"}
                  for project, issue in issues]
        self.file.write_text(json.dumps({"captured_at": captured_at, "waiting": lines}))

    def waiting(self):
        returned = overview(self.db_link, waiting_path=self.file)["waiting"]
        return None if returned is None else [(line["project"], line["issue"]) for line in returned]

    def test_the_rows_keep_the_order_of_the_snapshot(self):
        self.note(("tether", 3), ("shop", 50), ("shop", 44))
        self.assertEqual(self.waiting(), [("tether", 3), ("shop", 50), ("shop", 44)])

    def test_an_issue_with_a_live_run_is_removed_even_from_an_older_snapshot(self):
        self.note(("shop", 42), ("shop", 41), ("blog", 42))
        self.assertEqual(self.waiting(), [("shop", 41), ("blog", 42)])

    def test_without_a_snapshot_the_queue_is_unknown_and_not_empty(self):
        self.assertIsNone(self.waiting())
        self.assertIsNone(overview(self.db_link)["waiting"])
        self.note()
        self.assertEqual(self.waiting(), [])

    def test_a_new_snapshot_changes_the_version(self):
        without = overview(self.db_link, waiting_path=self.file)["version"]
        self.note(("shop", 50))
        first = overview(self.db_link, since=without, waiting_path=self.file)
        self.note(captured_at="2026-12-09T12:02:00+00:00")
        next_one = overview(self.db_link, since=first["version"], waiting_path=self.file)
        self.assertEqual(([line["issue"] for line in first["waiting"]], next_one["waiting"]), ([50], []))

    def test_the_server_reads_the_file_the_caller_points_to(self):
        self.note(("shop", 50))
        http_server = make_server(self.base, 0, waiting_path=self.file)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        self.addCleanup(http_server.server_close)
        self.addCleanup(http_server.shutdown)
        with urllib.request.urlopen(f"http://127.0.0.1:{http_server.server_address[1]}/api/overview") as http_reply:
            self.assertEqual([line["issue"] for line in json.loads(http_reply.read())["waiting"]], [50])


class TestWaitingLanes(unittest.TestCase):
    """@fleet-waiting-table-C1 @fleet-waiting-table-C3: each waiting row says whether its lanes are taken."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = str(Path(folder.name) / "runwright.db")
        _fill(self.base)  # live: one building run of shop, one shaping run of blog
        self.file = Path(folder.name) / "waiting.json"
        self.connection = sqlite3.connect(self.base)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def lanes_taken(self, project, family=None, building=1, shaping=1, lanes=True):
        row = {"project": project, "issue": 50, "title": "Issue 50", "url": "", "workflow": "build"}
        self.file.write_text(json.dumps({"captured_at": "2026-12-09T12:00:00+00:00",
                                         "waiting": [{**row, **({"family": family} if family else {})}]}))
        given = {"projects": {name: {"building": {"lanes": building}, "shaping": {"lanes": shaping}}
                              for name in ("shop", "blog")}}
        returned = overview(self.connection, waiting_path=self.file, lanes=(lambda: given) if lanes else None)
        return returned["waiting"][0]["lanes_taken"]

    def test_all_the_lanes_of_its_family_are_taken(self):
        self.assertIs(self.lanes_taken("shop", "building"), True)

    def test_one_lane_is_free(self):
        self.assertIs(self.lanes_taken("shop", "building", building=2), False)

    def test_only_the_lanes_of_its_family_count(self):
        self.assertIs(self.lanes_taken("shop", "shaping"), False)
        self.assertIs(self.lanes_taken("blog", "shaping"), True)

    def test_a_row_without_a_family_counts_as_building(self):
        self.assertIs(self.lanes_taken("shop"), True)

    def test_without_a_lanes_provider_no_lane_is_said_taken(self):
        self.assertIs(self.lanes_taken("shop", "building", lanes=False), False)

    def test_a_project_the_provider_does_not_list_has_no_lane_said_taken(self):
        self.assertIs(self.lanes_taken("tether", "building", building=0), False)


class TestProgress(unittest.TestCase):
    """#195: each live run says how far it has gone: the distinct finished nodes out of the nodes of its workflow."""

    def setUp(self):
        tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_folder.cleanup)
        self.base = str(Path(tmp_folder.name) / "runwright.db")
        _fill(self.base)
        self.db_link = sqlite3.connect(self.base)
        self.db_link.row_factory = sqlite3.Row
        self.addCleanup(self.db_link.close)

    def finish(self, run, *node_map):
        self.db_link.executemany("INSERT INTO events(run_id, at, kind, node, data_json) VALUES (?,'', 'node_result',?,'{}')",
                                   [(run, node_name) for node_name in node_map])

    def progress(self, run):
        return next(r for r in overview(self.db_link)["live"] if r["id"] == run)["progress"]

    def test_the_distinct_finished_nodes_out_of_the_workflow_nodes(self):
        node_map = [node["name"] for node in flow_of("build", "shop")["nodes"]]
        self.finish("r2", node_map[0], node_map[1], node_map[1], "un-noeud-disparu")
        self.assertEqual(self.progress("r2"), 2 / len(node_map))

    def test_a_run_that_has_finished_nothing_is_at_the_start(self):
        self.assertEqual(self.progress("r2"), 0)

    def test_a_workflow_not_found_leaves_the_progress_unknown(self):
        self.db_link.execute("UPDATE runs SET workflow = 'gone' WHERE id = 'r2'")
        self.assertIsNone(self.progress("r2"))


class ShipyardRoutesTest(unittest.TestCase):
    """The two Shipyard reads: the server routes to the caller's provider, without touching the database."""

    def setUp(self):
        tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_folder.cleanup)
        self.base = str(Path(tmp_folder.name) / "runwright.db")
        _fill(self.base)
        self.asked = []

    def _serve(self, shipyard):
        http_server = make_server(self.base, 0, shipyard=shipyard)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        self.addCleanup(http_server.server_close)
        self.addCleanup(http_server.shutdown)
        self.url = f"http://127.0.0.1:{http_server.server_address[1]}"

    def _get(self, path):
        try:
            with urllib.request.urlopen(self.url + path) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def _fake(self, workflow=None):
        def workflows(project):
            self.asked.append(("workflows", project))
            return {"project": project, "workflows": []}

        def one(project, layer, name):
            self.asked.append(("workflow", project, layer, name))
            return workflow

        return {"workflows": workflows, "workflow": one}

    def test_c1_the_list_receives_the_chosen_project_or_none_for_all(self):
        self._serve(self._fake())
        self.assertEqual((200, {"project": "acme/orchard", "workflows": []}),
                         self._get("/api/shipyard/workflows?project=acme/orchard"))
        self._get("/api/shipyard/workflows?project=")
        self.assertEqual([("workflows", "acme/orchard"), ("workflows", None)], self.asked)

    def test_c3_a_workflow_is_returned_by_layer_and_name(self):
        self._serve(self._fake({"name": "build", "text": "name: build\n"}))
        status, body = self._get("/api/shipyard/workflow?project=&layer=plugin&name=build")
        self.assertEqual((200, "build"), (status, body["name"]))
        self.assertEqual([("workflow", None, "plugin", "build")], self.asked)

    def test_c3_an_unknown_workflow_is_a_404(self):
        self._serve(self._fake(None))
        self.assertEqual((404, {"error": "not found"}), self._get("/api/shipyard/workflow?layer=plugin&name=x"))

    def test_without_a_provider_or_unknown_route_404(self):
        self._serve(None)
        self.assertEqual(404, self._get("/api/shipyard/workflows")[0])
        self._serve(self._fake())
        self.assertEqual(404, self._get("/api/shipyard/blocks")[0])

    def test_a_raising_provider_is_a_500_and_the_rest_answers(self):
        def broken(project):
            raise RuntimeError("disk gone")

        self._serve({"workflows": broken})
        self.assertEqual((500, {"error": "disk gone"}), self._get("/api/shipyard/workflows"))
        self.assertEqual(200, self._get("/api/overview")[0])


class ShipyardWritesTest(unittest.TestCase):
    """The two Shipyard writes (`check`, `save`): the JSON body goes to the caller's provider, its only argument."""

    def setUp(self):
        tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_folder.cleanup)
        self.base = str(Path(tmp_folder.name) / "runwright.db")
        _fill(self.base)
        self.asked = []

    def _serve(self, shipyard):
        http_server = make_server(self.base, 0, shipyard=shipyard)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        self.addCleanup(http_server.server_close)
        self.addCleanup(http_server.shutdown)
        self.url = f"http://127.0.0.1:{http_server.server_address[1]}"

    def _get(self, path):
        try:
            with urllib.request.urlopen(self.url + path) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def _post(self, path, body=None, origin="http://127.0.0.1:7800", kind="application/json", raw=None):
        headers = {"Content-Type": kind, **({"Origin": origin} if origin else {})}
        data = raw if raw is not None else json.dumps(body if body is not None else {}).encode()
        request = urllib.request.Request(self.url + path, data, headers)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                text = error.read()
                return error.code, json.loads(text) if text.startswith(b"{") else text

    def _writes(self, **fakes):
        def record(name):
            def provider(body):
                self.asked.append((name, body))
                return fakes.get(name, {"ok": name})
            return provider
        return {"check": record("check"), "save": record("save"), "delete": record("delete")}

    def test_check_and_save_pass_the_body_to_the_provider_and_return_its_answer(self):
        self._serve(self._writes())
        self.assertEqual((200, {"ok": "check"}), self._post("/api/shipyard/check", {"text": "x"}))
        self.assertEqual((200, {"ok": "save"}), self._post("/api/shipyard/save", {"name": "a"}))
        self.assertEqual([("check", {"text": "x"}), ("save", {"name": "a"})], self.asked)

    def test_delete_passes_the_body_to_the_provider_and_is_not_a_read(self):
        self._serve(self._writes())
        self.assertEqual((200, {"ok": "delete"}), self._post("/api/shipyard/delete", {"name": "a"}))
        self.assertEqual(404, self._get("/api/shipyard/delete")[0])
        self.assertEqual([("delete", {"name": "a"})], self.asked)

    def test_a_shipyard_write_requires_a_local_origin_and_json(self):
        self._serve(self._writes())
        for kwargs in ({"origin": None}, {"origin": "https://evil.example"}, {"kind": "text/plain"}):
            self.assertEqual(403, self._post("/api/shipyard/save", {}, **kwargs)[0], kwargs)
        self.assertEqual([], self.asked)

    def test_a_body_that_is_not_an_object_returns_400(self):
        self._serve(self._writes())
        self.assertEqual((400, {"error": "the body is not a JSON object"}), self._post("/api/shipyard/save", []))
        self.assertEqual(400, self._post("/api/shipyard/save", raw=b"{nope")[0])

    def test_an_unknown_route_or_without_provider_returns_404(self):
        self._serve(self._writes())
        self.assertEqual(404, self._post("/api/shipyard/blocks", {})[0])
        self.assertEqual(404, self._post("/api/shipyard/workflows", {})[0])
        self.assertEqual(404, self._get("/api/shipyard/save")[0])
        self.asked.clear()
        self._serve({})
        self.assertEqual(404, self._post("/api/shipyard/save", {})[0])

    def test_a_refusal_returns_409_with_its_runs_and_a_failure_500(self):
        from runwright.dashboard.server import Refused

        def refuse(body):
            raise Refused("2 live runs use x", [{"id": "r1"}])

        def failure(body):
            raise OSError("disk gone")
        self._serve({"save": refuse, "check": failure})
        self.assertEqual((409, {"error": "2 live runs use x", "runs": [{"id": "r1"}]}),
                         self._post("/api/shipyard/save", {}))
        self.assertEqual((500, {"error": "disk gone"}), self._post("/api/shipyard/check", {}))

    def test_the_dock_refusal_still_only_returns_error(self):
        from runwright.dashboard.server import Refused

        def refuse():
            raise Refused("not now")
        http_server = make_server(self.base, 0, commands={"sail": refuse})
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        self.addCleanup(http_server.server_close)
        self.addCleanup(http_server.shutdown)
        self.url = f"http://127.0.0.1:{http_server.server_address[1]}"
        self.assertEqual((409, {"error": "not now"}), self._post("/api/sail"))


class DockDashboardTest(unittest.TestCase):
    """C8: the dock state in the overview, the only two writes of the dashboard, and the page."""

    def setUp(self):
        tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_folder.cleanup)
        self.base = str(Path(tmp_folder.name) / "runwright.db")
        self.dock = Path(tmp_folder.name) / "dock.json"
        _fill(self.base)
        self.calls = []

    def _serve(self, **kwargs):
        http_server = make_server(self.base, 0, **kwargs)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        self.addCleanup(http_server.server_close)
        self.addCleanup(http_server.shutdown)
        self.url = f"http://127.0.0.1:{http_server.server_address[1]}"

    def _commands(self):
        return {"dock": lambda park_gated: self.calls.append(("dock", park_gated)) or ["docking"],
                "sail": lambda: self.calls.append(("sail",)) or ["sailing again"]}

    def _post(self, path, body=None, origin="http://127.0.0.1:7800", kind="application/json"):
        headers = {"Content-Type": kind, **({"Origin": origin} if origin else {})}
        request = urllib.request.Request(self.url + path, json.dumps(body or {}).encode(), headers)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()

    def _overview(self, since=""):
        with urllib.request.urlopen(f"{self.url}/api/overview?since={since}") as response:
            return json.loads(response.read())

    def test_the_overview_follows_the_dock_file(self):
        self._serve(dock_path=self.dock)
        before = self._overview()
        self.assertEqual({"state": "sailing"}, before["dock"])
        self.dock.write_text(json.dumps({"state": "docking", "by": "director"}))
        after = self._overview(before["version"])
        self.assertEqual("docking", after["dock"]["state"])

    def test_post_calls_the_command_and_returns_its_lines(self):
        self._serve(commands=self._commands())
        self.assertEqual((200, {"lines": ["docking"]}), self._post("/api/dock", {"park_gated": True}))
        self.assertEqual((200, {"lines": ["sailing again"]}), self._post("/api/sail"))
        self.assertEqual([("dock", True), ("sail",)], self.calls)

    def test_post_refuses_without_a_local_origin_nor_json(self):
        self._serve(commands=self._commands())
        for kwargs in ({"origin": None}, {"origin": "https://evil.example"}, {"kind": "text/plain"}):
            self.assertEqual(403, self._post("/api/dock", **kwargs)[0], kwargs)
        self.assertEqual([], self.calls)

    def test_post_without_commands_returns_404(self):
        self._serve()
        self.assertEqual(404, self._post("/api/sail")[0])

    def test_a_refusal_returns_409_and_its_reason(self):
        from runwright.dashboard.server import Refused

        def refuse():
            raise Refused("not now")
        self._serve(commands={"sail": refuse})
        status, body = self._post("/api/sail")
        self.assertEqual((409, {"error": "not now"}), (status, json.loads(body)))


class MissionsPageTest(unittest.TestCase):
    """#1: the Missions page must lead to a mission by its id (#/missions/<id>), not stack all the sheets.

    No JavaScript engine in the standard library: we read the page source, where the routing is decided."""

    def setUp(self):
        self.page = (Path(make_server.__code__.co_filename).parent / "index.html").read_text()

    def _row(self, beginning):
        return next(line for line in self.page.splitlines() if line.startswith(beginning))


    def test_the_missions_page_does_not_stack_the_full_sheet_of_each_mission(self):
        self.assertFalse("missions().map(missionCard)" in self.page, "the Missions page stacks every mission's full card")

    def test_the_mission_tag_of_a_run_leads_to_its_mission(self):
        self.assertFalse('href="#/missions">mission' in self.page, "the run's mission tag links to the bare #/missions")


class MilestoneProgrammeDashboardTest(unittest.TestCase):
    def test_the_mission_lists_the_issues_of_its_milestone(self):
        tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_folder.cleanup)
        file_path = str(Path(tmp_folder.name) / "runwright.db")
        _stabilisation_database(file_path)
        http_server = make_server(file_path, 0)
        threading.Thread(target=http_server.serve_forever, daemon=True).start()
        self.addCleanup(http_server.server_close)
        self.addCleanup(http_server.shutdown)

        with urllib.request.urlopen(f"http://127.0.0.1:{http_server.server_address[1]}/api/missions") as http_reply:
            mission = json.loads(http_reply.read())["missions"][0]

        self.assertEqual([(l["issue"], l["title"], l["state"]) for l in mission["programme"]],
                         [(49, "Issue 49", "running"), (52, "Issue 52", "todo"),
                          (60, "Issue 60", "todo"), (68, "Issue 68", "todo")])
        self.assertEqual(mission["progress"], {"done": 0, "total": 4})
        self.assertNotIn("issues_json", mission)


def _stabilisation_database(file_path):
    issues = [{"number": n, "title": f"Issue {n}", "state": "open", "blocked_by": []} for n in (49, 52, 60, 68)]
    base = sqlite3.connect(file_path)
    base.executescript(SCHEMA + "ALTER TABLE missions ADD COLUMN issues_json TEXT;")
    base.execute("INSERT INTO runs VALUES ('r49','quick','building','shop',49,NULL,'shop:Stabilisation',NULL,'full','code',"
                 "'running','{}',NULL,NULL,'2026-01-01T10:00:00','2026-01-01T10:00:00',NULL)")
    base.execute("INSERT INTO missions(id, project, milestone, status, orders_json, issues_json) "
                 "VALUES ('shop:Stabilisation','shop','Stabilisation','active','{}',?)", [json.dumps(issues)])
    base.commit()
    base.close()


if __name__ == "__main__":
    unittest.main()
