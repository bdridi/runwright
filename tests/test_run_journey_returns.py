"""The returns of a run on its journey canvas: the red wires under the line, on the runs of `bakery` (the `run-journey`
state of `tests/fixtures/studio_states.py`), the page script played in `node`."""

import json
import re
import unittest

from tests.test_dashboard_english import _words
from tests.test_run_journey_canvas import _Canvas, blocks
from tests.test_studio import PAGE

ONE_RETURN = "build-42-bac1"
FOUR_RETURNS, ON_A_DECISION, DONE = "build-42-c0de", "build-42-a5c0", "build-42-f1a7"
CODE, PROOF, REVIEW, WAIT_CI = 4, 6, 8, 9


def centre(index):
    """The middle of the card of the step `index`: the start, then a wire and a card per step."""
    return 92 + 58 + (214 + 58) * index + 107


class _Returns(_Canvas):
    def backs(self, run):
        """What is drawn under the line, as HTML; "" without any return."""
        found = re.search(r'<div class="backs".*?</div>', self.journey(run), re.S)
        return found.group(0) if found else ""

    def wires(self, run):
        """The wires under the line: {label: (classes of the wire, x it leaves from, x it arrives at)}."""
        backs = self.backs(run)
        paths = re.findall(r'<path class="back ?([a-z ]*)" d="M([\d.]+) [^"]* H[\d.]+ Q([\d.]+) [^"]*"', backs)
        labels = [_words(label) for label in re.findall(r'<span class="pill[^"]*"[^>]*>(.*?)</span>', backs)]
        return {label: (classes.split(), float(start), float(end))
                for label, (classes, start, end) in zip(labels, paths, strict=True)}

    def shapes(self, run):
        """Each wire as drawn: (x it leaves from, x it arrives at, depth it runs at)."""
        return [(float(start), float(end), float(depth)) for start, depth, end in re.findall(
            r'd="M([\d.]+) 4 V[\d.]+ Q[\d.]+ ([\d.]+) [\d.]+ [\d.]+ H[\d.]+ Q([\d.]+) ', self.backs(run))]

    def header(self, run):
        return _words(self.journey(run).split('<div class="ph">')[1].split("<button")[0]).removeprefix("Journey ")


def crosses(one, other):
    """Whether a vertical part of `one` cuts the horizontal part of `other`."""
    (start, end, depth), (left, right, level) = one, (min(other[:2]), max(other[:2]), other[2])
    return level < depth and any(left < x < right for x in (start, end))


def journey_of(moves, results):
    """The data of a live run of a two-step workflow, `code` then `review`, whose `review` returned each of `results`;
    `moves` is where the workflow sends each result of `review`."""
    on = [{"result": "approved", "next": "done", "max": None}]
    on += [{"result": result, "next": "code", "max": limit} for result, limit in moves.items()]
    flow = {"start": "code", "nodes": [
        {"name": "code", "kind": "role", "target": "developer", "on": [{"result": "done", "next": "review"}]},
        {"name": "review", "kind": "role", "target": "reviewer", "on": on}]}
    events = []
    for minute, result in enumerate(results):
        at = f"2026-12-30T10:{minute:02}:00+00:00"
        for node, word in (("code", "done"), ("review", result)):
            events += [{"at": at, "kind": "node_started", "node": node, "data": {}},
                       {"at": at, "kind": "node_result", "node": node, "data": {"result": word}}]
    events.append({"at": "2026-12-30T11:00:00+00:00", "kind": "node_started", "node": "code", "data": {}})
    return {"flow": flow, "repos": [], "events": events, "run": {"id": "r", "status": "running", "node": "code"}}


