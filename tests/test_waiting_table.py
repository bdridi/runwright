"""#194: under the live runs, the table "Ready, waiting to start". The page runs in `node` (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, _labels, _play, _words

MURPHY, TETHER = "acme/bakery", "acme/tether"


def _row(project: str, issue: int, title: str, workflow: str) -> dict:
    return {"project": project, "issue": issue, "title": title, "workflow": workflow,
            "url": f"https://github.com/{project}/issues/{issue}"}


WAITING = [_row(MURPHY, 12, "Retry the upload", "build"), _row(MURPHY, 9, "Fix the <b> tag", "heal"),
           _row(TETHER, 3, "Dark mode", "strict-quick")]


def _page(waiting: list | None, choose: str = "all") -> str:
    """The HTML of the overview of this project (or of all), with this queue."""
    return _play(f"project = '{choose}'; return overviewPage();", {**EMPTY_OVERVIEW, "waiting": waiting})


def _section(html: str, title: str = "Ready, waiting to start") -> str:
    return re.search(rf"<section><h3>{title}</h3>(.*?)</section>", html, re.S).group(1)


def _lines(html: str) -> list[list[str]]:
    """The cells read of each row of the table."""
    return [_labels(row, "td") for row in re.findall(r"<tr>\s*(<td.*?)</tr>", _section(html), re.S)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OverviewTableTest(unittest.TestCase):
    """C1: the overview."""

    def test_the_table_follows_the_live_runs(self):
        titles = _labels(_page(WAITING), "h3")
        self.assertEqual(titles[titles.index("Live runs") + 1], "Ready, waiting to start")

    def test_its_columns(self):
        self.assertEqual(_labels(_section(_page(WAITING)), "th"), ["Project", "Issue", "Title", "Workflow"])

    def test_one_row_per_issue_in_the_received_order(self):
        self.assertEqual(_lines(_page(WAITING)), [
            [MURPHY, "#12", "Retry the upload", "build"], [MURPHY, "#9", "Fix the &lt;b&gt; tag", "heal"],
            [TETHER, "#3", "Dark mode", "strict-quick"]])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ProjectTableTest(unittest.TestCase):
    """C2: the page of a project."""

    def test_only_the_issues_of_the_project(self):
        self.assertEqual([line[1] for line in _lines(_page(WAITING, MURPHY))], ["#12", "#9"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NothingOrUnknownTest(unittest.TestCase):
    """C3: nothing waits, or we do not know."""

    def read(self, html: str) -> str:
        return _words(_section(html))

    def test_an_empty_queue_is_said_in_one_line_without_a_table(self):
        html = _page([])
        self.assertEqual(self.read(html), "Nothing is waiting to start")
        self.assertNotIn("<table", _section(html))

    def test_a_project_without_a_waiting_issue(self):
        self.assertEqual(self.read(_page(WAITING, "acme/shop")), "Nothing is waiting to start")

    def test_without_a_snapshot_the_queue_is_not_said_empty(self):
        for choose in ("all", MURPHY):
            self.assertEqual(self.read(_page(None, choose)), "Queue not read yet")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class IssueLinkTest(unittest.TestCase):
    """C4: the number opens the issue on GitHub."""

    def test_each_number_is_a_link_to_the_issue_url_in_a_new_tab(self):
        links = re.findall(r'<a class="iss" href="([^"]+)" target="_blank" rel="noopener"', _section(_page(WAITING)))
        self.assertEqual(links, [row["url"] for row in WAITING])

    def test_a_row_without_a_url_keeps_a_link_to_the_issue(self):
        html = _page([{**WAITING[0], "url": ""}])
        self.assertIn(f'href="https://github.com/{MURPHY}/issues/12"', _section(html))
