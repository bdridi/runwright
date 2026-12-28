"""The runs with choices on the dashboard page: the mark of a line and of a run's page, the "With choices" filter."""

import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from runwright.dashboard import demo, run_list

from tests.test_dashboard_english import _labels, _play, _words

COMMENT = "https://github.com/acme/app/issues/41#issuecomment-7"


def _run(status="done", by=None):
    """A run as `/api/runs` and `/api/run/<id>` give it; `by` None: nothing listed."""
    return {"id": "build-41", "workflow": "build", "family": "building", "project": "acme/app", "issue": 41,
            "title": "Wishlist page", "node": "merge", "status": status, "started_at": "2026-01-01T10:00:00+00:00",
            "updated_at": "2026-01-01T11:00:00+00:00", "choices": by and {"url": COMMENT, "by": by}}


def _line(run) -> str:
    return _play("return workflowsTable(given.data);", data=[run])


def _run_page(run) -> str:
    detail = {"run": run, "events": [], "repos": [], "issue_cost": None, "costs": [], "reports": [], "flow": None}
    return _play("tab = 'timeline'; return runPage();", data=detail)


def _marks(html) -> list[str]:
    return re.findall(r'<a class="chmark".*?</a>', html, re.S)


def _list_page(total=0, holding=0, filters="{}", runs=()) -> str:
    """The Workflows page on a scope of 12 runs, `total` of them passing the filters, `holding` with choices."""
    data = {"scope": {"project": "", "runs": 12}, "active": {"running": 0, "needs": 0, "families": []},
            "facets": {"status": {key: total for key in ("", "running", "needs", "parked", "done", "failed")},
                       "family": [], "workflow": [], "choices": holding},
            "total": total, "page": 1, "per_page": 10, "runs": list(runs)}
    return _play(f"Object.assign(F, {filters}); return workflowsPage();", data=data)


def _chip(html) -> str:
    return re.search(r'<button class="chtoggle".*?</button>', html, re.S).group()


class DemonstrationTest(unittest.TestCase):
    def test_the_demonstration_database_holds_two_runs_with_choices(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "demo.db")
            demo.seed(path)
            with closing(sqlite3.connect(path)) as connection:
                connection.row_factory = sqlite3.Row
                found = run_list.page(connection, {"choices": "1"})
        self.assertEqual(2, found["total"])


if __name__ == "__main__":
    unittest.main()
