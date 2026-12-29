"""The journey of a run as a canvas, on the runs of `bakery` (the `run-journey` state of
`tests/fixtures/studio_states.py`): the page script is played in `node`, as `tests/test_studio.py` does. That fake
document has no layout: what is said and drawn is tested here, the scrolling and the widths in a real browser."""

import json
import re
import shutil
import unittest

from tests.test_dashboard_english import _words
from tests.test_studio import PAGE, _BusyMachine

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

    def icons(self, run):
        """The icon of the tile of each card: {step name: "agent" | "script" | "gate"}."""
        return dict(re.findall(r'data-n="([^"]+)">.*?<span class="tile"><svg[^>]*><use href="#i-(\w+)"', self.journey(run),
                               re.S))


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

    def test_a_repo_the_failed_step_never_reached_is_still_to_come(self):
        """@run-journey-canvas-C1"""
        words = self.cards("build-42-fa11")["proof"][1]
        for expected in ("specs red", "web to come"):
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


class KindTest(_Canvas):
    def test_each_kind_has_its_icon_its_word_and_who_plays_it(self):
        """@run-journey-canvas-C2"""
        cards = self.cards(LIVE)
        icons = self.icons(LIVE)
        for name, classes, icon, words in (
                ("code", ["agent", "r-developer"], "agent", "agent code an agent in the developer role"),
                ("plan", ["agent", "r-architect"], "agent", "agent plan an agent in the architect role"),
                ("review", ["agent", "r-reviewer"], "agent", "agent review an agent in the reviewer role"),
                ("proof", ["script"], "script", "script proof runs without an agent"),
                ("plan_gate", ["gate"], "gate", "gate plan_gate skipped by the policy"),
                ("merge_gate", ["gate"], "gate", "gate merge_gate your call or the policy")):
            with self.subTest(name):
                self.assertEqual(classes, cards[name][0][:-1])
                self.assertEqual(icon, icons[name])
                self.assertTrue(cards[name][1].replace(" ✓ ", " ").startswith(words), cards[name][1])

    def test_a_role_without_a_colour_of_its_own_still_reads_as_an_agent(self):
        """@run-journey-canvas-C2"""
        step = {"name": "write", "node": {"kind": "role", "target": "writer"}, "state": "to", "played": [],
                "perRepo": None, "offPath": False}
        card = self.play(f"return card({json.dumps(step)}, 0, 1, []);")
        self.assertIn('class="nd agent r-writer to"', card)
        self.assertIn("agent write an agent in the writer role", _words(card))
        self.assertIn("color:var(--r, var(--script))", PAGE.read_text())

    def test_each_role_colour_and_each_kind_colour_exists_in_both_themes(self):
        """@run-journey-canvas-C2"""
        page = PAGE.read_text()
        for token in ("architect", "developer", "reviewer", "product", "diagnoser", "script", "gate"):
            with self.subTest(token):
                self.assertEqual(2, page.count(f"--{token}:#"))

    def test_the_legend_tells_the_kinds_the_roles_of_the_run_and_the_states(self):
        """@run-journey-canvas-C2"""
        legend = _words(self.journey(LIVE).split('<div class="legend">')[1].split("</section>")[0])
        self.assertEqual("script: no agent gate: you or the policy architect developer reviewer ✓ played, ok "
                         "✕ played, not ok playing now waits on a decision to come", legend)


class EndsTest(_Canvas):
    def ends(self, run):
        """The words of the two ends of the line, and whether the last one is filled."""
        (_, start), (last, end) = re.findall(r'<div class="end( done| to)?">(.*?)</div>', self.journey(run), re.S)
        return _words(start), _words(end), last == " done"

    def test_a_live_build_ends_with_merged_to_come(self):
        """@run-journey-canvas-C5"""
        self.assertEqual(("started from issue #42", "merged", False), self.ends(LIVE))

    def test_a_done_build_ends_with_merged_filled_and_solid_up_to_it(self):
        """@run-journey-canvas-C5"""
        self.assertEqual(("started from issue #42", "merged", True), self.ends("build-42-d07e"))
        self.assertEqual("done", re.findall(r'<svg class="wire ?([a-z]*)"', self.journey("build-42-d07e"))[-1])

    def test_a_workflow_without_a_merge_ends_with_done(self):
        """@run-journey-canvas-C5"""
        self.assertEqual(("started from issue #43", "done", True), self.ends("qualify-43-0b1e"))

    def test_a_run_that_ended_without_its_merge_never_says_merged(self):
        """@run-journey-canvas-C5"""
        self.assertEqual(("started from issue #44", "done", True), self.ends("heal-44-0ab9"))

    def test_a_run_without_an_issue_starts_from_a_request(self):
        """@run-journey-canvas-C5"""
        self.assertEqual(("started from a request", "merged", False), self.ends("shape-req-ba4e"))


