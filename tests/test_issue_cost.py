"""#146: what an issue cost, all its runs together, by role, on the page of a run. The page runs in `node`, as for
English (#139)."""

import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import demo, server
from tests.test_dashboard_english import _labels, _play, _words

PROJECT, OTHER = "acme/runwright", "acme/tether"  # not in the registry: their workflows are the built-in ones
CURRENT = "strict-quick-136-fc2f"

THREE = [  # id, workflow, family, node, status, how long ago (minutes), costs by role
    ("shape-136-a1b2", "shape", "shaping", "publish", "done", 1800,
     {"product": 0.85, "architect": 0.45, "captain": 0.10}),
    ("heal-136-c3d4", "heal", "building", "cleanup", "failed", 180,
     {"diagnoser": 0.30, "developer": 0.70, "reviewer": 0.25, "captain": 0.10}),
    (CURRENT, "strict-quick", "building", "wait_ci", "escalated", 36,
     {"architect": 0.85, "developer": 1.75, "reviewer": 0.80, "captain": 0.25}),
]


class _Base(unittest.TestCase):
    """An empty database with the schema of the real store, read back as the server reads it: `mode=ro`, named rows."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "runwright.db"
        SqliteStore(str(self.path)).close()
        self.connection = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        self.connection.row_factory = sqlite3.Row
        self.addCleanup(self.connection.close)

    def add(self, run_id, workflow="build", family="building", node="code", status="done", ago=10, costs=None,
            project=PROJECT, issue=136):
        with closing(sqlite3.connect(self.path)) as base, base:
            demo._run(base, demo._Clock(), run_id, workflow, family, project, issue, None, status, node, ago,
                      [("node_started", node, {}, ago)], [])
        self.spend(run_id, costs or {}, run_id=run_id)

    def spend(self, source, costs, **attribution):
        """The cost lines of a session log, noted as the monitor notes them."""
        store = SqliteStore(str(self.path))
        store.replace_costs(source, [{"role": role, "usd": usd, "model": "m", "tokens_in": 1, "tokens_out": 1,
                                      "cache_read": 1, "cache_write": 1, "responses": 1, **attribution}
                                     for role, usd in costs.items()])
        store.close()

    def page(self, run_id=CURRENT) -> str:
        return _play("return runPage();", data=server.run_detail(self.connection, run_id))


class _Issue136(_Base):
    """The three runs of issue #136 of the criteria, and a first-mate session attached to no run."""

    def setUp(self):
        super().setUp()
        for run in THREE:
            self.add(*run)
        self.spend("first-mate-session", {"first-mate": 9.99}, agent="first-mate")


