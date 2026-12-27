"""#141: the brand, the section menu and its counts. The page plays in `node`, as for the English one (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words


def _sidebar() -> str:
    return re.search(r'<aside class="side">.*?</aside>', PAGE.read_text(), re.S).group()


def _brand() -> str:
    """The first element of the sidebar."""
    return re.match(r'<aside class="side">\s*(<a class="brand".*?</a>)', _sidebar(), re.S).group(1)


class BrandTest(unittest.TestCase):
    """C1: the brand at the head of the sidebar."""

    def test_the_sidebar_starts_with_the_logo_and_the_name(self):
        self.assertEqual("Runwright", _words(_brand()))
        self.assertIn('<svg class="logo" viewBox="0 0 28 28" aria-hidden="true">', _brand())

    def test_the_logo_is_the_vector_drawing_of_the_site_a_route_to_its_port_in_a_ring(self):
        for part in ('class="ring"', 'class="route" d="M6 18 C10 8, 18 20, 22 10"', 'class="port"'):
            self.assertIn(part, _brand())
        self.assertNotIn("<image", _brand())
        self.assertIn(".logo .port { fill:var(--route); }", PAGE.read_text())

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_click_from_the_workflows_opens_the_overview(self):
        href = re.search(r'href="([^"]*)"', _brand()).group(1)
        before, after = _play(f"location.hash = '#/wf'; const before = route().page; location.hash = '{href}';"
                              "return [before, route().page];")
        self.assertEqual(("wf", "overview"), (before, after))


SECTIONS = ["Overview", "Workflows", "Missions", "Shipyard", "Costs", "Clinic"]
ICONS = ["fa-compass", "fa-diagram-project", "fa-flag", "fa-ship", "fa-coins", "fa-stethoscope"]


def _entries(menu: str) -> list[str]:
    """Each link of a menu, in order."""
    return re.findall(r"<a\b.*?</a>", menu, re.S)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SectionMenuTest(unittest.TestCase):
    """C2: the section menu, at the top on a wide screen and at the bottom on a phone."""

    def test_six_entries_in_order_each_with_an_icon_and_its_name(self):
        for menu in _play("const m = menu(route()); return [m.nav, m.tabs];"):
            self.assertEqual(SECTIONS, [_words(entry) for entry in _entries(menu)])
            self.assertEqual(ICONS, [re.search(r'<i class="fa-solid (fa-[\w-]+)" aria-hidden="true">', entry).group(1)
                                     for entry in _entries(menu)])

    def test_only_the_current_page_is_marked(self):
        for menu in _play("location.hash = '#/costs/runs'; const m = menu(route()); return [m.nav, m.tabs];"):
            self.assertEqual(["Costs"], [_words(entry) for entry in _entries(menu) if 'class="on"' in entry])
            self.assertEqual(["Costs"], [_words(entry) for entry in _entries(menu) if 'aria-current="page"' in entry])

    def test_the_current_entry_is_filled_and_bold(self):
        page = PAGE.read_text()
        self.assertIn(".top nav a.on { background:var(--accent-bg); color:var(--accent); font-weight:600;", page)
        self.assertIn(".tabbar a.on { color:var(--accent); font-weight:600; }", page)

    def test_on_a_phone_the_six_fit_in_a_row_of_at_least_44_px(self):
        page = PAGE.read_text()
        self.assertIn(".tabbar { display:grid; grid-template-columns:repeat(6, minmax(0, 1fr));", page)
        height = re.search(r"\.tabbar a \{[^}]*min-height:(\d+)px", page).group(1)
        self.assertGreaterEqual(int(height), 44)


def _busy(running: int = 5, needing: int = 2, missions: int = 1) -> dict:
    """The busy machine: running runs (one of them waiting), runs to decide, active missions."""
    runs = [{"id": f"r{i}", "project": "shop", "status": "waiting" if i == 0 else "running"} for i in range(running)]
    escalated = [{"id": f"e{i}", "project": "shop", "status": "escalated"} for i in range(needing)]
    active = [{"id": f"m{i}", "project": "shop", "name": f"v{i}", "status": "active"} for i in range(missions)]
    done = {"id": "old", "project": "shop", "name": "v0", "status": "done"}
    return {**EMPTY_OVERVIEW, "projects": ["shop"], "live": runs + escalated,
            "escalations": [{"run": run["id"], "project": "shop"} for run in escalated], "missions": active + [done]}


def _counted(overview: dict) -> dict[str, tuple]:
    """Per entry of the top menu: its count, the count's colour and what its hover says."""
    found = {}
    for entry in _entries(_play("return menu(route()).nav;", overview)):
        count = re.search(r'<span class="cnt ?(\w*)">(\d+)</span>', entry)
        tip = re.search(r'title="([^"]*)"', entry)
        name = _words(entry).split()[0]
        found[name] = (count and count.group(2), count and count.group(1), tip and tip.group(1))
    return found


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OneMeaningPerCountTest(unittest.TestCase):
    """C3: each count has a single meaning, and the hover says it."""

    def test_the_busy_machine(self):
        found = _counted(_busy())
        self.assertEqual(("2", "q", "2 runs need a decision"), found["Overview"])
        self.assertEqual(("5", "teal", "5 runs running"), found["Workflows"])
        self.assertEqual(("1", "", "1 active mission"), found["Missions"])
        self.assertEqual((None, None, None), found["Costs"])

    def test_in_the_singular_and_in_the_plural(self):
        found = _counted(_busy(running=1, needing=1, missions=2))
        self.assertEqual("1 run needs a decision", found["Overview"][2])
        self.assertEqual("1 run running", found["Workflows"][2])
        self.assertEqual("2 active missions", found["Missions"][2])

    def test_at_zero_neither_count_nor_hover(self):
        found = _counted(_busy(running=0, needing=0, missions=0))
        for name in ("Overview", "Workflows", "Missions"):
            self.assertEqual((None, None, None), found[name], name)

    def test_the_overview_never_counts_the_running_runs(self):
        found = _counted(_busy(needing=0))
        self.assertEqual((None, None, None), found["Overview"])
        self.assertEqual("5", found["Workflows"][0])

    def test_the_phone_bar_counts_the_same(self):
        tabs = _play("return menu(route()).tabs;", _busy())
        self.assertEqual(["2 Overview", "5 Workflows", "1 Missions", "Shipyard", "Costs", "Clinic"],
                         [_words(entry) for entry in _entries(tabs)])
        self.assertIn('title="2 runs need a decision"', _entries(tabs)[0])

    def test_the_workflows_count_is_teal(self):
        self.assertIn(".cnt.teal { background:#14b8a6;", PAGE.read_text())


