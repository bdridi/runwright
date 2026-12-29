"""The Runs page of the studio: the live band, the quick filters and the list of runs."""

import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from runwright.adapters.sqlite_store import SqliteStore
from runwright.dashboard import run_list

from tests.test_choices_page import _asked_after_a_click_on
from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _labels, _play, _words, _workflows_data

MACHINE = {"machine": {"building": 10, "shaping": 10}, "projects": {}}
BAKERY = {"machine": {"building": 10, "shaping": 10},
          "projects": {"acme/bakery": {"building": {"lanes": 1}, "shaping": {"lanes": 2}}}}
THREE_BUILDING_ONE_SHAPING = [
    {"family": "building", "runs": 3, "workflows": [{"workflow": "build", "runs": 1}, {"workflow": "heal", "runs": 2}]},
    {"family": "shaping", "runs": 1, "workflows": [{"workflow": "shape", "runs": 1}]}]


def _band(families=(), needs=0, capacity=MACHINE, product="") -> str:
    """The live band of the Runs page, `product` being the one chosen in the top bar."""
    data = _workflows_data(active={"needs": needs, "families": list(families)})
    return _play(f"SCOPE = {json.dumps(product)}; return liveBand(DATA.active);",
                 {**EMPTY_OVERVIEW, "capacity": capacity}, data)


def _cells(band: str, family: str) -> list[str]:
    """The class of each cell of a family's bar, `""` for a free one."""
    bar = band[band.index(f'class="fam {family}"'):].split('class="keys"')[0]
    return [cell.split('"')[1] if cell.startswith(' class="') else "" for cell in bar.split("<i")[1:]]


class LaneTakersTest(unittest.TestCase):
    """What the bars count: @runs-live-bars-filters-and-issue-column-C1."""

    def band(self, *runs):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "runwright.db")
            SqliteStore(path).close()
            with closing(sqlite3.connect(path)) as base, base:
                base.executemany("INSERT INTO runs(id, workflow, family, project, status, mode) "
                                 "VALUES (?, ?, ?, 'acme/app', ?, ?)",
                                 [(f"r{number}", *run) for number, run in enumerate(runs)])
            with closing(sqlite3.connect(path)) as connection:
                connection.row_factory = sqlite3.Row
                return run_list.page(connection, {})["active"]

    def test_every_live_run_takes_a_lane_the_waiting_one_too_and_the_workflows_read_in_order(self):
        band = self.band(("heal", "building", "running", None), ("heal", "building", "escalated", None),
                         ("build", "building", "waiting", None), ("shape", "shaping", "running", None),
                         ("build", "building", "done", None))
        self.assertEqual({"needs": 1, "families": THREE_BUILDING_ONE_SHAPING[::-1]}, band)

    def test_a_shaping_live_in_the_director_s_session_takes_no_lane(self):
        self.assertEqual({"needs": 0, "families": []}, self.band(("shape", "shaping", "running", "interactive")))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BarPerFamilyTest(unittest.TestCase):
    """@runs-live-bars-filters-and-issue-column-C1"""

    def test_each_family_has_its_bar_building_first_with_its_key_and_its_free_lanes(self):
        band = _band(THREE_BUILDING_ONE_SHAPING[::-1], needs=1)
        words = _words(band)
        self.assertIn("1 Needs a decision", words)
        self.assertIn("Building 3 / 10 lanes on the machine build 1 heal 2 7 free", words)
        self.assertIn("Shaping 1 / 10 lanes on the machine shape 1 9 free", words)
        self.assertIn('class="needs some"', band)

    def test_a_taken_cell_has_the_shade_of_its_workflow(self):
        band = _band(THREE_BUILDING_ONE_SHAPING)
        self.assertEqual(["w0", "w1", "w1"] + [""] * 7, _cells(band, "building"))
        self.assertEqual(["w0"] + [""] * 9, _cells(band, "shaping"))

    def test_without_a_live_run_the_bars_are_empty_and_the_decision_is_plain(self):
        band = _band()
        words = _words(band)
        self.assertIn("0 Needs a decision Building 0 / 10 lanes on the machine 10 free "
                      "Shaping 0 / 10 lanes on the machine 10 free", words)
        self.assertNotIn("needs some", band)
        self.assertEqual([""] * 10, _cells(band, "building"))

    def test_with_unknown_lanes_a_bar_has_no_cell_and_reads_its_live_runs_alone(self):
        band = _band(THREE_BUILDING_ONE_SHAPING, capacity=None)
        self.assertEqual("0 Needs a decision Building 3 build 1 heal 2 Shaping 1 shape 1", _words(band))
        self.assertEqual([], _cells(band, "building"))

    def test_a_chosen_product_shows_its_own_lanes(self):
        families = [{"family": "building", "runs": 1, "workflows": [{"workflow": "build", "runs": 1}]}]
        words = _words(_band(families, capacity=BAKERY, product="acme/bakery"))
        self.assertIn("Building 1 / 1 lanes of bakery build 1 0 free", words)
        self.assertIn("Shaping 0 / 2 lanes of bakery 2 free", words)

    def test_the_needs_a_decision_block_and_the_two_bars_are_stacked_on_a_phone(self):
        self.assertIn(".live-band { grid-template-columns:1fr;", PAGE.read_text())


