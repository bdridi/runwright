"""#147: the page of a mission has a light head, and its programme reads like a voyage at sea. The page runs in `node`,
as for English (#139)."""

import re
import shutil
import unittest
import xml.etree.ElementTree as ElementTree

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _mission, _play, _words
from tests.test_project_cards import _rule
from tests.test_project_list import _drive

MILESTONE = "CAP-007 · Sourced assumptions"
OBJECTIVE = "Deliver the issues of this milestone, nothing beyond them, in the proposed order."


def _sourced(**values) -> dict:
    return _mission(**{"id": "cap7", "milestone": MILESTONE, "objective": OBJECTIVE, **values})


def _card(mission: dict) -> str:
    return _play("return missionCard(OV.missions[0]);", {**EMPTY_OVERVIEW, "missions": [mission]})


def _fitted(scroll_height: int, client_height: int) -> bool:
    """Is "more" hidden after painting an objective of this height, cut at this height?"""
    return _play("const more = {hidden:true};"
                 f"const text = {{scrollHeight:{scroll_height}, clientHeight:{client_height}, nextElementSibling:more}};"
                 "document.querySelectorAll = asked => asked === '.obj-t.clamp' ? [text] : [];"
                 "fitObjectives(); return more.hidden;")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LighterHeadTest(unittest.TestCase):
    """C1: the light head."""

    def test_the_objective_is_plain_text_cut_with_more_hidden_until_measured(self):
        head = _card(_sourced())
        self.assertIn(f'<p class="obj-t clamp">{OBJECTIVE}</p>', head)
        self.assertRegex(head, r'<button class="obj-more" data-objective="cap7" aria-expanded="false" hidden>more</button>')

    def test_a_mission_without_an_objective_has_no_block(self):
        self.assertNotIn('class="obj', _card(_sourced(objective=None)))

    def test_a_five_line_objective_shows_more(self):
        self.assertFalse(_fitted(scroll_height=5 * 22, client_height=3 * 22))

    def test_a_one_line_objective_shows_nothing(self):
        self.assertTrue(_fitted(scroll_height=22, client_height=22))

    def test_a_click_shows_all_and_less_a_second_one_cuts_again(self):
        folded, unfolded, again = _drive(
            "location.hash = '#/missions/cap7'; const page = () => elements.page.innerHTML;"
            "fire('hashchange', {}); await settle(); const folded = page();"
            "await click('[data-objective]', {objective:'cap7'}); const unfolded = page();"
            "await click('[data-objective]', {objective:'cap7'}); return [folded, unfolded, page()];",
            {**EMPTY_OVERVIEW, "missions": [_sourced()]})
        self.assertIn('class="obj-t clamp"', folded)
        self.assertIn('<p class="obj-t">', unfolded)
        self.assertRegex(unfolded, r'aria-expanded="true">less</button>')
        self.assertIn('class="obj-t clamp"', again)


class LighterHeadStyleTest(unittest.TestCase):
    """C1: the sizes and the background."""

    def test_the_title_is_23_px_semibold(self):
        self.assertIn("font-size:23px; font-weight:600", _rule(".m-title"))

    def test_the_objective_is_14_px_regular_on_a_light_background(self):
        self.assertIn("font-size:14px; font-weight:400", _rule(".obj-t"))
        self.assertIn("background:var(--soft)", _rule(".obj"))

    def test_it_is_cut_at_three_lines(self):
        self.assertIn("-webkit-line-clamp:3", _rule(".obj-t.clamp"))

    def test_a_hidden_button_is_not_seen(self):
        self.assertIn("display:none", _rule(".obj-more[hidden]"))

    def test_the_measure_follows_each_paint(self):
        self.assertRegex(PAGE.read_text(), r"paintTicks\(\);\s*fitObjectives\(\);")


SLUGS = {
    70: "market-returns · Market returns follow the official statistics",
    71: "sourced-engine-values · Every engine value carries its source",
    72: "assumptions · The assumptions behind the trajectory",
    73: "retirement-age-by-birth-year · Retirement age follows the birth year",
    74: "unemployment-allowance-rule · Unemployment allowance follows the insurer's rules",
    75: "capital-taxes-2026 · Capital taxes and the 2026 property tax",
    76: "household-expenses-from-income · Household expenses follow income",
}


