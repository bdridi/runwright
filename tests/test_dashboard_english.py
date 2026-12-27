"""#139: the dashboard speaks English. The pages are JavaScript: we load the page script in `node` (present on the CI),
in front of a fake document, and read the HTML it paints; without `node`, these tests are skipped."""

import json
import os
import re
import shutil
import unittest
from pathlib import Path

from tests.node_script import run_node

PAGE = Path(__file__).resolve().parent.parent / "runwright" / "dashboard" / "index.html"

FAKE_BROWSER = """
const elements = {};
const document = {documentElement:{dataset:{}}, activeElement:null, querySelector:() => null, querySelectorAll:() => [],
  getElementById:id => elements[id] ||= {innerHTML:'', textContent:'', title:'', value:'', dataset:{}, clientWidth:900, focus() {}}};
let matchMedia = () => ({matches:false});
const location = {hash:''};
const history = {replaceState:(_s, _t, url) => { location.hash = url; }};
const localStorage = {getItem:() => '', setItem() {}};
"""

# A machine at rest: no run, no mission, no project.
EMPTY_OVERVIEW = {
    "projects": [], "agents": [], "live": [], "escalations": [], "workflows": [], "missions": [], "quota": None,
    "capacity": None, "dock": {"state": "sailing"}, "plugin_version": "1.0.0",
    "costs": {"usd": 0, "runs": 0, "priced": 0,
              "periods": {name: {"usd": 0, "piloting": 0} for name in ("today", "week", "month")}},
}


