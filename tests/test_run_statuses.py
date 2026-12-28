"""#140: the run statuses in the director's words, and who holds each (ADR 0003, ADR 0004)."""

import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import demo, run_list, server
from tests.test_dashboard_english import EMPTY_OVERVIEW, _labels, _play, _words

PROJECT = "acme/shop"  # not in the registry: its workflows are the built-in ones

SEVEN = [  # id, workflow, family, issue, node, status, escalation
    ("build-73-3ae2", "build", "building", 73, "review", "running", None),
    ("heal-21-9c0d", "heal", "building", 21, "wait_ci", "waiting", None),
    ("build-112-7a1e", "build", "building", 112, "plan", "running", None),
    ("build-9-d210", "build", "building", 9, "code", "running", None),
    ("qualify-57-e5c1", "qualify", "shaping", 57, "draft", "running", None),
    ("strict-quick-136-fc2f", "strict-quick", "building", 136, "wait_ci", "escalated",
     {"cause": "wait_ci.no_checks", "to": "director"}),
    ("build-44-b7f3", "build", "building", 44, "plan_gate", "escalated", {"cause": "gate.plan", "to": "first-mate"}),
]


class _SevenRuns(unittest.TestCase):
    """The seven runs of the criteria on a database file, read back as the server reads it: `mode=ro`, named rows."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "runwright.db"
        SqliteStore(str(self.path)).close()
        for run in SEVEN:
            self.add(*run)
        self.connection = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def add(self, run_id, workflow, family, issue, node, status, escalation=None, owner="first-mate", consult=None):
        events = [("node_started", node, {}, 5)] + ([("escalation", node, escalation, 4)] if escalation else [])
        with closing(sqlite3.connect(self.path)) as base, base:
            demo._run(base, demo._Clock(), run_id, workflow, family, PROJECT, issue, None, status, node, 5, events, [],
                      owner=owner)
            if consult:
                state = json.loads(base.execute("SELECT state_json FROM runs WHERE id = ?", (run_id,)).fetchone()[0])
                state["waiting"] = {"units": [], "escalation": None, "consult": {"role": consult}}
                base.execute("UPDATE runs SET state_json = ? WHERE id = ?", (json.dumps(state), run_id))

    def rows(self) -> dict:
        return {run["id"]: run for run in run_list.page(self.connection, {"per_page": "100"})["runs"]}

    def worker(self, run_id):
        return self.rows()[run_id]["worker"]


class WhoIsAtWorkTest(_SevenRuns):
    """C1: who works on a running run."""

    def test_a_role_node_gives_its_agent_and_an_action_its_script(self):
        self.assertEqual({"kind": "agent", "role": "reviewer"}, self.worker("build-73-3ae2"))
        self.assertEqual({"kind": "script", "node": "wait_ci"}, self.worker("heal-21-9c0d"))
        self.assertEqual({"kind": "agent", "role": "architect"}, self.worker("build-112-7a1e"))

    def test_a_consultation_gives_the_consulted_role(self):
        self.add("build-80-0001", "build", "building", 80, "code", "waiting", consult="architect")
        self.assertEqual({"kind": "agent", "role": "architect"}, self.worker("build-80-0001"))

    def test_a_finished_run_has_nobody(self):
        self.add("build-60-0002", "build", "building", 60, "cleanup", "done")
        self.assertIsNone(self.worker("build-60-0002"))

    def test_a_workflow_not_found_or_a_gate_in_progress_have_nobody(self):
        self.add("gone-61-0003", "gone", "building", 61, "code", "running")
        self.add("build-62-0004", "build", "building", 62, "plan_gate", "running")
        self.assertIsNone(self.worker("gone-61-0003"))
        self.assertIsNone(self.worker("build-62-0004"))

    def test_an_unreadable_project_config_does_not_empty_the_list(self):
        with mock.patch("runwright.dashboard.at_work.flow_of", side_effect=ValueError("broken config")):
            self.assertIsNone(self.worker("build-73-3ae2"))

    def test_the_overview_and_the_page_of_a_run_say_it_too(self):
        reviewer = {"kind": "agent", "role": "reviewer"}
        live = {run["id"]: run for run in server.overview(self.connection)["live"]}
        self.assertEqual(reviewer, live["build-73-3ae2"]["worker"])
        self.assertEqual(reviewer, server.run_detail(self.connection, "build-73-3ae2")["run"]["worker"])

    def test_no_row_returns_the_raw_state_of_the_run(self):
        rows = [*self.rows().values(), *server.overview(self.connection)["live"],
                server.run_detail(self.connection, "build-73-3ae2")["run"]]
        self.assertEqual([], [row["id"] for row in rows if "state_json" in row])

class WhoHoldsADecisionTest(_SevenRuns):
    """C2: who holds the decision a run waits for (ADR 0004)."""

    def held_by(self, **run):
        self.add("build-70-0005", "build", "building", 70, "proof", "escalated", **run)
        return self.worker("build-70-0005")["holder"]

    def test_an_escalation_addressed_to_the_director(self):
        self.assertEqual({"kind": "decision", "holder": "director", "cause": "wait_ci.no_checks"},
                         self.worker("strict-quick-136-fc2f"))

    def test_a_gate_waits_for_the_director_even_addressed_to_the_first_mate(self):
        self.assertEqual({"kind": "decision", "holder": "director", "cause": "gate.plan"}, self.worker("build-44-b7f3"))

    def test_an_escalation_addressed_to_the_first_mate(self):
        self.assertEqual("first-mate", self.held_by(escalation={"cause": "proof.loop", "to": "first-mate"}))

    def test_an_escalation_addressed_to_a_captain(self):
        self.assertEqual("captain", self.held_by(escalation={"cause": "proof.loop", "to": "captain:p:m"}))

    def test_without_a_recipient_the_owner_of_the_run(self):
        self.assertEqual("captain", self.held_by(escalation={"cause": "proof.loop", "to": None}, owner="captain:p:m"))

    def test_the_overview_and_the_page_of_a_run_say_who_holds_the_escalation(self):
        open_ones = {e["run"]: (e["holder"], e["to"]) for e in server.overview(self.connection)["escalations"]}
        self.assertEqual({"strict-quick-136-fc2f": ("director", "director"),
                          "build-44-b7f3": ("director", "first-mate")}, open_ones)
        self.assertEqual("director", server.run_detail(self.connection, "build-44-b7f3")["escalation"]["holder"])

class StatusKeysOfTheListTest(_SevenRuns):
    """C4: the list filters and counts by the director's statuses."""

    RUNNING = {"build-73-3ae2", "heal-21-9c0d", "build-112-7a1e", "build-9-d210", "qualify-57-e5c1"}
    NEEDS = {"strict-quick-136-fc2f", "build-44-b7f3"}

    def listed(self, status) -> set:
        return {run["id"] for run in run_list.page(self.connection, {"status": status})["runs"]}

    def test_running_gathers_the_runs_running_and_those_waiting(self):
        self.assertEqual(self.RUNNING, self.listed("running"))

    def test_needs_only_keeps_the_runs_waiting_for_a_decision(self):
        self.assertEqual(self.NEEDS, self.listed("needs"))

    def test_active_from_old_links_gathers_both(self):
        self.assertEqual(self.RUNNING | self.NEEDS, self.listed("active"))

    def test_the_engine_statuses_still_filter(self):
        self.assertEqual({"heal-21-9c0d"}, self.listed("waiting"))
        self.assertEqual(self.NEEDS, self.listed("escalated"))

    def test_the_band_and_the_facets_count_by_director_status(self):
        page = run_list.page(self.connection, {})
        self.assertEqual((5, 2), (page["active"]["running"], page["active"]["needs"]))
        self.assertEqual({"", "running", "needs", "parked", "done", "failed"}, set(page["facets"]["status"]))
        self.assertEqual((7, 5, 2), tuple(page["facets"]["status"][key] for key in ("", "running", "needs")))