class BandStylesStayInTheBandTest(unittest.TestCase):
    """The band's layout must not reach the other pages: the journey's canvas marks its running wire `live`."""

    def test_no_rule_of_the_band_matches_the_running_wire_of_a_journey(self):
        self.assertNotRegex(PAGE.read_text(), r"(?m)(^|[{},])\s*\.live\s*[{,]")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BandFiltersTheListTest(unittest.TestCase):
    """@runs-live-bars-filters-and-issue-column-C2"""

    def asked(self, label, filters=None):
        """What the list asks the server after a click on `label` in the band."""
        (asked,) = _asked_after_a_click_on(label, _band(THREE_BUILDING_ONE_SHAPING, needs=1), filters)
        return dict(parse_qsl(urlsplit(asked).query))

    def test_a_click_on_a_workflow_of_a_key_filters_on_that_workflow(self):
        asked = self.asked("heal 2", {"status": "done"})
        self.assertEqual(("building", "heal", None), (asked["family"], asked["workflow"], asked.get("status")))

    def test_a_click_on_the_title_of_a_family_filters_on_the_family(self):
        asked = self.asked("Building", {"workflow": "heal"})
        self.assertEqual(("building", None), (asked["family"], asked.get("workflow")))

    def test_a_click_on_needs_a_decision_lists_every_run_that_waits(self):
        asked = self.asked("1 Needs a decision", {"family": "shaping", "workflow": "shape"})
        self.assertEqual(("needs", None, None), (asked["status"], asked.get("family"), asked.get("workflow")))

    def test_the_chosen_workflow_is_marked_in_its_key(self):
        data = _workflows_data(active={"needs": 0, "families": THREE_BUILDING_ONE_SHAPING})
        band = _play("FILTERS.workflow = 'heal'; return liveBand(DATA.active);", data=data)
        self.assertEqual(['class="w1 on"'], re.findall(r'class="w\d on"', band))


def _quick_filters(status="", choices="") -> list[tuple]:
    """Each quick filter of the page: its words, its classes, whether it is pressed, whether it has a dot."""
    data = _workflows_data()
    data["facets"]["status"] = {"": 278, "running": 3, "needs": 1, "parked": 19, "done": 246, "failed": 9}
    data["facets"]["choices"] = 5
    bar = _play(f"Object.assign(FILTERS, {json.dumps({'status': status, 'choices': choices})}); "
                "return filterBar(DATA.facets);", data=data)
    found = re.findall(r'<button class="(qf[^"]*)"[^>]*aria-pressed="(true|false)">(.*?)</button>', bar, re.S)
    return [(_words(inside), classes, pressed == "true", "<i></i>" in inside) for classes, pressed, inside in found]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ColourPerStatusTest(unittest.TestCase):
    """@runs-live-bars-filters-and-issue-column-C3"""

    def test_each_filter_reads_its_count_and_all_but_all_start_with_the_dot_of_its_status(self):
        self.assertEqual([("All 278", "qf", True, False), ("Running 3", "qf run", False, True),
                          ("Needs a decision 1", "qf ask", False, True), ("Parked 19", "qf park", False, True),
                          ("Done 246", "qf ok", False, True), ("Failed 9", "qf bad", False, True),
                          ("With choices 5", "qf ch", False, False)], _quick_filters())

    def test_only_the_chosen_status_is_pressed(self):
        self.assertEqual(["Failed 9"], [words for words, _, pressed, _ in _quick_filters("failed") if pressed])

    def test_with_choices_is_pressed_on_its_own_beside_the_status(self):
        pressed = [words for words, _, pressed, _ in _quick_filters("done", "1") if pressed]
        self.assertEqual(["Done 246", "With choices 5"], pressed)

    def test_each_status_has_its_colour_and_the_chosen_filter_is_filled_with_it(self):
        page = PAGE.read_text()
        for rule in (".qf.run { --c:var(--run);", ".qf.ask { --c:var(--ask);", ".qf.park { --c:var(--muted);",
                     ".qf.ok { --c:var(--ok);", ".qf.bad { --c:var(--bad);",
                     '.qf[aria-pressed="true"] { background:var(--cb); border-color:var(--c); color:var(--ct); font-weight:700; }'):
            self.assertIn(rule, page)

    def test_with_choices_is_set_apart_dashed(self):
        self.assertIn(".qf.ch { margin-left:10px; border-style:dashed; }", PAGE.read_text())

    def test_the_filters_stay_on_one_row_that_scrolls_on_a_phone_and_are_touch_targets(self):
        page = PAGE.read_text()
        self.assertIn(".qf { --c:var(--fg); --cb:var(--soft); --ct:var(--fg); flex:none; display:inline-flex; "
                      "align-items:center; gap:8px; min-height:44px;", page)
        self.assertIn(".quick { flex-wrap:nowrap; overflow-x:auto;", page)
        self.assertIn(".fam .t button, .fam .keys button { min-height:44px; min-width:44px; }", page)


