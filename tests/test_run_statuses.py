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

@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BandAndRowsOfThePageTest(_SevenRuns):
    """C1: the Workflows page counts and names the runs in the director's words."""

    def workflows_page(self) -> str:
        return _play("return workflowsPage();", data=run_list.page(self.connection, {}))

    def status_cell(self, html, run_id) -> str:
        row = next(row for row in re.findall(r"<tr data-href.*?</tr>", html, re.S) if run_id in row)
        return _labels(row, "td")[4]

    def test_the_band_has_two_tiles_and_no_longer_speaks_of_waiting(self):
        tiles = re.search(r'<div class="lt-row">.*?</div>', self.workflows_page(), re.S).group()
        self.assertEqual(["5 Running", "2 Needs a decision"], _labels(tiles, "button"))
        self.assertNotIn("waiting", _words(tiles).lower())
        self.assertEqual(["status:running", "status:needs"], re.findall(r'data-wff="([^"]*)"', tiles))

    def test_each_row_says_who_works(self):
        page = self.workflows_page()
        self.assertEqual("Running reviewer at work", self.status_cell(page, "build-73-3ae2"))
        self.assertEqual("Running script · wait_ci", self.status_cell(page, "heal-21-9c0d"))
        self.assertEqual("Running architect at work", self.status_cell(page, "build-112-7a1e"))

    def test_the_live_runs_of_the_overview_say_it_too(self):
        table = _play("return rowsTable(given.data);", data=server.overview(self.connection)["live"])
        self.assertIn("Running reviewer at work", _words(table))

    def test_a_row_waiting_for_a_decision_says_who_holds_it(self):
        page = self.workflows_page()
        self.assertEqual("Needs a decision with you", self.status_cell(page, "strict-quick-136-fc2f"))
        self.assertEqual("Needs a decision · plan gate with you", self.status_cell(page, "build-44-b7f3"))

    def test_the_first_mate_and_the_captain_are_named(self):
        self.add("build-70-0005", "build", "building", 70, "proof", "escalated", {"cause": "proof.loop", "to": "first-mate"})
        self.add("build-71-0006", "build", "building", 71, "proof", "escalated", {"cause": "proof.loop", "to": "captain:p:m"})
        page = self.workflows_page()
        self.assertEqual("Needs a decision with the first-mate", self.status_cell(page, "build-70-0005"))
        self.assertEqual("Needs a decision with the captain", self.status_cell(page, "build-71-0006"))

    def test_the_card_of_an_escalation_says_the_gate_or_cause_and_who_holds_it(self):
        escalations = server.overview(self.connection)["escalations"]
        cards = _play("return Object.fromEntries(given.data.map(e => [e.run, escalationCard(e)]));", data=escalations)
        gate, cause = _words(cards["build-44-b7f3"]), _words(cards["strict-quick-136-fc2f"])
        self.assertTrue(gate.startswith("Needs a decision plan gate with you node plan_gate"), gate)
        self.assertTrue(cause.startswith("Needs a decision wait_ci.no_checks with you node wait_ci"), cause)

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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SameWordsEverywhereTest(_SevenRuns):
    """C3: the filters, the programme, the page of a run and the overview say the same words."""

    def step(self, state, worker=None, node="code") -> str:
        return _words(_play("return stepPill(given.data);", data={"state": state, "worker": worker, "node": node}))

    def test_the_status_filters(self):
        page = _play("return workflowsPage();", data=run_list.page(self.connection, {}))
        chips = re.search(r'<div class="stseg".*?</div>', page, re.S).group()
        self.assertEqual(["All 7", "Running 5", "Needs a decision 2", "Parked 0", "Done 0", "Failed 0"],
                         _labels(chips, "button"))

    def test_the_steps_of_a_mission(self):
        held = {"kind": "decision", "holder": "captain", "cause": "proof.loop"}
        gated = {"kind": "decision", "holder": "director", "cause": "gate.plan"}
        self.assertEqual("Needs a decision · with the captain", self.step("escalated", held))
        self.assertEqual("Needs a decision · plan gate · with you", self.step("escalated", gated))
        self.assertEqual("Running · script · wait_ci", self.step("waiting", {"kind": "script", "node": "wait_ci"}))
        self.assertEqual("Running · code", self.step("waiting"))

    def test_the_summary_of_a_mission(self):
        rows = [{"state": state} for state in ("running", "waiting", "escalated")]
        note = _play("return voyageNote({programme:given.data});", data=rows)
        self.assertEqual("2 running · 0 planned · 1 needs a decision", note)
        self.assertEqual("0 running · 0 planned · 2 need a decision", _play("return voyageNote({programme:given.data});", data=[rows[2]] * 2))

    def test_the_header_of_the_page_of_a_run(self):
        page = _play("return runPage();", data=server.run_detail(self.connection, "build-73-3ae2"))
        header = _words(re.search(r'<div class="pills">.*?</div>', page, re.S).group())
        self.assertTrue(header.startswith("Running reviewer at work"), header)

    def test_the_overview_and_the_sidebar(self):
        overview = server.overview(self.connection)
        shown = {**EMPTY_OVERVIEW, **{key: overview[key] for key in ("projects", "live", "escalations", "workflows")}}
        page, side = _play("paintSide(); return [overviewPage(), elements['all-projects'].innerHTML + elements.projects.innerHTML];", shown)
        self.assertIn("Overview 5 running · 2 need a decision", _words(page))
        self.assertIn("Needs a decision 2", _words(page))
        self.assertNotIn("escalation", _words(page).lower())
        self.assertIn("5 running · 2 need a decision", _words(side))

@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OldLinksTest(unittest.TestCase):
    """C4: a kept link opens the list filtered as it asks."""

    def opened(self, address) -> dict:
        """What the page keeps and asks the server when this address is opened."""
        return _play(f"""const urls = [];
            globalThis.history = {{replaceState:(state, title, url) => {{ location.hash = url; }}}};
            globalThis.fetch = url => {{ urls.push(url); return Promise.reject(new Error('no server')); }};
            location.hash = {json.dumps(address)};
            loadRoute();
            return {{filters:F, asked:urls, address:location.hash}};""")

    def test_a_workflow_and_its_active_runs(self):
        found = self.opened("#/wf/build?status=active")
        self.assertEqual({"status": "active", "family": "", "workflow": "build", "q": "", "choices": ""}, found["filters"])
        self.assertEqual(["/api/runs?project=&status=active&family=&workflow=build&q=&choices=&page=1"], found["asked"])
        self.assertEqual("#/wf", found["address"])

    def test_a_status_without_a_workflow(self):
        found = self.opened("#/wf?status=needs")
        self.assertEqual(("needs", ""), (found["filters"]["status"], found["filters"]["workflow"]))

    def test_an_old_link_without_a_filter_opens_its_workflow(self):
        found = self.opened("#/wf/heal")
        self.assertEqual(("", "heal"), (found["filters"]["status"], found["filters"]["workflow"]))

    def test_an_unknown_parameter_does_not_enter_the_filters(self):
        found = self.opened("#/wf?status=needs&page=9&toString=x")
        self.assertEqual({"status", "family", "workflow", "q", "choices"}, set(found["filters"]))


if __name__ == "__main__":
    unittest.main()