class GroupedReturnsTest(_Returns):
    def test_one_wire_per_step_that_sent_back_all_arriving_under_the_step_played_again(self):
        """@run-journey-returns-and-questions-C2"""
        wires = self.wires(FOUR_RETURNS)
        self.assertEqual({"rejected ×2", "proof red ×1", "CI red ×1 → back to code"}, set(wires))
        leaves = {"rejected ×2": REVIEW, "proof red ×1": PROOF, "CI red ×1 → back to code": WAIT_CI}
        for label, (_, start, end) in wires.items():
            with self.subTest(label):
                self.assertAlmostEqual(centre(leaves[label]), start, delta=30)
                self.assertAlmostEqual(centre(CODE), end, delta=30)
        self.assertEqual(3, len({end for _, _, end in wires.values()}))

    def test_only_the_latest_return_is_strong_and_flows(self):
        """@run-journey-returns-and-questions-C2"""
        looks = {label: classes for label, (classes, _, _) in self.wires(FOUR_RETURNS).items()}
        self.assertEqual({"rejected ×2": ["old"], "proof red ×1": ["old"], "CI red ×1 → back to code": ["flowing"]},
                         looks)
        self.assertEqual(2, self.backs(FOUR_RETURNS).count('<span class="pill old"'))

    def test_the_wires_are_stacked_so_that_none_crosses_another(self):
        """@run-journey-returns-and-questions-C2"""
        shapes = self.shapes(FOUR_RETURNS)
        self.assertEqual(3, len({depth for _, _, depth in shapes}))
        self.assertEqual([], [(one, other) for one in shapes for other in shapes if one != other and crosses(one, other)])

    def test_the_step_played_again_and_the_header_count_every_return(self):
        """@run-journey-returns-and-questions-C2"""
        self.assertIn("played ×5", self.cards(FOUR_RETURNS)["code"][1])
        self.assertTrue(self.header(FOUR_RETURNS).startswith("9 of 15 steps played · 4 detours"))

    def test_on_a_run_that_waits_on_a_decision_the_latest_return_stays_strong_and_does_not_flow(self):
        """@run-journey-returns-and-questions-C2"""
        looks = {label: classes for label, (classes, _, _) in self.wires(ON_A_DECISION).items()}
        self.assertEqual({"rejected ×2": ["old"], "proof red ×1": ["old"], "CI red ×1 → back to code": []}, looks)

    def test_on_a_done_run_every_wire_is_pale_and_still(self):
        """@run-journey-returns-and-questions-C2"""
        looks = {label: classes for label, (classes, _, _) in self.wires(DONE).items()}
        self.assertEqual({"rejected ×2": ["old"], "proof red ×1": ["old"], "CI red ×1": ["old"]}, looks)

    def test_a_result_past_the_passes_allowed_went_to_the_owner_and_is_no_return(self):
        data = journey_of({"rejected": 1}, ["rejected", "rejected"])
        self.assertEqual([1], self.play("return returnsOf(DATA, journeyOf(DATA)).map(one => one.nth);", data=data))

    def test_without_a_limit_the_sentence_stops_at_where_it_leads(self):
        data = journey_of({"revise": None}, ["revise"])
        self.assertEqual(["review returned revise → back to code"], self.play(
            "const j = journeyOf(DATA); return wiresOf(returnsOf(DATA, j), j, true).map(wire => wire.label);", data=data))

    def test_several_results_of_one_step_share_a_wire_and_a_label(self):
        data = journey_of({"rejected": None, "revise": None}, ["rejected", "revise", "rejected"])
        self.assertEqual(["rejected ×2, review revise ×1 → back to code"], self.play(
            "const j = journeyOf(DATA); return wiresOf(returnsOf(DATA, j), j, true).map(wire => wire.label);", data=data))


class PhoneMarkupTest(_Returns):
    def lines(self, run):
        """{step name: the red lines its card holds}."""
        cards = self.journey(run).split('<div class="nd ')[1:]
        found = {re.search(r'data-n="([^"]+)"', card).group(1): [_words(line) for line in re.findall(
            r'<div class="ret">(.*?)</div>', card)] for card in cards}
        return {name: lines for name, lines in found.items() if lines}

    def test_each_card_a_wire_leaves_holds_its_line_which_says_where_it_leads(self):
        """@run-journey-returns-and-questions-C4"""
        self.assertEqual({"proof": ["↩ proof red ×1 → back to code"], "review": ["↩ rejected ×2 → back to code"],
                          "wait_ci": ["↩ CI red ×1 → back to code"]}, self.lines(FOUR_RETURNS))

    def test_the_line_of_an_only_return_is_short_and_says_where_it_leads_on_a_done_run_too(self):
        """@run-journey-returns-and-questions-C4"""
        self.assertEqual({"review": ["↩ rejected ×1 → back to code"]}, self.lines(ONE_RETURN))
        self.assertEqual(3, len(self.lines(DONE)))


