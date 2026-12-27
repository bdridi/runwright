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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ChoicesMarkTest(unittest.TestCase):
    def assert_reads(self, text, by, status="done"):
        for html in (_line(_run(status, by)), _run_page(_run(status, by))):
            self.assertEqual([text], [_words(mark) for mark in _marks(html)])

    def test_the_choices_of_one_author_name_them(self):
        self.assert_reads("3 choices by product", {"product": 3})
        self.assert_reads("1 choice by product", {"product": 1})
        self.assert_reads("1 choice by director", {"director": 1})
        self.assert_reads("2 choices by architect", {"architect": 2})

    def test_several_authors_give_the_total_then_each_share_but_the_directors(self):
        self.assert_reads("3 choices, 2 by product", {"director": 1, "product": 2})
        self.assert_reads("4 choices, 2 by product, 1 by architect", {"director": 1, "architect": 1, "product": 2})
        self.assert_reads("2 choices, 1 by first-mate, 1 by captain", {"captain": 1, "first-mate": 1})

    def test_a_run_waiting_at_its_merge_gate_says_it_too(self):
        self.assert_reads("2 choices by product", {"product": 2}, status="escalated")

    def test_the_mark_opens_the_comment_in_a_new_tab(self):
        for html in (_line(_run(by={"product": 1})), _run_page(_run(by={"product": 1}))):
            mark, = _marks(html)
            self.assertIn(f'href="{COMMENT}" target="_blank" rel="noopener"', mark)

    def test_the_mark_of_a_line_is_under_the_item(self):
        item = re.search(r'<td class="el">.*?</td>', _line(_run(by={"product": 1})), re.S).group()
        self.assertEqual(1, len(_marks(item)))

    def test_the_mark_of_a_runs_page_is_in_its_pills(self):
        pills = re.search(r'<div class="pills">.*?</div>', _run_page(_run(by={"product": 1})), re.S).group()
        self.assertEqual(1, len(_marks(pills)))

    def test_a_run_without_choices_shows_nothing(self):
        for html in (_line(_run()), _run_page(_run())):
            self.assertEqual([], _marks(html))
            self.assertNotIn("choice", _words(html))

def _list_page(total=0, holding=0, filters="{}", runs=()) -> str:
    """The Workflows page on a scope of 12 runs, `total` of them passing the filters, `holding` with choices."""
    data = {"scope": {"project": "", "runs": 12}, "active": {"running": 0, "needs": 0, "families": []},
            "facets": {"status": {key: total for key in ("", "running", "needs", "parked", "done", "failed")},
                       "family": [], "workflow": [], "choices": holding},
            "total": total, "page": 1, "per_page": 10, "runs": list(runs)}
    return _play(f"Object.assign(F, {filters}); return workflowsPage();", data=data)


def _chip(html) -> str:
    return re.search(r'<button class="chtoggle".*?</button>', html, re.S).group()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WithChoicesChipTest(unittest.TestCase):
    def test_the_chip_shows_how_many_runs_hold_choices(self):
        chip = _chip(_list_page(total=12, holding=2))
        self.assertEqual("With choices 2", _words(chip))
        self.assertIn('aria-pressed="false"', chip)

    def test_the_chip_is_pressed_while_the_list_keeps_only_the_runs_with_choices(self):
        self.assertIn('aria-pressed="true"', _chip(_list_page(total=2, holding=2, filters="{choices:'1'}")))

    def test_a_click_adds_the_filter_to_the_others_and_a_second_one_takes_it_away(self):
        queries = _play("""location.hash = '#/wf'; globalThis.fetch = () => new Promise(() => {}); F.status = 'done';
            const click = () => { applyFilter('choices', ''); return Object.fromEntries(runsQuery()); };
            return [click(), click()];""")
        self.assertEqual([("done", "1"), ("done", "")], [(query["status"], query["choices"]) for query in queries])

    def test_reset_clears_it(self):
        self.assertEqual("", _play("F.choices = '1'; clearFilters(); return F.choices;"))
        self.assertIn('class="reset on"', _list_page(total=2, holding=2, filters="{choices:'1'}"))

    def test_without_any_run_with_choices_and_no_other_filter_the_list_says_so(self):
        page = _list_page(filters="{choices:'1'}")
        self.assertIn("No run holds choices to read", _words(page))
        self.assertNotIn("No run matches", _words(page))

    def test_with_another_filter_the_empty_list_blames_the_filters(self):
        page = _list_page(filters="{choices:'1', status:'failed'}")
        self.assertIn("No run matches the filters.", _words(page))
        self.assertNotIn("No run holds choices to read", _words(page))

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
