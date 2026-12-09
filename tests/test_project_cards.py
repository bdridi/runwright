"""#143: the project cards of the sidebar. The page runs in `node`, as for English (#139)."""

import re
import shutil
import sqlite3
import unittest

from runwright.dashboard import server
from tests.test_dashboard import SCHEMA
from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words

ORCHARD, BAKERY = "acme/orchard-specs", "acme/bakery"
ALIASES = {ORCHARD: "orchard", BAKERY: "bakery"}


def _runs(project: str, running: int = 0, needing: int = 0) -> list[dict]:
    """The live runs of a project: those running, then those waiting for a decision."""
    statuses = ["running"] * running + ["escalated"] * needing
    return [{"id": f"{project}-{i}", "project": project, "status": status} for i, status in enumerate(statuses)]


def _overview(*live, **values) -> dict:
    """The overview of these live runs, with the aliases of the registry."""
    runs = [run for group in live for run in group]
    escalations = [{"run": run["id"], "project": run["project"]} for run in runs if run["status"] == "escalated"]
    return {**EMPTY_OVERVIEW, "projects": [ORCHARD, BAKERY], "aliases": ALIASES, "live": runs,
            "escalations": escalations, **values}


def _sidebar(overview: dict, chosen: str = "all") -> list[str]:
    """The cards of the sidebar, in order, this project chosen."""
    painted = _play(f"project = '{chosen}'; paintSide(); return elements['all-projects'].innerHTML + elements.projects.innerHTML;",
                    overview)
    return re.findall(r"<button\b.*?</button>", painted, re.S)


def _title(card: str) -> str:
    return re.search(r"<b>(.*?)</b>", card).group(1)


def _second_line(card: str) -> str | None:
    found = re.search(r"<small>(.*?)</small>", card)
    return found and found.group(1)


def _counters(card: str) -> str | None:
    """The counter line of a card, as it is read; None when it has none."""
    found = re.findall(r'<span class="(?:w \w+|sep)"[^>]*>(.*?)</span>', card, re.S)
    return " ".join(map(_words, found)) or None


def _rule(selector: str) -> str:
    """The first CSS rule of this selector."""
    return re.search(rf"^\s*{re.escape(selector)} \{{([^}}]*)\}}", PAGE.read_text(), re.M).group(1)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class CardTest(unittest.TestCase):
    """C1: the card."""

    def test_the_alias_as_title_and_the_full_name_below(self):
        card = _sidebar(_overview())[1]
        self.assertEqual(("orchard", ORCHARD), (_title(card), _second_line(card)))
        self.assertRegex(card, r'<span class="av"[^>]*>O</span>')
        self.assertIn(f'data-project="{ORCHARD}"', card)

    def test_all_projects_stays_on_top_with_the_machine_totals(self):
        first = _sidebar(_overview(_runs(ORCHARD, running=1), _runs(BAKERY, running=2, needing=1)))[0]
        self.assertEqual(("All projects", "2 projects"), (_title(first), _second_line(first)))
        self.assertEqual("3 running · 1 needs a decision", _counters(first))

    def test_the_chosen_card_is_the_only_one_marked(self):
        cards = _sidebar(_overview(), chosen=ORCHARD)
        self.assertEqual(["false", "true", "false"], [re.search(r'aria-pressed="(\w+)"', card).group(1) for card in cards])
        self.assertEqual([False, True, False], [card.startswith('<button class="pc on"') for card in cards])


class CardStyleTest(unittest.TestCase):
    """C1: separate and bordered cards, in a sidebar of about 300 px."""

    def test_the_sidebar_is_300_px(self):
        self.assertIn("body { display:grid; grid-template-columns:300px minmax(0, 1fr);", PAGE.read_text())

    def test_each_card_is_bordered_and_separate_the_chosen_one_highlighted(self):
        self.assertIn("border:1px solid var(--line)", _rule(".pc"))
        self.assertIn("gap:8px", _rule(".plist"))
        self.assertIn("border-color:var(--accent); background:var(--accent-bg)", _rule(".pc.on"))