def _play(body: str, overview: dict | None = None, data: dict | None = None):
    """What `body` (the body of a function) returns, played after the page script, on this overview."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    given = "const given = JSON.parse(require('fs').readFileSync(0, 'utf8')); OV = given.overview; DATA = given.data;"
    play = f"process.stdout.write(JSON.stringify((() => {{ {body} }})()));"
    done = run_node("\n".join([FAKE_BROWSER, script, given, play]),
                    input=json.dumps({"overview": overview or EMPTY_OVERVIEW, "data": data}),
                    capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def _words(html: str) -> str:
    """The text one reads in an HTML: without its tags, blanks collapsed."""
    return " ".join(re.sub(r"<[^>]*>", " ", html).split())


def _labels(html: str, tag: str) -> list[str]:
    """The text of each `tag` element, in order."""
    return [_words(inside) for inside in re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", html, re.S)]


def _workflows_data(**counts) -> dict:
    """The answer of `/api/runs` for a scope without an active run nor a run passing the filters."""
    facet = {status: 0 for status in ("", "running", "needs", "parked", "done", "failed")}
    return {"scope": {"project": "", "runs": 3}, "total": 0, "page": 1, "per_page": 10, "runs": [],
            "active": {"running": 0, "needs": 0, "families": []},
            "facets": {"status": facet, "family": [], "workflow": [], "choices": 0}, **counts}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MenuHeadingsAndFiltersTest(unittest.TestCase):
    """C1: the menu, the titles and the filters."""

    def test_the_menu_sections(self):
        nav = _play("return menu(route()).nav;")
        self.assertEqual(["Overview", "Workflows", "Missions", "Shipyard", "Costs", "Clinic"], _labels(nav, "a"))

    def test_the_titles_of_the_overview_and_costs_pages(self):
        costs = {"runs": {"totals": {"usd": 1, "tokens_in": 0, "tokens_out": 0, "cache_read": 0, "cache_write": 0,
                                     "responses": 0},
                          "coverage": {"runs": 0, "costed": 0, "unpriced_rows": 0}, "by_day": [{"day": "2026-12-07", "usd": 0}],
                          "by_workflow": [], "distribution": [], "by_role": [], "by_model": [], "shaping": [], "top": []},
                 "piloting": {"usd": 58.72}, "quota": None}
        overview, spent = _play("return [overviewPage(), costsPage(route())];", data=costs)
        self.assertEqual(["Overview"], _labels(overview, "h1"))
        self.assertEqual(["Costs"], _labels(spent, "h1"))
        self.assertIn("incl. steering $58.72", _words(spent))

    def test_the_sidebar_names_all_the_projects(self):
        projects = _play("paintSide(); return elements['all-projects'].innerHTML;")
        self.assertIn("All projects", _words(projects))

    def test_the_status_filter_and_the_reset_button(self):
        page = _play("return workflowsPage();", data=_workflows_data())
        chips = re.search(r'<div class="stseg".*?</div>', page, re.S).group()
        self.assertEqual(["All 0", "Running 0", "Needs a decision 0", "Parked 0", "Done 0", "Failed 0"],
                         _labels(chips, "button"))
        self.assertIn("Reset filters", _labels(page, "button"))

    def test_the_status_words(self):
        statuses = ["running", "waiting", "escalated", "done", "failed", "parked"]
        pills = _play(f"return {json.dumps(statuses)}.map(status => pill(status));")
        self.assertEqual(["Running", "Running", "Needs a decision", "Done", "Failed", "Parked"],
                         [_words(pill) for pill in pills])


def _mission(**values) -> dict:
    """A mission as `/api/overview` returns it, without a programme."""
    return {"id": "shop#1", "name": "v1", "project": "shop", "captain": "captain:shop:1", "status": "active",
            "objective": None, "orders": {}, "started_at": "2026-12-05T16:00:00+00:00", "runs": [], "programme": [],
            "phases": {"shaping": [], "building": []}, "progress": {"done": 0, "total": 0}, "budget_usd": None,
            "spent_usd": None, "report": None, "decided_alone": [], **values}


def _ago(seconds: int) -> str:
    return _play(f"return ago(new Date(Date.now() - {seconds} * 1000).toISOString());")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RelativeDatesAndDurationsTest(unittest.TestCase):
    """C3: relative dates and durations."""

    def test_beyond_a_minute_the_seconds_drop(self):
        self.assertEqual("5 min ago", _ago(5 * 60 + 53))
        self.assertEqual("3 min ago", _ago(3 * 60))

    def test_under_the_minute(self):
        self.assertEqual("just now", _ago(30))

    def test_in_hours_then_in_days(self):
        self.assertEqual("46 h ago", _ago(46 * 3600 + 12 * 60))
        self.assertEqual("3 d ago", _ago(3 * 86400))

    def test_a_long_duration_counts_in_days(self):
        self.assertEqual("3 d", _play("return dur(3 * 86400);"))

    def test_a_mission_says_since_when_it_started(self):
        card = _play("return missionCard(OV.missions[0]);", {**EMPTY_OVERVIEW, "missions": [_mission()]})
        self.assertIn('started <time class="tick"', card)

    def test_the_quota_resets_an_english_weekday_on_24_hours(self):
        quota = {"captured_at": "2026-12-07T10:00:00+00:00", "stale": False,
                 "windows": {"seven_day": {"used_percent": 42, "resets_at": "2026-12-07T22:48:00+00:00"}}}
        gauge = _play("return quotaGauge(given.data);", data=quota)
        self.assertIn("resets Mon 22:48", _words(gauge))
        self.assertIn('title="7-day window: 42% used, resets Mon 22:48"', gauge)


def _workflow_card(runs: int, live: int = 0, escalated: int = 0) -> str:
    workflow = {"name": "build", "family": "building", "runs": runs, "live": live, "escalated": escalated, "last_at": None}
    return _words(_play("return overviewPage();", {**EMPTY_OVERVIEW, "workflows": [workflow]}))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NumbersAndDatesTest(unittest.TestCase):
    """C4: numbers and dates."""

    def test_a_cost_and_tokens_the_english_way(self):
        line = {"node": "code", "role": "developer", "model": "m", "responses": 1500, "tokens_in": 1234,
                "tokens_out": 0, "cache_read": 0, "cache_write": 0, "usd": 6.4}
        tab = _play("return costTab(given.data);", data={"costs": [line], "run": {"cost_usd": 1234.5}})
        cells = _labels(tab, "td")
        for shown in ("$6.40", "1,234", "1,500", "$1,234.50"):
            self.assertIn(shown, cells)

    def test_the_tokens_are_exact_under_ten_thousand_then_abbreviated(self):
        expected = {0: "0", 1234: "1,234", 9999: "9,999", 10000: "10 k", 12345: "12 k", 845000: "845 k",
                    999499: "999 k", 999500: "1.0 M", 1234567: "1.2 M", 1096991873: "1,097.0 M"}
        shown = _play(f"return {json.dumps(list(expected))}.map(tok);")
        self.assertEqual(list(expected.values()), shown)

    def test_the_start_of_a_run(self):
        self.assertEqual("7 Dec, 14:05", _play("return stamp('2026-12-07T14:05:00+00:00');"))

    def test_one_run_two_runs(self):
        self.assertTrue(_workflow_card(1).endswith("build building 1 run"), _workflow_card(1))
        card = _workflow_card(2, live=1, escalated=1)
        self.assertTrue(card.endswith("build building 2 runs · 1 live · 1 needs a decision"), card)
        self.assertNotIn("run(s)", PAGE.read_text())

    def test_the_large_counts_have_their_thousands_separator(self):
        self.assertEqual("1,500 of 2,000 priced", _play("return known(2000, 1500);"))
        self.assertIn("1–10 of 1,234", _words(_play("return pagerOf('wf', 0, 1234);")))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class EmptyStatesTooltipsAndButtonsTest(unittest.TestCase):
    """C2: empty states, tooltips and buttons."""

    def test_an_empty_database(self):
        overview, missions = _play("return [overviewPage(), missionList()];")
        self.assertIn("No run in the database.", _words(overview))
        self.assertIn("No mission.", _words(missions))

    def test_a_scope_where_nothing_runs_and_filters_that_find_nothing(self):
        page = _words(_play("return workflowsPage();", data=_workflows_data()))
        self.assertIn("Nothing is running in this scope.", page)
        self.assertIn("No run matches the filters. Clear filters", page)

    def test_no_registered_project(self):
        capacity = {"machine": {"building": 4, "shaping": 4}, "projects": {}, "used": {}, "findings": []}
        page = _play("return capacityPage();", {**EMPTY_OVERVIEW, "capacity": capacity})
        self.assertIn("No project registered.", _words(page))

    def test_the_theme_and_issue_tooltips(self):
        theme, link = _play("return [elements.theme.title, issueLink({issue:7, project:'acme/shop'})];")
        self.assertEqual("Theme: auto (click to change)", theme)
        self.assertIn('title="Open the issue on GitHub"', link)


class NoFrenchLeftTest(unittest.TestCase):
    """C2: the served page no longer shows a word of French on screen."""

    def test_the_served_page_contains_none_of_the_criterion_words(self):
        page = PAGE.read_text()
        for word in ("Aucun", "Vue", "il y a", "Coûts", "terminé"):
            self.assertNotIn(word, page)

    def test_outside_the_comments_the_page_has_no_accent_any_more(self):
        code = re.sub(r"/\*.*?\*/|<!--.*?-->|(?<![:\\])// [^\n]*$", "", PAGE.read_text(), flags=re.S | re.M)
        french = [line.strip()[:120] for line in code.splitlines() if re.search("[àâçéèêëîïôöûùüœÀÂÇÉÈÊÎÔÛ«»]", line)]
        self.assertEqual([], french)

    def test_the_page_declares_itself_in_english(self):
        self.assertIn('<html lang="en">', PAGE.read_text())


if __name__ == "__main__":
    unittest.main()
