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
class KeyedByProjectAndIssueTest(_Issue136):
    """C3: the key is (project, issue)."""

    def setUp(self):
        super().setUp()
        self.add("build-136-9999", costs={"developer": 5.0}, project=OTHER)


    def test_a_run_without_an_issue_has_no_block(self):
        self.add("shape-req-1bd5", "shape", "shaping", "frame", costs={"director": 1.07}, issue=None)
        self.add("shape-req-2ce6", "shape", "shaping", "frame", costs={"director": 2.0}, issue=None)
        self.assertIsNone(server.run_detail(self.connection, "shape-req-1bd5")["issue_cost"])
        page = self.page("shape-req-1bd5")
        self.assertEqual("", _block(page))
        self.assertNotIn("Issue #", page)


if __name__ == "__main__":
    unittest.main()