def _row(issue, state, **values) -> dict:
    return {"issue": issue, "title": SLUGS.get(issue), "key": None, "state": state, "blocked_by": [], "run": None,
            "node": None, "worker": None, **values}


def _voyaging(*states: str) -> dict:
    """The mission of the seven issues #70 to #76, each in this state."""
    programme = [_row(issue, state) for issue, state in zip(SLUGS, states)]
    return _sourced(programme=programme, progress={"done": states.count("done"), "total": len(programme)})


UNDERWAY = _voyaging("done", "done", "done", "running", "todo", "todo", "todo")


def _crowded(count: int) -> dict:
    """A mission of `count` issues, from #100, whose fourth is under way."""
    rows = [_row(100 + i, "done" if i < 3 else "running" if i == 3 else "todo") for i in range(count)]
    return _sourced(programme=rows, progress={"done": 3, "total": count})


def _sea(mission: dict, width: int = 900):
    """The drawing of the voyage, read as XML, on a page of this width."""
    svg = _play(f"document.getElementById('page').clientWidth = {width}; return voyage(OV.missions[0]);",
                {**EMPTY_OVERVIEW, "missions": [mission]})
    return ElementTree.fromstring(svg)


def _classed(sea, name: str) -> list:
    return [part for part in sea.iter() if name in part.get("class", "").split()]


def _place(part) -> tuple[float, float]:
    x, y = re.search(r"translate\(([-\d.]+) ([-\d.]+)\)", part.get("transform")).groups()
    return float(x), float(y)


def _islands(sea) -> list:
    """The islands of the issues, the treasure apart."""
    return [isle for isle in _classed(sea, "isl") if "treasure" not in isle.get("class")]


def _label(isle) -> str:
    return "".join(text.text for text in isle.iter("text"))


def _ship_x(sea) -> float:
    return _place(_classed(sea, "ship")[0])[0]


def _counter(mission: dict) -> str:
    bar = re.search(r'<div class="v-bar">(.*?)</div>', _card(mission), re.S).group(1)
    return _words(bar)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class VoyageUnderwayTest(unittest.TestCase):
    """C2: the voyage under way."""

    def setUp(self):
        self.sea = _sea(UNDERWAY)
        self.islands = _islands(self.sea)

    def test_the_port_then_seven_islands_in_programme_order_then_the_treasure(self):
        self.assertEqual([f"#{issue}" for issue in SLUGS], [_label(isle) for isle in self.islands])
        places = [_place(part)[0] for part in (*_classed(self.sea, "port"), *self.islands, *_classed(self.sea, "treasure"))]
        self.assertEqual(9, len(places))
        self.assertEqual(sorted(places), places)

    def test_the_treasure_is_the_objective(self):
        self.assertEqual("Treasure: the objective", _label(_classed(self.sea, "treasure")[0]))

    def test_the_order_is_the_programme_s_even_when_an_issue_ends_before_its_turn(self):
        islands = _islands(_sea(_voyaging("todo", "done", "running", "todo", "todo", "todo", "todo")))
        self.assertEqual([f"#{issue}" for issue in SLUGS], [_label(isle) for isle in islands])

    def test_the_first_three_have_a_flag_73_is_in_sight_the_last_ones_are_faded(self):
        self.assertEqual(["done"] * 3 + ["current"] + ["future"] * 3,
                         [isle.get("class").split()[1] for isle in self.islands])
        self.assertEqual([1, 1, 1, 0, 0, 0, 0], [len(_classed(isle, "flag")) for isle in self.islands])
        self.assertEqual([0, 0, 0, 1, 0, 0, 0], [len(_classed(isle, "cur-halo")) for isle in self.islands])

    def test_the_boat_is_between_72_and_73(self):
        before, current = (_place(isle)[0] for isle in self.islands[2:4])
        self.assertAlmostEqual((before + current) / 2, _ship_x(self.sea), delta=1)

    def test_an_escalated_issue_is_also_the_current_one(self):
        islands = _islands(_sea(_voyaging("done", "done", "done", "escalated", "todo", "todo", "todo")))
        self.assertIn("current", islands[3].get("class"))

    def test_the_counter(self):
        self.assertEqual("3 / 7 islands taken · 1 running · 3 planned", _counter(UNDERWAY))

    def test_a_blocked_or_draft_issue_stays_planned_and_the_other_states_count_apart(self):
        mission = _voyaging("done", "waiting", "escalated", "stopped", "blocked", "draft", "todo")
        self.assertEqual("1 / 7 islands taken · 1 running · 3 planned · 1 needs a decision · 1 stopped", _counter(mission))

    def test_a_mission_without_a_programme_waits(self):
        self.assertEqual("Waiting for the programme from the preparation", _counter(_sourced()))

    def test_the_tip_of_73(self):
        self.assertEqual("#73 · retirement-age-by-birth-year · Retirement age follows the birth year",
                         self.islands[3].get("data-tip"))
        self.assertEqual("0", self.islands[3].get("tabindex"))

    def test_the_tip_of_an_issue_without_a_title_and_of_a_draft(self):
        rows = [_row(80, "todo"), _row(None, "draft", key="wishlist", title="Wishlist <v2>")]
        islands = _islands(_sea(_sourced(programme=rows, progress={"done": 0, "total": 2})))
        self.assertEqual(["#80 · issue added on the way", "draft wishlist · Wishlist <v2>"],
                         [isle.get("data-tip") for isle in islands])
        self.assertEqual(["#80", "wishlist"], [_label(isle) for isle in islands])