class OldRunEndsTest(_Canvas):
    STATE = "busy-machine"

    def test_a_done_run_that_kept_no_journal_ends_with_what_its_workflow_does(self):
        """@run-journey-canvas-C5"""
        self.assertIn('<div class="end done">', self.journey("build-100-0"))
        self.assertIn("merged", _words(self.journey("build-100-0").split('<div class="end done">')[1].split("</div>")[0]))


class _Focus(_Canvas):
    def focus(self, run):
        """The step the canvas of a run opens on, what the header reads and what the button back to it reads."""
        return self.play("const f = focusOf(DATA.run, journeyOf(DATA)); return [f.step.name, f.header, f.button];",
                         data=self.get_json(f"/api/run/{run}"))


class FocusTest(_Focus):
    def test_a_run_playing_a_step_opens_on_it_and_names_the_repo(self):
        """@run-journey-canvas-C1"""
        self.assertEqual(["proof", "now: proof · on specs", "back to the step being played"], self.focus(LIVE))

    def test_a_done_run_opens_on_the_last_step_it_played(self):
        """@run-journey-canvas-C6"""
        self.assertEqual(["home_cleanup", "last step: home_cleanup", "back to the last step: home_cleanup"],
                         self.focus("build-42-d07e"))

    def test_a_run_that_waits_on_a_decision_opens_on_the_step_that_waits(self):
        """@run-journey-canvas-C6"""
        self.assertEqual(["plan_gate", "waits: plan_gate", "back to the step that waits: plan_gate"],
                         self.focus("build-42-9a7e"))

    def test_a_failed_run_opens_on_the_step_it_stopped_on(self):
        """@run-journey-canvas-C6"""
        self.assertEqual(["proof", "stopped on: proof", "back to the step it stopped on: proof"],
                         self.focus("build-42-fa11"))

    def test_the_header_is_a_button_that_brings_back_to_that_step(self):
        """@run-journey-canvas-C6"""
        html = self.journey("build-42-9a7e")
        self.assertIn('<button type="button" class="chip nowchip ask" data-act="focus">waits: plan_gate</button>', html)
        self.assertIn('data-run="build-42-9a7e" data-step="plan_gate"', html)

    def test_the_step_that_waits_says_so_and_nothing_plays_nor_flows(self):
        """@run-journey-canvas-C6"""
        classes, words = self.cards("build-42-9a7e")["plan_gate"]
        self.assertEqual("q", classes[-1])
        self.assertIn("waits on a decision", words)
        self.assertNotIn("on", [kept[-1] for kept, _ in self.cards("build-42-9a7e").values()])
        self.assertNotIn('<svg class="wire live"', self.journey("build-42-9a7e"))


class ParkedFocusTest(_Focus):
    STATE = "busy-machine"

    def test_a_parked_run_opens_on_the_step_it_stopped_on(self):
        """@run-journey-canvas-C6"""
        self.assertEqual(["plan", "stopped on: plan", "back to the step it stopped on: plan"],
                         self.focus("build-88-9bd1"))


class KeptPlaceTest(_Canvas):
    def moves(self, kept, run="a", step="proof", on_former=False):
        return self.play(f"return movesToStep({json.dumps(kept)}, {json.dumps(run)}, {json.dumps(step)}, "
                         f"{json.dumps(on_former)});")

    def test_a_run_just_opened_goes_to_its_step(self):
        """@run-journey-canvas-C1"""
        self.assertTrue(self.moves(None))
        self.assertTrue(self.moves({"run": "b", "step": "proof", "left": 90}))

    def test_a_repaint_keeps_the_place_the_director_scrolled_to(self):
        """@run-journey-canvas-C1"""
        self.assertFalse(self.moves({"run": "a", "step": "proof", "left": 90}))
        self.assertFalse(self.moves({"run": "a", "step": "code", "left": 90}))

    def test_the_canvas_follows_the_run_when_it_was_still_on_the_former_step(self):
        """@run-journey-canvas-C1"""
        self.assertTrue(self.moves({"run": "a", "step": "code", "left": 90}, on_former=True))

    def test_a_run_with_no_step_to_name_stays_where_it_is(self):
        self.assertFalse(self.moves(None, step=""))

    def test_the_cards_on_screen_are_those_whose_centre_is(self):
        """@run-journey-canvas-C3"""
        centres = [100, 370, 640, 910]
        for left, seen in ((0, [0, 1]), (300, [1, 2]), (600, [2, 3]), (2000, None)):
            with self.subTest(left):
                self.assertEqual(seen, self.play(f"return onScreen({centres}, {left}, 500);"))