def _block(page: str) -> str:
    """The block of the issue cost on the page of a run; empty when it has none."""
    found = re.search(r'<div class="card icost">.*?<div class="ic-runs">.*?</div></div>', page, re.S)
    return found.group() if found else ""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BlockTest(_Issue136):
    """C1: the block."""

    def test_the_title_gives_the_total_of_the_issue_and_the_number_of_its_runs(self):
        self.assertEqual("Issue #136 · $6.40 across 3 runs", _labels(_block(self.page()), "b")[0])

    def test_the_legend_gives_each_role_its_amount_and_share(self):
        self.assertEqual(["product $0.85 · 13%", "architect $1.30 · 20%", "developer $2.45 · 38%",
                          "reviewer $1.05 · 16%", "diagnoser $0.30 · 5%", "steering $0.45 · 7%"],
                         _labels(_block(self.page()), "li"))

    def test_the_bar_has_one_segment_per_role_at_its_width(self):
        widths = re.findall(r'<i style="--c:var\((--\w+)\);width:([\d.]+)%"', _block(self.page()))
        self.assertEqual(["--product", "--architect", "--developer", "--reviewer", "--diagnoser", "--steering"],
                         [color for color, _ in widths])
        self.assertAlmostEqual(100, sum(float(width) for _, width in widths))

    def test_a_role_without_spend_keeps_its_greyed_line_without_share_or_segment(self):
        self.add("build-7-0001", costs={"developer": 1.0}, issue=7)
        block = _block(self.page("build-7-0001"))
        self.assertEqual("steering $0.00", _labels(block, "li")[-1])
        self.assertEqual(5, block.count('<li class="zero"'))
        self.assertEqual(1, block.count("width:"))

    def test_a_role_outside_the_six_has_its_line_after_them(self):
        self.add("build-7-0001", costs={"developer": 1.0, "director": 3.0, "": 1.0}, issue=7)
        lines = _labels(_block(self.page("build-7-0001")), "li")
        self.assertEqual(["no role $1.00 · 20%", "director $3.00 · 60%"], lines[6:])

    def test_the_figure_of_the_run_is_told_apart_from_the_issue_one(self):
        self.assertIn("Cost of this run $3.65", _words(self.page()))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ChipsTest(_Issue136):
    """C2: a chip per run."""

    def chips(self, run_id=CURRENT) -> list[tuple[str, str, str]]:
        """Each chip: its class, its address, what is read in it."""
        found = re.findall(r'<a class="([^"]*)" href="([^"]*)"[^>]*>(.*?)</a>', _block(self.page(run_id)), re.S)
        return [(marked, address, _words(inside)) for marked, address, inside in found]

    def test_each_run_says_its_workflow_cost_and_status_the_most_recent_first(self):
        self.assertEqual(["strict-quick $3.65 Needs a decision", "heal $1.35 Failed", "shape $1.40 Done"],
                         [words for _, _, words in self.chips()])

    def test_only_the_chip_of_the_displayed_run_is_marked(self):
        self.assertEqual(["here", "", ""], [marked for marked, _, _ in self.chips()])
        self.assertEqual(["", "here", ""], [marked for marked, _, _ in self.chips("heal-136-c3d4")])

    def test_each_chip_opens_the_page_of_its_run(self):
        self.assertEqual([f"#/run/{CURRENT}", "#/run/heal-136-c3d4", "#/run/shape-136-a1b2"],
                         [address for _, address, _ in self.chips()])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class KeyedByProjectAndIssueTest(_Issue136):
    """C3: the key is (project, issue)."""

    def setUp(self):
        super().setUp()
        self.add("build-136-9999", costs={"developer": 5.0}, project=OTHER)

    def test_each_project_only_sums_its_runs(self):
        self.assertEqual("Issue #136 · $6.40 across 3 runs", _labels(_block(self.page()), "b")[0])
        self.assertEqual("Issue #136 · $5.00 across 1 run", _labels(_block(self.page("build-136-9999")), "b")[0])
        self.assertNotIn("build-136-9999", _block(self.page()))

    def test_a_run_without_an_issue_has_no_block(self):
        self.add("shape-req-1bd5", "shape", "shaping", "frame", costs={"director": 1.07}, issue=None)
        self.add("shape-req-2ce6", "shape", "shaping", "frame", costs={"director": 2.0}, issue=None)
        self.assertIsNone(server.run_detail(self.connection, "shape-req-1bd5")["issue_cost"])
        page = self.page("shape-req-1bd5")
        self.assertEqual("", _block(page))
        self.assertNotIn("Issue #", page)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class UnpricedTest(_Base):
    """C4: the costs without a price."""

    def setUp(self):
        super().setUp()
        self.add("shape-136-a1b2", "shape", "shaping", "publish", ago=300, costs={"product": 1.40})
        self.add("heal-136-c3d4", "heal", node="cleanup", status="failed", ago=200, costs={"developer": None})
        self.add(CURRENT, "strict-quick", node="wait_ci", status="escalated", ago=100,
                 costs={"developer": 2.40, "reviewer": 1.00})

    def tab(self, run_id) -> str:
        return _play("return costTab(given.data);", data=server.run_detail(self.connection, run_id))

    def test_the_title_says_how_many_runs_have_a_price(self):
        self.assertEqual("Issue #136 · $4.80 · 2 of 3 priced", _labels(_block(self.page()), "b")[0])

    def test_the_chip_of_a_run_without_a_price_says_so(self):
        chips = [_words(inside) for inside in re.findall(r"<a [^>]*>(.*?)</a>", _block(self.page()), re.S)]
        self.assertEqual(["strict-quick $3.40 Needs a decision", "heal not priced Failed", "shape $1.40 Done"], chips)

    def test_the_cost_tab_gives_the_breakdown_of_the_run_alone(self):
        tab = self.tab(CURRENT)
        self.assertEqual(["This run by role"], _labels(tab, "h3"))
        self.assertEqual(["product $0.00", "architect $0.00", "developer $2.40 · 71%", "reviewer $1.00 · 29%",
                          "diagnoser $0.00", "steering $0.00"], _labels(tab, "li"))
        self.assertIn("Total · API-rate equivalent $3.40", _words(tab))

    def test_a_run_without_a_price_has_no_zero_breakdown(self):
        tab = self.tab("heal-136-c3d4")
        self.assertEqual([], _labels(tab, "li"))
        self.assertIn("Total · API-rate equivalent —", _words(tab))


if __name__ == "__main__":
    unittest.main()
