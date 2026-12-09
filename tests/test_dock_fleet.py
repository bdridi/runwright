"""#195: the sea of the banner is the picture of the fleet: a boat per live run, an anchored boat per waiting issue.
The page runs in `node` (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule

ORCHARD, MURPHY, RUNWRIGHT, OUTSIDE = "acme/orchard", "acme/bakery", "acme/runwright", "else/where"
REGISTRY = {ORCHARD: "orchard", MURPHY: "bakery", RUNWRIGHT: "runwright"}


def _live(project: str, issue: int, workflow: str, progress: float | None) -> dict:
    return {"id": f"{workflow}-{issue}", "project": project, "issue": issue, "workflow": workflow,
            "status": "running", "progress": progress}


BUSY = [_live(ORCHARD, 49, "build", .62), _live(ORCHARD, 56, "heal", .18),
        _live(MURPHY, 31, "quick", .85), _live(RUNWRIGHT, 192, "quick", .35)]


def _band(live: list = BUSY, waiting: list | None = None, state: str = "sailing") -> str:
    return _play("return dockBanner();", {**EMPTY_OVERVIEW, "dock": {"state": state}, "aliases": REGISTRY,
                                          "live": live, "waiting": waiting})


def _boats(html: str, kind: str = "at-sea") -> list[dict]:
    """Each boat of this kind, in the order of the HTML: its hover text, its colour and its place."""
    found = re.findall(rf'<span class="dk-boat {kind}[^"]*"[^>]*style="--c:([^;"]+)(?:;--x:([^"]+))?"[^>]*title="([^"]*)"', html)
    return [{"colour": colour, "place": place, "title": title} for colour, place, title in found]


def _words_of(html: str) -> str:
    return _words(re.search(r'<span class="dk-txt">(.*?</span>)</span>', html, re.S).group(1))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RunsAtSeaTest(unittest.TestCase):
    """C1: the runs at sea."""

    def test_a_boat_per_run_left_to_right_by_its_progress(self):
        self.assertEqual(["orchard · #56 · heal", "runwright · #192 · quick", "orchard · #49 · build",
                          "bakery · #31 · quick"], [boat["title"] for boat in _boats(_band())])

    def test_the_place_follows_the_progress(self):
        places = [boat["place"] for boat in _boats(_band())]
        self.assertEqual(["0.18", "0.35", "0.62", "0.85"], [re.search(r"([\d.]+) \*", p).group(1) for p in places])

    def test_an_unknown_progress_is_at_the_start(self):
        place = _boats(_band([_live(ORCHARD, 1, "build", None)]))[0]["place"]
        self.assertIn("+ 0 *", place)

    def test_two_runs_of_a_project_share_a_colour_and_two_projects_do_not(self):
        colours = {boat["title"]: boat["colour"] for boat in _boats(_band())}
        self.assertEqual(colours["orchard · #56 · heal"], colours["orchard · #49 · build"])
        self.assertEqual(3, len(set(colours.values())))

    def test_the_colour_follows_the_registry_order(self):
        shown = _play("return [FLEET_COLOURS, FLEET_GREY];")
        colours = [boat["colour"] for boat in _boats(_band([_live(RUNWRIGHT, 3, "quick", .9),
                                                            _live(ORCHARD, 1, "quick", .1)]))]
        self.assertEqual([shown[0][0], shown[0][2]], colours)

    def test_a_project_outside_the_registry_is_grey(self):
        grey = _play("return FLEET_GREY;")
        boat = _boats(_band([_live(OUTSIDE, 4, "quick", .5)]))[0]
        self.assertEqual((grey, f"{OUTSIDE} · #4 · quick"), (boat["colour"], boat["title"]))

    def test_a_run_without_an_issue_is_named_by_its_project_and_workflow(self):
        boat = _boats(_band([_live(ORCHARD, None, "shape", .5)]))[0]
        self.assertEqual("orchard · shape", boat["title"])

    def test_the_hover_is_also_read_without_a_mouse(self):
        self.assertIn('role="img" aria-label="orchard · #56 · heal"', _band())
        self.assertNotRegex(_band(), r'<span class="dk-scene fleet" aria-hidden')

    def test_a_finished_run_has_no_boat_any_more(self):
        self.assertEqual(3, len(_boats(_band(BUSY[1:]))))

    def test_the_words_count_the_runs(self):
        self.assertEqual("Sailing · 4 runs at sea", _words_of(_band()))
        self.assertEqual("Sailing · 1 run at sea", _words_of(_band(BUSY[:1])))
        self.assertEqual("Sailing · no run at sea", _words_of(_band([])))

    def test_an_empty_sea_has_only_its_wave(self):
        band = _band([])
        self.assertIn('<span class="dk-wave"', band)
        self.assertNotIn("dk-boat", band)

    def test_the_return_to_port_keeps_its_drawing(self):
        self.assertEqual([], _boats(_band(state="docking")))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MovingOnTest(unittest.TestCase):
    """C1 and C4: from one refresh to the next a boat slides from its old place to the new one."""

    def moves(self, reduced: bool) -> list:
        return _play(f"matchMedia = () => ({{matches:{str(reduced).lower()}}}); const moves = [];"
                     "const boat = (run, offsetLeft) => ({dataset:{run}, offsetLeft,"
                     " animate:frames => moves.push([run, frames.map(f => f.left)])});"
                     "sailOn({querySelectorAll:() => [boat('moved', 90), boat('same', 40), boat('new', 10)]},"
                     " {moved:60, same:40}); return moves;")

    def test_only_the_boat_that_moved_forward_slides(self):
        self.assertEqual([["moved", ["60px", "90px"]]], self.moves(reduced=False))

    def test_with_reduced_motion_none_slides(self):
        self.assertEqual([], self.moves(reduced=True))


def _waiting(count: int) -> list:
    projects = [MURPHY, OUTSIDE, ORCHARD]
    return [{"project": projects[n % 3], "issue": 60 + n, "title": f"Issue {n}", "workflow": "build"} for n in range(count)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WaitingToStartTest(unittest.TestCase):
    """C2 and C3: the waiting issues are at anchor, on the left."""

    def test_an_anchored_boat_per_issue_in_queue_order(self):
        boats = _boats(_band(waiting=_waiting(3)), "anchored")
        self.assertEqual(["bakery · #60 · build", f"{OUTSIDE} · #61 · build", "orchard · #62 · build"],
                         [boat["title"] for boat in boats])
        self.assertEqual(["6px", "28px", "50px"], [boat["place"] for boat in boats])

    def test_each_in_the_colour_of_its_project(self):
        band = _band(waiting=_waiting(3))
        at_sea = {boat["title"].split(" · ")[0]: boat["colour"] for boat in _boats(band)}
        anchored = {boat["title"].split(" · ")[0]: boat["colour"] for boat in _boats(band, "anchored")}
        self.assertEqual((at_sea["bakery"], at_sea["orchard"]), (anchored["bakery"], anchored["orchard"]))

    def test_only_an_anchored_boat_has_its_anchor(self):
        band = _band(waiting=_waiting(3))
        self.assertEqual(3, len(re.findall(r'<span class="dk-anchor" aria-hidden="true"[^>]*><svg[^>]*data-drawing="anchor"', band)))
        self.assertNotIn("dk-anchor", _band())

    def test_beyond_four_a_plus_n(self):
        band = _band(waiting=_waiting(9))
        self.assertEqual(4, len(_boats(band, "anchored")))
        self.assertRegex(band, r'<span class="dk-more"[^>]*>\+5</span>')
        self.assertNotIn("dk-more", _band(waiting=_waiting(4)))

    def test_the_sea_starts_after_the_anchored_boats(self):
        for count, start in ((0, 6), (3, 76), (9, 128)):
            places = {boat["place"] for boat in _boats(_band(BUSY[:1], waiting=_waiting(count)))}
            self.assertEqual({f"calc({start}px + 0.62 * (100% - {start + 28}px))"}, places)

    def test_the_words_count_those_waiting(self):
        self.assertEqual("Sailing · 4 runs at sea · 3 waiting", _words_of(_band(waiting=_waiting(3))))
        self.assertEqual("Sailing · no run at sea · 9 waiting", _words_of(_band([], waiting=_waiting(9))))

    def test_nothing_is_said_of_an_empty_or_unknown_queue(self):
        for queue in ([], None):
            band = _band(waiting=queue)
            self.assertEqual("Sailing · 4 runs at sea", _words_of(band))
            self.assertEqual([], _boats(band, "anchored"))


def _chips(html: str) -> str:
    return re.search(r'<span class="dk-chips" aria-hidden="true">(.*?)(?=<span class="dk-scene)', html, re.S).group(1)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PhoneChipsTest(unittest.TestCase):
    """C4: on a phone, a dot per live run and "⚓ N"."""

    def test_a_dot_per_run_in_the_colour_of_its_boat(self):
        band = _band(waiting=_waiting(9))
        self.assertEqual([boat["colour"] for boat in _boats(band)], re.findall(r'class="dk-dot" style="--c:([^"]+)"', _chips(band)))
        self.assertEqual("⚓ 9", _words(_chips(band)))

    def test_without_a_waiting_issue_no_anchor(self):
        self.assertNotIn("⚓", _chips(_band()))

    def test_the_return_to_port_keeps_its_drawing(self):
        self.assertNotIn("dk-chips", _band(state="docking"))


class FleetStyleTest(unittest.TestCase):

    def test_a_boat_at_sea_is_at_its_place_in_its_colour(self):
        self.assertIn("left:var(--x)", _rule(".dk-scene.fleet .dk-boat"))
        self.assertIn("color:var(--c)", _rule(".dk-scene.fleet .dk-boat"))

    def test_the_dots_replace_the_sea_on_a_phone_only(self):
        self.assertIn("display:none", _rule(".dk-chips"))
        phone = PAGE.read_text().split("/* on a phone the sea has no room")[1].split("@media (prefers-reduced-motion")[0]
        self.assertIn(".dk-scene { display:none; }", phone)
        self.assertIn(".dk-chips { display:inline-flex; }", phone)


if __name__ == "__main__":
    unittest.main()
