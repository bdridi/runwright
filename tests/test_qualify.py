"""Tests of `qualify` (#124): an Opportunity studied as a product hypothesis, with a verdict among five."""

import unittest
from pathlib import Path
from types import SimpleNamespace

from runwright import actions, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.engine import Run, RunState
from runwright.roles import load_roles
from tests.test_e2e import PROJECT, BenchWithoutCi, done
from tests.test_rework import ReworkCase

FIVE = "pursue, reshape, not yet, drop, director decides"
ROOT = Path(__file__).resolve().parent.parent
SECTIONS = ("Hypothesis", "Value", "Limits", "Alternatives", "do nothing", "Improvements", "Architect's view", "Proof")


def _prompts() -> dict:
    """The instructions of the `qualify.yaml` nodes that play a role."""
    nodes = workflow.load(ROOT / "workflows" / "qualify.yaml").nodes
    return {name: node.prompt for name, node in nodes.items() if node.prompt}


def _in_qualify(role) -> str:
    """The "In qualify" section of a role's skill."""
    skill = (ROOT / "skills" / role / "SKILL.md").read_text(encoding="utf-8")
    return skill.split("## In qualify")[1].split("\n## ")[0]


def _ctx(host, data=None, reports=None):
    """The context of an action: issue #90 and the last report of the run, that of node `verdict`."""
    if reports is None:
        reports = {"verdict": {"result": "done", "summary": "s", **({"data": data} if data else {})}}
    state = SimpleNamespace(project=PROJECT, issue=90, context={"reports": reports})
    return SimpleNamespace(state=state, ports=SimpleNamespace(code_host=host))


