"""The journey of a run as a canvas, on the runs of `bakery` (the `run-journey` state of
`tests/fixtures/studio_states.py`): the page script is played in `node`, as `tests/test_studio.py` does. That fake
document has no layout: what is said and drawn is tested here, the scrolling and the widths in a real browser."""

import re
import shutil
import unittest

from tests.test_dashboard_english import _words
from tests.test_studio import _BusyMachine

LIVE = "build-42-11fe"
BUILD = ["home_worktree", "plan", "plan_gate", "worktree", "code", "sync_base", "proof", "publish", "review", "wait_ci",
         "choices", "merge_gate", "merge", "cleanup", "home_cleanup"]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class _Canvas(_BusyMachine):
    STATE = "run-journey"

    def journey(self, run):
        """The journey tab of a run, as HTML."""
        return self.play("return journeyTab(DATA, journeyOf(DATA));", data=self.get_json(f"/api/run/{run}"))

    def cards(self, run):
        """The cards of the canvas in their order: {step name: (classes, words)}."""
        canvas = self.journey(run).split('<div class="legend">')[0].split('<div class="end to"')[0]
        found = {}
        for part in canvas.split('<div class="nd ')[1:]:
            classes, name = re.match(r'([^"]*)" data-n="([^"]+)"', part).groups()
            found[name] = (classes.split(), _words(part[part.index(">") + 1:].split('<svg class="wire')[0]))
        return found


class LineTest(_Canvas):
    def test_the_steps_are_cards_on_one_line_in_the_order_of_the_workflow(self):
        """@run-journey-canvas-C1"""
        self.assertEqual(BUILD, list(self.cards(LIVE)))

    def test_each_card_is_wired_to_the_next_between_the_two_ends(self):
        """@run-journey-canvas-C1"""
        html = self.journey(LIVE)
        self.assertEqual(len(BUILD) + 1, html.count('<svg class="wire'))
        words = _words(html)
        self.assertLess(words.index("started from issue #42"), words.index("home_worktree"))
        self.assertLess(words.index("home_cleanup"), words.index("merged"))

    def test_the_cards_before_the_step_being_played_are_played_and_those_after_are_to_come(self):
        """@run-journey-canvas-C1"""
        states = [classes[-1] for classes, _ in self.cards(LIVE).values()]
        self.assertEqual(["ok"] * 6 + ["on"] + ["to"] * 8, states)

    def test_the_card_being_played_says_its_place_and_where_each_repo_is(self):
        """@run-journey-canvas-C1"""
        words = self.cards(LIVE)["proof"][1]
        for expected in ("step 7 of 15", "specs playing", "web to come"):
            self.assertIn(expected, words)

    def test_a_repo_that_played_says_its_own_result(self):
        """@run-journey-canvas-C1"""
        words = self.cards(LIVE)["code"][1]
        for expected in ("specs done", "web done"):
            self.assertIn(expected, words)

    def test_the_wire_that_leads_to_the_step_being_played_flows(self):
        """@run-journey-canvas-C1"""
        wires = re.findall(r'<svg class="wire ?([a-z]*)"', self.journey(LIVE))
        self.assertEqual(["done"] * 6 + ["live"] + [""] * 9, wires)

    def test_a_step_played_off_the_path_says_so_where_it_was_played(self):
        cards = self.cards("heal-44-0ab9")
        names = list(cards)
        self.assertEqual("report_outcome", names[names.index("diagnose") + 1])
        self.assertIn("off the path", cards["report_outcome"][1])
        self.assertNotIn("off the path", cards["diagnose"][1])


if __name__ == "__main__":
    unittest.main()
