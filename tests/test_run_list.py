"""The list of the Workflows page (`dashboard/run_list.py`), on the two fictitious states of the page."""

import importlib.util
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import run_list

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "workflows_page_states.py"
ACTIVE = ("running", "waiting", "escalated")


def _fixture():
    spec = importlib.util.spec_from_file_location("workflows_page_states", FIXTURE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _SeededBase(unittest.TestCase):
    """A database on file, read back as the server reads it: `mode=ro`, named rows."""

    state = "busy-machine"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "runwright.db"
        self.fill()
        self.connection = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def fill(self):
        _fixture().seed(str(self.path), self.state)

    def page(self, **query):
        return run_list.page(self.connection, {key: str(value) for key, value in query.items()})


class ScopeTest(_SeededBase):
    def test_all_projects_a_page_of_ten_the_active_first(self):
        answer = self.page()
        self.assertEqual({"project": "", "runs": 24}, answer["scope"])
        self.assertEqual((24, 1, 10, 10), (answer["total"], answer["page"], answer["per_page"], len(answer["runs"])))
        self.assertEqual([True] * 7 + [False] * 3, [run["status"] in ACTIVE for run in answer["runs"]])

    def test_active_then_finished_each_from_most_recent_to_oldest(self):
        runs = self.page(per_page=100)["runs"]
        for part in (runs[:7], runs[7:]):
            started = [run["started_at"] for run in part]
            self.assertEqual(sorted(started, reverse=True), started)

    def test_the_last_page_carries_the_rest_and_a_page_beyond_leads_back_to_it(self):
        self.assertEqual(4, len(self.page(page=3)["runs"]))
        beyond = self.page(page=9)
        self.assertEqual((3, 4), (beyond["page"], len(beyond["runs"])))

    def test_a_project_only_shows_its_runs(self):
        answer = self.page(project="acme/orchard", per_page=100)
        self.assertEqual({"project": "acme/orchard", "runs": 12}, answer["scope"])
        self.assertEqual(12, answer["total"])
        self.assertEqual({"acme/orchard"}, {run["project"] for run in answer["runs"]})

    def test_a_workflow_filters_the_list_without_touching_the_scope(self):
        answer = self.page(workflow="heal", per_page=100)
        self.assertEqual(24, answer["scope"]["runs"])
        self.assertEqual({"heal"}, {run["workflow"] for run in answer["runs"]})
        self.assertEqual(len(answer["runs"]), answer["total"])

    def test_each_row_carries_its_cost(self):
        run = self.page()["runs"][0]
        self.assertEqual(1, run["priced"])
        self.assertGreater(run["cost_usd"], 0)

    def test_an_unreadable_page_returns_the_first_and_the_size_is_capped(self):
        answer = self.page(page="x", per_page=100000)
        self.assertEqual((1, 100), (answer["page"], answer["per_page"]))


class SearchTest(_SeededBase):
    def found(self, q):
        return [(run["issue"], run["title"]) for run in self.page(q=q)["runs"]]

    def test_each_row_carries_its_issue_title_and_none_for_a_request(self):
        runs = self.page(per_page=100)["runs"]
        self.assertIn((212, "Offline sync for notes"), [(run["issue"], run["title"]) for run in runs])
        self.assertEqual({None}, {run["title"] for run in runs if run["issue"] is None})

    def test_the_search_finds_by_issue_number_by_title_and_by_id(self):
        expected = [(212, "Offline sync for notes")]
        run_id = self.page(q="#212")["runs"][0]["id"]
        for q in ("#212", "offline sync", run_id):
            self.assertEqual(expected, self.found(q), q)

    def test_the_search_finds_a_request_by_its_text(self):
        self.assertEqual(["Collector drafts"], [run["request"] for run in self.page(q="collector dr")["runs"]])

    def test_the_like_wildcards_are_taken_literally(self):
        for q in ("%", "_", "\\"):
            self.assertEqual(0, self.page(q=q)["total"], q)


class ActiveBandTest(_SeededBase):
    def test_what_waits_then_the_lanes_taken_by_family_shaping_first_then_by_workflow(self):
        active = self.page()["active"]
        self.assertEqual(1, active["needs"])
        self.assertEqual([("shaping", 3, [("frame", 1), ("qualify", 1), ("shape", 1)]),
                          ("building", 4, [("build", 2), ("heal", 1), ("quick", 1)])],
                         [(family["family"], family["runs"], [(w["workflow"], w["runs"]) for w in family["workflows"]])
                          for family in active["families"]])

    def test_the_filters_do_not_change_the_band(self):
        self.assertEqual(self.page()["active"], self.page(status="done", family="building", q="zzz")["active"])

    def test_the_band_follows_the_scope(self):
        active = self.page(project="bdridi/lephare")["active"]
        self.assertEqual((0, 1), (active["needs"], sum(family["runs"] for family in active["families"])))


class QuietMachineTest(_SeededBase):
    state = "quiet-machine"

    def test_nothing_is_running(self):
        self.assertEqual({"needs": 0, "families": []}, self.page()["active"])


class FacetsTest(_SeededBase):
    def workflows(self, **query):
        return {line["workflow"]: line["runs"] for line in self.page(**query)["facets"]["workflow"]}

    def families(self, **query):
        return [(line["family"], line["runs"]) for line in self.page(**query)["facets"]["family"]]

    def test_without_a_filter_the_counts_cover_the_whole_scope_and_not_the_page(self):
        facets = self.page()["facets"]
        self.assertEqual({"": 24, "running": 6, "needs": 1, "parked": 1, "done": 14, "failed": 2}, facets["status"])
        self.assertEqual(24, sum(self.workflows().values()))

    def test_the_status_ignores_its_own_filter_and_applies_the_others(self):
        counts = self.page(status="done", family="shaping")["facets"]["status"]
        self.assertEqual(self.page(family="shaping")["total"], counts[""])
        self.assertEqual((3, 0), (counts["running"], counts["needs"]))

    def test_the_family_ignores_the_chosen_family_and_keeps_the_families_without_a_run(self):
        self.assertEqual([("shaping", 3), ("building", 4)], self.families(status="active", family="building"))
        self.assertEqual([("shaping", 0), ("building", 0)], self.families(q="zzz"))

    def test_active_and_building_only_list_the_building_workflows(self):
        found = self.workflows(status="active", family="building", workflow="heal")
        self.assertEqual({"build": 2, "heal": 1, "quick": 1, "strict-quick": 0}, found)

    def test_the_workflows_are_ordered_by_family_shaping_first(self):
        lines = self.page()["facets"]["workflow"]
        self.assertEqual(["shaping"] * 3 + ["building"] * 4, [line["family"] for line in lines])

    def test_the_counts_follow_the_project(self):
        facets = self.page(project="acme/orchard")["facets"]
        self.assertEqual(12, facets["status"][""])
        self.assertEqual(12, sum(line["runs"] for line in facets["family"]))


class LargeBaseTest(_SeededBase):
    def fill(self):
        SqliteStore(str(self.path)).close()
        with closing(sqlite3.connect(self.path)) as base, base:
            base.executemany("INSERT INTO runs(id, workflow, family, project, status, started_at) "
                             "VALUES (?, 'build', 'building', 'acme/app', 'done', '2026-01-01T10:00:00')",
                             [(f"r{number:04}",) for number in range(5000)])

    def test_five_thousand_runs_only_return_ten(self):
        answer = self.page()
        self.assertEqual((10, 5000), (len(answer["runs"]), answer["total"]))


COMMENT = "https://github.com/acme/app/issues/41#issuecomment-7"
CHOICES = {"url": COMMENT, "by": {"product": 3}}


def _add_run(base, run_id, started_at, status="done", project="acme/app", context=None):
    state = None if context is None else json.dumps({"context": context})
    base.execute("INSERT INTO runs(id, workflow, family, project, status, started_at, state_json) "
                 "VALUES (?, 'build', 'building', ?, ?, ?, ?)", (run_id, project, status, started_at, state))


class ChoicesOfTheRowsTest(_SeededBase):
    def fill(self):
        SqliteStore(str(self.path)).close()
        with closing(sqlite3.connect(self.path)) as base, base:
            _add_run(base, "listed", "2026-01-04T10:00:00", context={"choices": CHOICES})
            _add_run(base, "none", "2026-01-03T10:00:00", context={})
            _add_run(base, "old", "2026-01-02T10:00:00")

    def test_a_row_carries_the_choices_listed_on_its_issue_and_null_without_any(self):
        found = {run["id"]: run["choices"] for run in self.page()["runs"]}
        self.assertEqual({"listed": CHOICES, "none": None, "old": None}, found)


class WithChoicesFilterTest(_SeededBase):
    """Twelve done runs, two of them with choices (`r03` and `r09`), one of these in another project."""

    def fill(self):
        SqliteStore(str(self.path)).close()
        with closing(sqlite3.connect(self.path)) as base, base:
            for number in range(1, 13):
                context = {"choices": CHOICES} if number in (3, 9) else {}
                project = "acme/other" if number == 3 else "acme/app"
                _add_run(base, f"r{number:02}", f"2026-01-{number:02}T10:00:00", project=project, context=context)

    def listed(self, **query):
        return [run["id"] for run in self.page(**query)["runs"]]

    def test_only_the_runs_with_choices_the_most_recent_first(self):
        self.assertEqual(["r09", "r03"], self.listed(choices=1))
        self.assertEqual(2, self.page(choices=1)["total"])

    def test_the_live_ones_come_first(self):
        with closing(sqlite3.connect(self.path)) as base, base:
            _add_run(base, "live", "2026-01-01T09:00:00", status="waiting", context={"choices": CHOICES})
        self.assertEqual(["live", "r09", "r03"], self.listed(choices=1))

    def test_it_combines_with_a_project_and_a_status(self):
        self.assertEqual(["r09"], self.listed(choices=1, project="acme/app", status="done"))
        self.assertEqual([], self.listed(choices=1, status="failed"))

    def test_it_is_paginated(self):
        answer = self.page(choices=1, per_page=1, page=2)
        self.assertEqual((2, ["r03"]), (answer["total"], [run["id"] for run in answer["runs"]]))

    def test_its_count_applies_every_other_filter_but_not_itself(self):
        self.assertEqual(2, self.page()["facets"]["choices"])
        self.assertEqual(2, self.page(choices=1)["facets"]["choices"])
        self.assertEqual(1, self.page(project="acme/app")["facets"]["choices"])
        self.assertEqual(0, self.page(status="failed")["facets"]["choices"])

    def test_the_other_counts_apply_it(self):
        self.assertEqual(2, self.page(choices=1)["facets"]["status"]["done"])
