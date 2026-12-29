"""The questions of a run on its journey canvas: the bubbles above the cards, on the runs of `bakery` (the `run-journey`
state of `tests/fixtures/studio_states.py`), the page script played in `node`."""

import json
import re
import unittest

from tests.test_dashboard_english import _words
from tests.test_run_journey_canvas import blocks
from tests.test_run_journey_returns import _Returns
from tests.test_studio import PAGE

ASKED, ON_A_DECISION, DONE = "build-42-c0de", "build-42-a5c0", "build-42-f1a7"
QUIET = "build-42-11fe"
BUBBLE = re.compile(r'<span class="sat ([^"]*)">(<span class="tile">.*?</span>)(.*?)</span>(?=<span class="sat |</div>)')


def question(node, to, count=1, waits=False):
    return {"node": node, "to": to, "count": count, "waits": waits}


def read(html):
    """The bubbles of a card: (classes, icon, words)."""
    return [(classes.split(), re.search(r"#i-(\w+)", tile).group(1), _words(said))
            for classes, tile, said in BUBBLE.findall(html)]


class _Bubbles(_Returns):
    def bubbles(self, run):
        """{step name: its bubbles}, for the steps that have any."""
        cards = self.journey(run).split('<div class="nd ')[1:]
        return {re.search(r'data-n="([^"]+)"', card).group(1): read(card.split('<div class="hd">')[0])
                for card in cards if '<div class="sats' in card}

    def sats(self, rows, stacked=False):
        return self.play(f"return sats({json.dumps({'rows': rows, 'stacked': stacked})});")


class BubbleTest(_Bubbles):
    def test_each_step_holds_a_bubble_per_one_asked_above_its_name(self):
        """@run-journey-returns-and-questions-C3"""
        self.assertEqual({
            "plan": [(["r-product"], "agent", "asked the product ×2"), (["r-you"], "you", "asked you ×1")],
            "code": [(["r-architect"], "agent", "asked the architect ×3"),
                     (["r-product", "wait"], "agent", "asked the product ×1 · waits for an answer")],
        }, self.bubbles(ASKED))

    def test_a_question_draws_no_wire(self):
        """@run-journey-returns-and-questions-C3"""
        self.assertEqual(3, len(self.wires(ASKED)))

    def test_the_header_ends_with_the_questions_of_the_run(self):
        """@run-journey-returns-and-questions-C3"""
        self.assertEqual("9 of 15 steps played · 4 detours · 7 questions", self.header(ASKED))

    def test_on_a_run_that_waits_on_a_decision_the_open_question_still_waits(self):
        """@run-journey-returns-and-questions-C2"""
        self.assertIn("wait", self.bubbles(ON_A_DECISION)["code"][1][0])

    def test_on_a_done_run_no_bubble_waits_and_the_counts_stay(self):
        """@run-journey-returns-and-questions-C2"""
        self.assertEqual([(["r-architect"], "agent", "asked the architect ×3"),
                          (["r-product"], "agent", "asked the product ×1")], self.bubbles(DONE)["code"])

    def test_a_run_with_no_question_and_no_return_shows_neither(self):
        """@run-journey-returns-and-questions-C3"""
        html = self.journey(QUIET)
        for absent in ('class="sats', 'class="backs', " asks"):
            with self.subTest(absent):
                self.assertNotIn(absent, html.split('<div class="legend">')[0])
        self.assertEqual("6 of 15 steps played", self.header(QUIET))

    def test_the_first_mate_and_the_captain_are_named_when_they_held_it(self):
        """@run-journey-returns-and-questions-C3"""
        html = self.sats([question("code", "first-mate"), question("code", "captain", waits=True)])
        self.assertEqual(["asked the first-mate ×1", "asked the captain ×1 · waits for an answer"],
                         [words for _, _, words in read(html)])

    def test_a_bubble_stays_one_whatever_the_count(self):
        """@run-journey-returns-and-questions-C3"""
        bubbles = read(self.sats([question("code", "architect", 96)]))
        self.assertEqual(["asked the architect ×96"], [words for _, _, words in bubbles])

    def test_a_role_is_never_written_as_markup(self):
        self.assertNotIn("<i>", self.sats([question("code", "<i>")]))


class StackTest(_Bubbles):
    def stacked(self, rows, steps=("plan", "code", "proof", "review")):
        return self.play(f"return bubblesOf({json.dumps([{'name': name} for name in steps])}, {json.dumps(rows)})"
                         ".map(bubbles => bubbles.stacked);")

    def test_bubbles_stand_in_a_row_when_the_next_step_with_bubbles_is_far_enough(self):
        rows = [question("plan", "product"), question("plan", "architect"), question("proof", "product")]
        self.assertEqual([False] * 4, self.stacked(rows))

    def test_they_stand_one_above_the_other_when_it_is_closer_than_one_step_per_bubble(self):
        rows = [question("plan", "product"), question("plan", "architect"), question("code", "product")]
        self.assertEqual([True, False, False, False], self.stacked(rows))

    def test_a_wait_takes_the_room_of_one_more_bubble(self):
        rows = [question("plan", "product", waits=True), question("code", "product")]
        self.assertEqual([True, False, False, False], self.stacked(rows))

    def test_the_stage_leaves_room_above_for_the_highest_stack(self):
        data = self.get_json(f"/api/run/{ASKED}")
        data["questions"] += [question("worktree", "architect"), question("worktree", "product")]
        html = self.play("return journeyTab(DATA, journeyOf(DATA));", data=data)
        self.assertIn('<div class="scroller asks" style="--stack:2"', html)
        self.assertIn('<div class="sats stack">', html)


class BubbleStylesheetTest(unittest.TestCase):
    CSS = PAGE.read_text().split("<style>")[1].split("</style>")[0]

    def test_a_waiting_bubble_pulses_only_without_reduced_motion(self):
        """@run-journey-returns-and-questions-C3"""
        moving, still = blocks(self.CSS, "prefers-reduced-motion: no-preference")
        self.assertRegex(moving, r"\.journey \.sat\.wait \{ animation:sat-ask ")
        self.assertNotRegex(still, r"\.sat[^}]*animation")

    def test_a_bubble_takes_its_own_colour_never_that_of_its_card(self):
        """@run-journey-returns-and-questions-C3"""
        self.assertIn("--r:initial;", self.CSS)
        self.assertIn("--q:var(--r, var(--script))", self.CSS)
        self.assertIn(".journey .r-you { --r:var(--brand); }", self.CSS)


if __name__ == "__main__":
    unittest.main()