def _pointing(gesture: str) -> list:
    """The tip after this gesture on island #73, then after the same gesture beside it."""
    return _drive("const tip = document.getElementById('tip'); tip.hidden = true; tip.style = {};"
                  "const isle = {dataset:{tip:'#73 · title'}, getBoundingClientRect:() => ({left:100, top:200, width:44})};"
                  f"fire('{gesture}', {{target:{{closest:asked => asked === '[data-tip]' ? isle : null}}}});"
                  "const shown = [tip.hidden, tip.textContent];"
                  f"fire('{gesture}', {{target:{{closest:() => null}}}}); return [...shown, tip.hidden];")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class IslandTipTest(unittest.TestCase):
    """C2: on hover, or on touch on a phone, an island says its issue."""

    def test_on_hover(self):
        self.assertEqual([False, "#73 · title", True], _pointing("mouseover"))

    def test_on_touch(self):
        self.assertEqual([False, "#73 · title", True], _pointing("click"))

    def test_with_the_keyboard(self):
        self.assertEqual([False, "#73 · title", True], _pointing("focusin"))

    def test_the_tip_is_in_the_page_hidden(self):
        self.assertIn('<div class="tip" id="tip" role="tooltip" hidden></div>', PAGE.read_text())
        self.assertIn("display:none", _rule(".tip[hidden]"))


START = _voyaging(*["todo"] * 7)
COMPLETE = _voyaging(*["done"] * 7)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class VoyageEndsTest(unittest.TestCase):
    """C3: both ends."""

    def _closer_to(self, sea, here, there):
        self.assertLess(abs(_ship_x(sea) - _place(here)[0]), abs(_ship_x(sea) - _place(there)[0]) / 2)

    def test_nothing_started_the_boat_is_at_port(self):
        sea = _sea(START)
        self._closer_to(sea, _classed(sea, "port")[0], _islands(sea)[0])

    def test_nothing_started_all_islands_are_faded_and_the_route_is_still_to_do(self):
        sea = _sea(START)
        self.assertEqual(["future"] * 7, [isle.get("class").split()[1] for isle in _islands(sea)])
        self.assertEqual([], _classed(sea, "vy-done"))

    def test_nothing_started_the_counter(self):
        self.assertEqual("0 / 7 islands taken · 0 running · 7 planned", _counter(START))

    def test_the_first_under_way_the_boat_has_left_port(self):
        sea = _sea(_voyaging("running", *["todo"] * 6))
        port, first = _place(_classed(sea, "port")[0])[0], _place(_islands(sea)[0])[0]
        self.assertAlmostEqual((port + first) / 2, _ship_x(sea), delta=1)

    def test_all_taken_each_island_has_its_flag_and_the_boat_is_at_the_treasure(self):
        sea = _sea(COMPLETE)
        self.assertEqual([1] * 7, [len(_classed(isle, "flag")) for isle in _islands(sea)])
        self._closer_to(sea, _classed(sea, "treasure")[0], _islands(sea)[-1])

    def test_all_taken_the_counter_only_says_the_islands(self):
        self.assertEqual("7 / 7 islands taken", _counter(COMPLETE))

    def test_a_mission_without_a_programme_keeps_its_boat_at_port(self):
        sea = _sea(_sourced())
        self._closer_to(sea, _classed(sea, "port")[0], _classed(sea, "treasure")[0])