def _orchard(running: int = 0, needing: int = 0) -> str:
    """The card of `orchard`, with these live runs."""
    return _sidebar(_overview(_runs(ORCHARD, running, needing)))[1]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class CountersInWordsTest(unittest.TestCase):
    """C2: the counters in words."""

    def test_a_running_run_and_nothing_for_the_decisions(self):
        self.assertEqual("1 running", _counters(_orchard(running=1)))

    def test_an_expected_decision_in_orange(self):
        card = _orchard(needing=1)
        self.assertEqual("1 needs a decision", _counters(card))
        self.assertIn('<span class="w q">', card)
        self.assertIn(".pc-w .w.q { color:var(--q); }", PAGE.read_text())

    def test_both_in_the_plural(self):
        self.assertEqual("2 running · 3 need a decision", _counters(_orchard(running=2, needing=3)))

    def test_a_waiting_run_counts_among_those_running(self):
        waiting = [{"id": "w", "project": ORCHARD, "status": "waiting"}]
        self.assertEqual("1 running", _counters(_sidebar(_overview(waiting))[1]))

    def test_nothing_alive_no_counter(self):
        cards = _sidebar(_overview(_runs(BAKERY, running=1)))
        self.assertIsNone(_counters(cards[1]))
        self.assertNotIn("pc-w", cards[1])


def _capacity(used: dict, building: int = 3, shaping: int = 2) -> dict:
    """The capacity of the overview: the lanes of `bakery` and those taken."""
    row = {"mission": None, "building": {"lanes": building, "layer": "project"},
           "shaping": {"lanes": shaping, "layer": "project"}}
    return {"machine": {"building": 10, "shaping": 10}, "projects": {BAKERY: row}, "used": {BAKERY: used},
            "findings": []}


def _lanes(card: str) -> list[tuple]:
    """Per lane of the card: what is read of it and its segments, taken or not."""
    found = re.findall(r'<span class="pc-lane (?:.*?)<span class="pc-segs"[^>]*>(.*?)</span>', card, re.S)
    labels = re.findall(r'<span class="pc-lane-t">(<span>.*?</span><b>.*?</b>)</span>', card, re.S)
    return [(_words(label), [taken == "on" for taken in re.findall(r'<i class="(\w*)">', segments)])
            for label, segments in zip(labels, found, strict=True)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LabelledLanesTest(unittest.TestCase):
    """C3: two named lanes."""

    def test_three_building_lanes_two_taken_and_two_free_shaping_lanes(self):
        card = _sidebar(_overview(capacity=_capacity({"building": 2})))[2]
        self.assertEqual([("Building 2/3", [True, True, False]), ("Shaping 0/2", [False, False])], _lanes(card))

    def test_all_projects_has_no_lanes(self):
        self.assertEqual([], _lanes(_sidebar(_overview(capacity=_capacity({})))[0]))

    def test_without_a_capacity_the_card_has_no_lanes(self):
        self.assertEqual([], _lanes(_sidebar(_overview())[2]))


class LaneStyleTest(unittest.TestCase):
    """C3: the segments of a lane share the whole width of the card equally."""

    def test_the_segments_fill_the_width(self):
        self.assertIn("display:flex; gap:3px; width:100%", _rule(".pc-segs"))
        self.assertIn("flex:1 1 0", _rule(".pc-segs i"))


HARBOR = "acme-labs/harbor-api"


def _served(aliases) -> dict:
    """The overview the server returns from a database where `orchard` and `harbor-api` have a run, with this
    provider."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.executemany("INSERT INTO runs(id, workflow, family, project, status) VALUES (?, 'build', 'building', ?, 'running')",
                           [("r1", ORCHARD), ("r2", HARBOR)])
    overview = server.overview(connection, aliases=aliases)
    connection.close()
    return {**EMPTY_OVERVIEW, **{key: overview[key] for key in ("projects", "live", "escalations", "aliases")}}


def _names(cards: list[str]) -> list[tuple]:
    return [(_title(card), _second_line(card)) for card in cards[1:]]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class UnknownProjectTest(unittest.TestCase):
    """C4: a project the registry does not know."""

    def test_its_full_name_as_title_without_a_second_line(self):
        cards = _sidebar(_served(lambda: ALIASES))
        self.assertEqual([(HARBOR, None), ("orchard", ORCHARD)], _names(cards))
        self.assertEqual("1 running", _counters(cards[2]))

    def test_a_failing_alias_provider_leaves_the_full_names(self):
        def broken():
            raise OSError("config.toml is unreadable")

        cards = _sidebar(_served(broken))
        self.assertEqual("All projects", _title(cards[0]))
        self.assertEqual([(HARBOR, None), (ORCHARD, None)], _names(cards))