class WorkersOfAMissionTest(_SevenRuns):
    """C3: the programme of a mission says who holds the run of each line."""

    def test_the_building_runs_and_the_programme_lines_carry_their_worker(self):
        with closing(sqlite3.connect(self.path)) as base, base:
            base.execute("INSERT INTO missions(id, project, milestone, status) VALUES ('v1', ?, 'v1', 'active')", (PROJECT,))
            base.execute("UPDATE runs SET mission = 'v1' WHERE id = 'build-73-3ae2'")
        mission, = server.missions(self.connection)
        reviewer = {"kind": "agent", "role": "reviewer"}
        self.assertEqual([reviewer], [run["worker"] for run in mission["phases"]["building"]])
        self.assertEqual([reviewer], [row["worker"] for row in mission["programme"]])
        self.assertNotIn("state_json", mission["runs"][0])

    def test_the_outcome_of_a_shaping_says_it_too(self):
        self.add("shape-1-0007", "shape", "shaping", None, "publish", "done")
        context = {"drafts": [{"key": "a", "title": "A"}], "published": {"a": 73}}
        with closing(sqlite3.connect(self.path)) as base, base:
            base.execute("UPDATE runs SET state_json = ? WHERE id = 'shape-1-0007'", (json.dumps({"context": context}),))
        row, = server.run_detail(self.connection, "shape-1-0007")["outcome"]
        self.assertEqual({"kind": "agent", "role": "reviewer"}, row["worker"])


if __name__ == "__main__":
    unittest.main()
