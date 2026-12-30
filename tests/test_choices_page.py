"""The runs with choices on the dashboard page: the mark of a line and of a run's page, the "With choices" filter."""

import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path

from runwright.dashboard import demo, run_list

from tests.node_script import run_node
from tests.test_dashboard_english import EMPTY_OVERVIEW, FAKE_BROWSER, PAGE, _labels, _play, _words, _workflows_data

COMMENT = "https://github.com/acme/app/issues/41#issuecomment-7"

# What the whole page script needs besides FAKE_BROWSER: it keeps the listeners and the addresses read, answers nothing.
LISTENING_BROWSER = """
const listeners = {}, asked = [];
const window = {addEventListener() {}, scrollTo() {}};
const setInterval = () => 0;
const fetch = url => { asked.push(url); return new Promise(() => {}); };
document.addEventListener = (type, listener) => { (listeners[type] ||= []).push(listener); };
const bareElement = document.getElementById;
document.getElementById = id => Object.assign(bareElement(id),
  {hidden:true, addEventListener() {}, setAttribute() {}, contains:() => false, classList:{toggle() {}}});
"""


def _run(status="done", by=None):
    """A run as `/api/runs` and `/api/run/<id>` give it; `by` None: nothing listed."""
    return {"id": "build-41", "workflow": "build", "family": "building", "project": "acme/app", "issue": 41,
            "title": "Wishlist page", "node": "merge", "status": status, "started_at": "2026-01-01T10:00:00+00:00",
            "updated_at": "2026-01-01T11:00:00+00:00", "steps": [], "choices": by and {"url": COMMENT, "by": by}}


def _line(run) -> str:
    return _play("return runRow(given.data);", data=run)


def _run_page(run) -> str:
    detail = {"run": run, "state": {}, "events": [], "repos": [], "costs": [], "reports": [], "questions": [],
              "flow": {"start": "merge", "nodes": [{"name": "merge", "on": []}]}}
    return _play("return runPage('build-41');", data=detail)


def _list_page(total=0, holding=0, filters=None) -> str:
    """The Runs page, `total` runs passing the filters, `holding` of them with choices."""
    data = _workflows_data(total=total)
    data["facets"]["choices"] = holding
    return _play(f"Object.assign(FILTERS, {json.dumps(filters or {})}); return runsPage();", data=data)


