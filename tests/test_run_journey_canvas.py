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


if __name__ == "__main__":
    unittest.main()
