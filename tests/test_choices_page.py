"""The runs with choices on the dashboard page: the mark of a line and of a run's page, the "With choices" filter."""

import re
import shutil
import unittest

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


if __name__ == "__main__":
    unittest.main()