def _mission_style() -> str:
    """The rules of the page of a mission: from its comment to the next rule, the graph's."""
    page = PAGE.read_text()
    return page[page.index("/* The mission: the title"):page.index("  .graph-note {")]


def _animated(style: str) -> set[str]:
    rules = re.findall(r"^\s*([^{}\n]+?) \{([^{}]*)\}", style, re.M)
    return {one.strip() for selectors, body in rules if re.search(r"animation:(?!none)", body) for one in selectors.split(",")}


class StillSeaStyleTest(unittest.TestCase):
    """C4: with "reduce motion", the boat does not pitch and nothing moves."""

    def test_everything_animated_on_the_sea_stops(self):
        moving = _animated(_mission_style())
        self.assertEqual({".ship-b", ".cur-halo"}, moving)
        still = re.search(r"@media \(prefers-reduced-motion: reduce\) \{ ([^{}]*) \{ animation:none; \} \}",
                          _mission_style()).group(1)
        self.assertEqual(moving, set(still.split(", ")))

    def test_nothing_else_moves_the_sea(self):
        self.assertNotIn("transition:", _mission_style())
        self.assertNotIn("<animate", PAGE.read_text())


PHONE_PAGE = 358  # the page on a 390 px screen, margins removed


def _targets(sea) -> list[tuple[float, float, float]]:
    return [(*_place(isle), float(_classed(isle, "hit")[0].get("r"))) for isle in _classed(sea, "isl")]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PhoneSeaTest(unittest.TestCase):
    """C4: on a phone the strip fits the width and each island can be touched."""

    def test_a_unit_of_the_drawing_is_a_pixel_of_the_card(self):
        sea = _sea(UNDERWAY, width=PHONE_PAGE)
        self.assertEqual(f"0 0 {PHONE_PAGE - 2} 130", sea.get("viewBox"))
        self.assertIn("width:100%", _rule(".v-svg"))

    def test_each_island_has_a_44_px_target_not_covering_its_neighbours(self):
        for mission in (UNDERWAY, _crowded(10)):
            targets = _targets(_sea(mission, width=PHONE_PAGE))
            self.assertEqual({22.0}, {r for _, _, r in targets})
            for i, (x, y, _) in enumerate(targets):
                self.assertTrue(22 <= x <= PHONE_PAGE - 24 and 22 <= y <= 108, (x, y))
                for other_x, other_y, _ in targets[i + 1:]:
                    self.assertGreaterEqual(((x - other_x) ** 2 + (y - other_y) ** 2) ** .5, 43.8)

    def test_the_boat_lets_the_finger_through(self):
        self.assertIn("pointer-events:none", _rule(".ship"))

    def test_the_treasure_is_named_short_and_its_tip_in_full(self):
        treasure = _classed(_sea(UNDERWAY, width=PHONE_PAGE), "treasure")[0]
        self.assertEqual(("Treasure", "Treasure: the objective"), (_label(treasure), treasure.get("data-tip")))

    def test_too_crowded_only_the_current_island_keeps_its_number(self):
        labels = [_label(isle) for isle in _islands(_sea(_crowded(24), width=PHONE_PAGE))]
        self.assertEqual(["#103"], [label for label in labels if label])

    def test_the_treasure_name_goes_under_the_island_numbers(self):
        for width in (900, PHONE_PAGE):
            sea = _sea(UNDERWAY, width=width)
            baselines = [_place(isle)[1] + float(next(isle.iter("text")).get("y")) for isle in _classed(sea, "isl")]
            self.assertGreaterEqual(baselines[-1] - max(baselines[:-1]), 12)
            self.assertLessEqual(baselines[-1], 126)

    def test_the_boat_is_smaller_on_a_phone(self):
        scales = [_classed(_sea(UNDERWAY, width=width), "ship")[0].get("transform").split()[-1] for width in (900, PHONE_PAGE)]
        self.assertEqual(["scale(1.2)", "scale(1)"], scales)

    def test_the_boat_says_its_place_by_its_position(self):
        places = [_ship_x(_sea(mission, width=PHONE_PAGE)) for mission in (START, UNDERWAY, COMPLETE)]
        self.assertEqual(sorted(set(places)), places)


if __name__ == "__main__":
    unittest.main()