SHOP_RUN = {"id": "build-42-36b6", "workflow": "build", "family": "building", "project": "acme/bakery", "issue": 42,
            "title": "The shop remembers who comes back", "node": "proof", "status": "done", "steps": [],
            "started_at": "2026-01-01T10:00:00+00:00", "updated_at": "2026-01-01T10:11:00+00:00", "cost_usd": 2.13}
REQUEST_RUN = {**SHOP_RUN, "id": "shape-req-05c7", "workflow": "shape", "family": "shaping", "issue": None,
               "title": None, "request": "A studio that reads at a glance"}


def _line(run) -> str:
    return _play("return runRow(given.data);", data=run)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class IssueFirstTest(unittest.TestCase):
    """@runs-live-bars-filters-and-issue-column-C4"""

    def test_the_list_starts_with_the_issue_column_then_the_columns_of_today(self):
        page = _play("return runsPage();", data=_workflows_data(runs=[SHOP_RUN]))
        head = page[page.index('<div class="rh">'):].split("</div>")[0]
        self.assertEqual(["Issue", "Item", "Workflow", "Product", "Step", "Status", "Time", "Cost"],
                         _labels(head, "span"))

    def test_a_line_starts_with_its_issue_then_its_title_without_the_number(self):
        words = _words(_line(SHOP_RUN))
        self.assertTrue(words.startswith("#42 The shop remembers who comes back build-42-36b6 build bakery"), words)

    def test_the_issue_opens_on_github_in_a_new_tab_and_the_title_opens_the_run(self):
        line = _line(SHOP_RUN)
        self.assertIn('<a class="ext" href="https://github.com/acme/bakery/issues/42" target="_blank" rel="noopener">'
                      '<b>#42</b></a>', line)
        self.assertIn('<a class="open" href="#/factory/run/build-42-36b6"><b>The shop remembers who comes back</b></a>',
                      line)

    def test_a_run_started_from_a_request_has_a_dash_which_is_not_a_link(self):
        line = _line(REQUEST_RUN)
        self.assertIn('<span class="c-issue"><span class="l">—</span></span>', line)
        self.assertNotIn("github.com", line)

    def test_on_a_phone_the_card_starts_with_the_issue_and_the_status_the_title_under_them(self):
        page = PAGE.read_text()
        for rule in (".rows.runs .rw.line { display:grid; grid-template-columns:auto 1fr auto;",
                     ".runs .c-issue { grid-area:1 / 1; }",
                     ".runs .c-status { grid-area:1 / 2 / auto / 4; text-align:right; }",
                     ".runs .c-item { grid-area:2 / 1 / auto / 4; }"):
            self.assertIn(rule, page)

    def test_the_issue_is_clicked_above_the_card_and_is_a_touch_target_on_a_phone(self):
        page = PAGE.read_text()
        self.assertIn(".c-issue a { position:relative; z-index:1; white-space:nowrap; }", page)
        self.assertIn(".c-issue a { display:inline-flex; align-items:center; min-width:44px; min-height:44px; }", page)


if __name__ == "__main__":
    unittest.main()