class MinimapTest(_Canvas):
    def points(self, run):
        """The points of the mini-map in their order: (classes, step, label)."""
        return [(classes.split(), name, label) for classes, name, label in re.findall(
            r'<button type="button" class="([^"]*)" data-act="goto" data-n="([^"]+)" aria-label="([^"]+)"',
            self.journey(run))]

    def test_there_is_one_point_per_step_above_the_line(self):
        """@run-journey-canvas-C3"""
        self.assertEqual(BUILD, [name for _, name, _ in self.points(LIVE)])
        html = self.journey(LIVE)
        self.assertLess(html.index('<div class="map">'), html.index('<div class="stage">'))

    def test_a_point_has_the_shape_of_its_kind_and_the_fill_of_its_state(self):
        """@run-journey-canvas-C3"""
        points = {name: (classes, label) for classes, name, label in self.points(LIVE)}
        self.assertEqual((["agent", "ok", "reached"], "code: played, ok"), points["code"])
        self.assertEqual((["script", "on", "reached"], "proof: playing now"), points["proof"])
        self.assertEqual((["gate", "to"], "merge_gate: to come"), points["merge_gate"])

    def test_the_point_of_the_step_that_waits_is_orange(self):
        """@run-journey-canvas-C6"""
        points = {name: classes for classes, name, _ in self.points("build-42-9a7e")}
        self.assertEqual(["gate", "q", "reached"], points["plan_gate"])
        self.assertIn(".journey .map .q i { background:var(--ask);", PAGE.read_text())

    def test_the_buttons_go_earlier_back_to_the_step_and_later(self):
        """@run-journey-canvas-C3"""
        nav = self.journey(LIVE).split('<div class="nav">')[1].split("</div>")[0]
        self.assertEqual(['data-act="slide" data-dir="-1" aria-label="Earlier steps"',
                          'data-act="focus" aria-label="back to the step being played" title="back to the step being played"',
                          'data-act="slide" data-dir="1" aria-label="Later steps"'],
                         re.findall(r'<button type="button" ([^>]*)>', nav))


def blocks(css, query):
    """The body of each `@media` block of the stylesheet that has this query, and the stylesheet without them."""
    inside, outside, kept = [], "", 0
    for found in re.finditer(rf"@media \({re.escape(query)}\) \{{", css):
        depth, at = 1, found.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[at], 0)
            at += 1
        inside.append(css[found.end():at - 1])
        outside, kept = outside + css[kept:found.start()], at
    return "\n".join(inside), outside + css[kept:]


class StylesheetTest(unittest.TestCase):
    CSS = PAGE.read_text().split("<style>")[1].split("</style>")[0]

    def test_on_a_phone_the_chain_goes_down_and_there_is_no_mini_map(self):
        """@run-journey-canvas-C4"""
        phone, _ = blocks(self.CSS, "max-width:700px")
        for rule in (".journey .map, .journey .nav, .journey .stage::before, .journey .stage::after { display:none; }",
                     ".journey .flow { flex-direction:column; align-items:stretch; width:auto; }",
                     ".journey .scroller { overflow:visible;",
                     ".journey .nd { width:auto;",
                     ".journey .wire { transform:rotate(90deg);"):
            with self.subTest(rule):
                self.assertIn(rule, phone)

    def test_the_card_being_played_pulses_and_its_wire_flows_only_without_reduced_motion(self):
        """@run-journey-canvas-C4"""
        moving, still = blocks(self.CSS, "prefers-reduced-motion: no-preference")
        self.assertRegex(moving, r"\.journey \.nd\.on::after \{ animation:card-pulse ")
        self.assertRegex(moving, r"\.journey \.wire\.live line \{ animation:wire-flow ")
        journey_rules = [rule for rule in still.split("}") if ".journey" in rule]
        self.assertEqual([], [rule for rule in journey_rules if re.search(r"animation|transition|smooth", rule)])


if __name__ == "__main__":
    unittest.main()