def _asked_after_a_click_on(label: str, html: str, filters=None) -> list[str]:
    """The addresses the page reads when the director clicks the button of `html` whose text starts with `label`,
    `filters` being those already set."""
    buttons = re.findall(r"<button\b([^>]*)>(.*?)</button>", html, re.S)
    attributes = next((found for found, inside in buttons if _words(inside).startswith(label)), None)
    if attributes is None:
        raise AssertionError(f"no button {label!r} on the page: {_labels(html, 'button')}")
    dataset = dict(re.findall(r'data-([a-z]+)="([^"]*)"', attributes))
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.rindex("</script>")]
    click = f"""
OV = {json.dumps(EMPTY_OVERVIEW)}; location.hash = '#/factory/runs'; Object.assign(FILTERS, {json.dumps(filters or {})}); asked.length = 0;
const button = {{dataset:{json.dumps(dataset)}, closest:selector => selector === '[data-act]' ? button : null}};
for (const listener of listeners.click) listener({{target:button, preventDefault() {{}}}});
process.stdout.write(JSON.stringify(asked));"""
    done = run_node("\n".join([FAKE_BROWSER, LISTENING_BROWSER, script, click]), capture_output=True, text=True, timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class _Links(HTMLParser):
    """The links of an HTML: address, text, and whether the link sits inside another one, which a browser breaks up."""

    def __init__(self, html):
        super().__init__()
        self.links, self._open = [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._open.append({"href": dict(attrs).get("href"), "text": "", "nested": bool(self._open)})
            self.links.append(self._open[-1])

    def handle_data(self, data):
        for link in self._open:
            link["text"] += data

    def handle_endtag(self, tag):
        if tag == "a":
            self._open.pop()


def _comment_links(html) -> list[tuple]:
    return [(link["text"].strip(), link["nested"]) for link in _Links(html).links if link["href"] == COMMENT]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ChoicesMarkTest(unittest.TestCase):
    """The mark, on the line of a run and on its page: @choices-on-finished-runs-C1 @choices-on-finished-runs-C2
    @choices-on-finished-runs-C3."""

    def test_the_line_of_a_run_says_how_many_choices_and_by_whom(self):
        self.assertIn("3 choices by product", _words(_line(_run(by={"product": 3}))))

    def test_the_page_of_a_run_says_how_many_choices_and_by_whom(self):
        self.assertIn("3 choices by product", _words(_run_page(_run(by={"product": 3}))))

    def test_a_run_waiting_at_its_merge_gate_says_it_too(self):
        self.assertIn("2 choices by product", _words(_line(_run("escalated", {"product": 2}))))

    def test_the_mark_reads_for_every_mix_of_authors(self):
        for by, expected in (
                ({"product": 1}, "1 choice by product"),
                ({"director": 1}, "1 choice by director"),
                ({"architect": 2}, "2 choices by architect"),
                ({"product": 2, "director": 1}, "3 choices, 2 by product"),
                ({"architect": 1, "product": 2}, "3 choices, 2 by product, 1 by architect"),
                ({"product": 2, "architect": 1, "director": 1}, "4 choices, 2 by product, 1 by architect"),
                ({"first-mate": 1, "architect": 1}, "2 choices, 1 by architect, 1 by first-mate")):
            with self.subTest(expected):
                self.assertEqual([expected], [text for text, _ in _comment_links(_run_page(_run(by=by)))])

    def test_the_mark_of_a_line_opens_the_comment_from_outside_the_link_to_the_run(self):
        self.assertEqual([("3 choices by product", False)], _comment_links(_line(_run(by={"product": 3}))))

    def test_a_run_without_choices_shows_no_mark(self):
        for html in (_line(_run()), _run_page(_run())):
            self.assertNotIn("choice", _words(html).lower())


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WithChoicesFilterTest(unittest.TestCase):
    """The "With choices" filter of the Runs page: @choices-on-finished-runs-C4."""

    def test_the_filter_shows_how_many_runs_hold_choices(self):
        self.assertIn("With choices 2", _labels(_list_page(total=12, holding=2), "button"))

    def test_a_click_on_the_filter_asks_for_the_runs_with_choices_only(self):
        (asked,) = _asked_after_a_click_on("With choices", _list_page(total=12, holding=2))
        self.assertIn("choices=1", asked)

    def test_a_second_click_on_the_filter_asks_for_every_run_again(self):
        filters = {"choices": "1"}
        (asked,) = _asked_after_a_click_on("With choices", _list_page(total=2, holding=2, filters=filters), filters)
        self.assertNotIn("choices", asked)

    def test_the_reset_clears_the_filter(self):
        filters = {"choices": "1"}
        (asked,) = _asked_after_a_click_on("Reset filters", _list_page(total=2, holding=2, filters=filters), filters)
        self.assertNotIn("choices", asked)

    def test_the_reset_is_offered_when_it_is_the_only_filter(self):
        self.assertNotRegex(_list_page(filters={"choices": "1"}), r'data-act="reset"[^>]* disabled')

    def test_an_empty_list_says_that_no_run_holds_choices_when_it_is_the_only_filter(self):
        self.assertIn("No run holds choices to read", _words(_list_page(filters={"choices": "1"})))

    def test_an_empty_list_under_another_filter_too_says_that_no_run_matches(self):
        words = _words(_list_page(filters={"choices": "1", "status": "failed"}))
        self.assertIn("No run matches these filters.", words)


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