class MarkTheVerdict(unittest.TestCase):
    """C3: a single `verdict:*` label, and nothing set without a known verdict."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.issue = self.host.add_issue(PROJECT, 90, type="Opportunity")

    def mark(self, verdict):
        return actions.mark_verdict(_ctx(self.host, {"verdict": verdict}))

    def label_calls(self):
        return [call[0] for call in self.host.calls if call[0] in ("add_label", "remove_label")]

    def test_c3_the_verdict_becomes_a_label(self):
        outcome = self.mark("reshape")
        self.assertEqual(("ok", {"verdict": "reshape", "label": "verdict:reshape"}), (outcome.result, outcome.data))
        self.assertEqual(["verdict:reshape"], self.issue.labels)

    def test_c3_the_spaces_of_the_verdict_become_dashes(self):
        for verdict, label in (("not yet", "verdict:not-yet"), ("director decides", "verdict:director-decides")):
            with self.subTest(verdict=verdict):
                self.assertEqual(label, actions.verdict_label(verdict))

    def test_c3_the_new_verdict_replaces_the_old_one_and_keeps_the_other_labels(self):
        self.issue.labels.extend(["verdict:reshape", "filed-by:x"])
        self.mark("pursue")
        self.assertEqual(["filed-by:x", "verdict:pursue"], sorted(self.issue.labels))

    def test_c4_not_yet_turns_an_opportunity_into_an_idea(self):
        outcome = self.mark("not yet")
        self.assertEqual(("Idea", ["verdict:not-yet"]), (self.issue.type, self.issue.labels))
        self.assertEqual({"verdict": "not yet", "label": "verdict:not-yet", "type": "Idea"}, outcome.data)

    def test_c4_another_verdict_keeps_the_opportunity(self):
        for verdict in ("pursue", "reshape", "drop", "director decides"):
            with self.subTest(verdict=verdict):
                self.assertNotIn("type", self.mark(verdict).data)
                self.assertEqual("Opportunity", self.issue.type)

    def test_c4_not_yet_leaves_the_type_of_another_issue(self):
        self.issue.type = "Feature"  # a qualify launched by hand
        self.mark("not yet")
        self.assertEqual(("Feature", ["verdict:not-yet"]), (self.issue.type, self.issue.labels))

    def test_c3_replaying_the_action_changes_nothing(self):
        self.mark("not yet")
        self.mark("not yet")
        self.assertEqual(["verdict:not-yet"], self.issue.labels)

    def test_c3_an_unknown_verdict_raises_without_touching_the_labels(self):
        self.issue.labels.append("verdict:reshape")
        with self.assertRaisesRegex(ValueError, f"verdict 'maybe' is not one of {FIVE}"):
            self.mark("maybe")
        self.assertEqual([], self.label_calls())

    def test_c3_a_missing_verdict_raises_without_touching_the_labels(self):
        for name, reports in (("no report", {}), ("no data", {"verdict": {"result": "done"}}),
                              ("no verdict", {"verdict": {"result": "done", "data": {"size": "small"}}})):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, f"the report gives no verdict: it must be one of {FIVE}"):
                    actions.mark_verdict(_ctx(self.host, reports=reports))
                self.assertEqual([], self.label_calls())


class QualifyEndToEnd(unittest.TestCase):
    """C3: the verdict is checked and labelled before the comment and the status."""

    def setUp(self):
        self.bench = BenchWithoutCi()
        self.bench.host.add_issue(PROJECT, 90, "Let the captain retry a failed run", type="Opportunity")

    def play(self, *verdicts):
        self.bench.sessions.script("product", [done("draft"), *verdicts])
        self.bench.sessions.script("architect", [{"result": "objections", "summary": "risky"}] * 2)
        return self.bench.play(self.bench.run("qualify", self.bench.state("qualify", "q90", issue=90)))

    def issue(self):
        return self.bench.host.get_issue(PROJECT, 90)

    def test_c3_the_run_sets_the_label_then_comments_then_qualifies(self):
        verdict = done("Verdict: reshape — the value is in a lighter form", verdict="reshape")
        self.assertEqual("done", self.play(verdict))
        self.assertEqual([("draft", "done"), ("advice", "objections"), ("verdict", "done"), ("label", "ok"),
                          ("report", "ok"), ("mark", "ok")], self.bench.results("q90"))
        self.assertEqual("qualified", self.issue().fields["Runwright Status"])
        self.assertEqual(["verdict:reshape"], self.issue().labels)
        (comment,) = [body for _, _, body in self.bench.host.comments]
        self.assertTrue(comment.startswith("**done** — Verdict: reshape — "))

    def test_c3_an_unknown_verdict_escalates_without_comment_status_or_label(self):
        self.assertEqual("escalated", self.play(done("Verdict: x", verdict="x")))
        escalation = self.bench.mail.messages_to("first-mate", "escalation")[-1].body
        self.assertEqual("action.error", escalation["cause"])
        self.assertIn(f"mark_verdict: verdict 'x' is not one of {FIVE}", escalation["context"])
        self.assertEqual([], self.bench.host.comments)
        self.assertNotIn("Runwright Status", self.issue().fields)
        self.assertEqual([], self.issue().labels)

    def test_c3_the_product_can_ask_to_revise_once(self):
        revise = {"result": "revise", "summary": "changed draft"}
        self.assertEqual("done", self.play(revise, done("Verdict: drop — a duplicate", verdict="drop")))
        self.assertEqual(["draft", "advice", "verdict", "advice", "verdict", "label", "report", "mark"],
                         [node for node, _ in self.bench.results("q90")])


class AStudyNotASpec(unittest.TestCase):
    """C1: `qualify` and its roles ask for a study of the hypothesis, not a spec."""

    def texts(self) -> dict:
        return {"verdict": _prompts()["verdict"], "product": _in_qualify("product"),
                "architect": _in_qualify("architect")}

    def test_c1_the_report_asks_for_the_sections_of_the_study(self):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertEqual([], [section for section in SECTIONS if section not in text])
        for name in ("verdict", "product"):
            with self.subTest(name):
                self.assertIn("For shaping", self.texts()[name])

    def test_c1_nothing_of_a_spec_any_more(self):
        for name, text in {**_prompts(), **self.texts()}.items():
            with self.subTest(name):
                self.assertEqual([], [word for word in ("Suggested:", "Criteria (", "quick win") if word in text])

    def test_c1_the_report_data_is_the_verdict_alone(self):
        for name in ("verdict", "product"):
            with self.subTest(name):
                self.assertIn('{"verdict": "<one of the five>"}', self.texts()[name])
                self.assertNotIn('"size"', self.texts()[name])


class TheVerdictBearsOnTheOpportunity(unittest.TestCase):
    """C2: the first line gives a verdict among five and its reason; Proof and For shaping follow it."""

    def texts(self) -> dict:
        return {"verdict": _prompts()["verdict"], "product": _in_qualify("product")}

    def assert_in_texts(self, *phrases):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertEqual([], [phrase for phrase in phrases if phrase not in text])

    def test_c2_the_first_line_gives_one_of_the_five_verdicts_and_its_reason(self):
        choice = " | ".join(actions.VERDICTS)
        self.assert_in_texts(f"Verdict: {choice} — the reason in one line",
                             f"The first line is `Verdict: <{choice}> — <the reason in one line>`")

    def test_c2_proof_and_for_shaping_follow_the_verdict(self):
        self.assert_in_texts("With `not yet`, Proof names the missing proof",
                             "With `pursue` or `reshape`, Proof names the signal of success and For shaping what to shape",
                             "Otherwise there is no For shaping",
                             "With `director decides`, give both your view and the architect's")

    def test_c2_a_defect_is_a_drop_to_file_again_as_a_bug(self):
        self.assert_in_texts("An Opportunity that turns out to be a defect is a `drop`", "refile it as a Bug")


class ReplayQualify(ReworkCase):
    """C4: the director sends back a qualified Opportunity; `qualify` starts again with their comment."""

    COMMENT = "the value is for the director, not the captain"

    def reworked_opportunity(self):
        """#90 qualified `reshape` by a finished run, then sent back with a comment."""
        self.rework(90, type="Opportunity", labels=["verdict:reshape"])
        first = self.past_run(90, "qualify")
        self.comment_after(first, "**done** — Verdict: reshape — a lighter form", 90, seconds=-2, author="runwright")
        self.comment_after(first, self.COMMENT, 90)

    def play(self, run_id) -> str:
        flow = workflow.load(ROOT / "workflows" / "qualify.yaml")
        state = RunState(**self.store.load_run(run_id))
        return Run(flow, state, self.ports, actions.registry(self.config), load_roles(self.config)).play(wait=False)

    def test_c4_qualify_leaves_again_with_the_comment_and_replaces_the_label(self):
        self.reworked_opportunity()
        (line,) = self.next_lines()
        run_id = line.split()[1]
        self.assertIn(self.COMMENT, self.instructions_of(line)["draft"])
        self.sessions.script("product", [done(f"Director: {self.COMMENT}. New draft."),
                                     done("Verdict: pursue — it serves the director", verdict="pursue")])
        self.sessions.script("architect", [{"result": "agreed", "summary": "fits"}])

        self.assertEqual("done", self.play(run_id))

        issue = self.host.get_issue(PROJECT, 90)
        self.assertIn(self.COMMENT, self.sessions.started[1]["prompt"])  # the architect reads it in the reports
        self.assertEqual("qualified", issue.fields["Runwright Status"])
        self.assertEqual(["verdict:pursue"], issue.labels)
        reports = [c.body for c in self.host.issue_comments(PROJECT, 90) if c.body.startswith("**done** — Verdict:")]
        self.assertEqual(2, len(reports))

    def test_c4_the_instructions_make_it_reread_the_report_and_quote_the_director(self):
        self.assertIn("read your previous qualify report on the issue", _prompts()["draft"])
        self.assertIn("quote them at the head of your draft", _prompts()["draft"])
        self.assertIn("When the draft quotes the director's rework comments, answer them too", _prompts()["advice"])