OVERVIEW_ORDER = ["Needs a decision", "Health · agents", "Costs", "Live runs", "Ready, waiting to start", "Workflows"]


def _headings(page: str) -> list[str]:
    """The section titles of the overview, without their count nor their link."""
    titles = re.findall(r"<section><h3>(.*?)</h3>", page, re.S)
    return [re.split(r"\s*<", title)[0] for title in titles]


def _escalation(run: str, issue: int, cause: str, holder: str) -> dict:
    return {"run": run, "project": "shop", "workflow": "build", "issue": issue, "node": "proof", "cause": cause,
            "holder": holder, "at": "2026-12-07T10:00:00+00:00"}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OverviewStartsWithDecisionsTest(unittest.TestCase):
    """C4: the overview starts with what waits for a decision."""

    def test_the_runs_to_decide_are_the_first_section_above_the_agents(self):
        escalations = [_escalation("e0", 136, "wait_ci.no_checks", "first-mate"),
                       _escalation("e1", 44, "gate.plan", "director")]
        page = _play("return overviewPage();", {**_busy(), "escalations": escalations})
        self.assertEqual(OVERVIEW_ORDER, _headings(page))
        first = _words(re.search(r"<section>.*?</section>", page, re.S).group())
        self.assertTrue(first.startswith("Needs a decision 2 "), first)
        for shown in ("wait_ci.no_checks with the first-mate", "build #136", "plan gate with you", "build #44", "shop"):
            self.assertIn(shown, first)

    def test_on_a_machine_at_rest_the_section_says_so_and_the_page_keeps_its_order(self):
        page = _play("return overviewPage();", {**EMPTY_OVERVIEW, "dock": {"state": "docked"}})
        self.assertEqual(OVERVIEW_ORDER, _headings(page))
        first = _words(re.search(r"<section>.*?</section>", page, re.S).group())
        self.assertEqual("Needs a decision Nothing needs a decision.", first)


if __name__ == "__main__":
    unittest.main()