class ReturnStylesheetTest(unittest.TestCase):
    CSS = PAGE.read_text().split("<style>")[1].split("</style>")[0]

    def test_on_a_phone_no_wire_is_drawn_and_the_cards_hold_the_lines_and_the_bubbles(self):
        """@run-journey-returns-and-questions-C4"""
        phone, wide = blocks(self.CSS, "max-width:700px")
        self.assertIn(".journey .ret { display:none; }", wide)
        for rule in (".journey .backs { display:none; }", ".journey .ret { display:block;",
                     ".journey .sats, .journey .sats.stack { position:static; flex-direction:row; flex-wrap:wrap;",
                     ".journey .sats::after { display:none; }", ".journey .scroller.asks { padding-top:16px; }"):
            with self.subTest(rule):
                self.assertIn(rule, phone)

    def test_a_wire_flows_only_without_reduced_motion(self):
        """@run-journey-returns-and-questions-C2"""
        moving, still = blocks(self.CSS, "prefers-reduced-motion: no-preference")
        self.assertRegex(moving, r"\.journey \.back\.flowing \{ animation:back-flow ")
        self.assertNotRegex(still, r"\.back[^}]*animation")

    def test_a_pale_wire_is_thin_and_its_label_keeps_readable_words(self):
        """@run-journey-returns-and-questions-C2"""
        self.assertIn(".journey .back.old { opacity:.5; stroke-width:2; }", self.CSS)
        self.assertRegex(self.CSS, r"\.journey \.pill\.old \{ border-color:[^}]*; font-weight:500; \}")


class OneReturnTest(_Returns):
    def test_a_wire_leaves_the_step_that_sent_back_and_arrives_with_an_arrow_under_the_one_played_again(self):
        """@run-journey-returns-and-questions-C1"""
        self.assertEqual([(["flowing"], centre(REVIEW), centre(CODE))], list(self.wires(ONE_RETURN).values()))
        self.assertIn('marker-end="url(#i-tip)"', self.backs(ONE_RETURN))

    def test_the_only_return_of_a_live_run_is_said_in_a_sentence(self):
        """@run-journey-returns-and-questions-C1"""
        self.assertEqual(["review returned rejected on web → back to code · pass 1 of 2 allowed"],
                         list(self.wires(ONE_RETURN)))

    def test_the_step_played_again_says_how_many_times(self):
        """@run-journey-returns-and-questions-C1"""
        self.assertIn("played ×2", self.cards(ONE_RETURN)["code"][1])
        self.assertNotIn("played ×", self.cards(ONE_RETURN)["review"][1])

    def test_the_header_counts_the_steps_played_ok_or_not_and_the_detours(self):
        """@run-journey-returns-and-questions-C1"""
        self.assertEqual("8 of 15 steps played · 1 detour", self.header(ONE_RETURN))

    def test_the_wire_of_the_line_to_the_step_being_played_is_solid_when_the_return_flows_to_it(self):
        """@run-journey-returns-and-questions-C1"""
        wires = re.findall(r'<svg class="wire ?([a-z]*)"', self.journey(ONE_RETURN))
        self.assertEqual(["done"] * 9, wires[:9])
        self.assertNotIn("live", wires)

    def test_a_step_off_the_path_and_played_again_says_both_in_one_mark(self):
        passes = [{"result": "ok", "at": "", "end": "", "units": {}}] * 2
        step = {"name": "resolve", "node": {"kind": "role", "target": "developer"}, "state": "ok", "played": passes,
                "seconds": 0, "perRepo": None, "offPath": True}
        card = self.play(f"return card({json.dumps(step)}, 0, 1, []);")
        self.assertEqual(1, card.count('<span class="x">'))
        self.assertIn('<span class="x">off the path · played ×2</span>', card)


if __name__ == "__main__":
    unittest.main()
