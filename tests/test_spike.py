"""Tests of `spike` (#177): a hypothesis checked by throwaway code, on the architect's run branch."""

import unittest
from pathlib import Path
from types import SimpleNamespace

from runwright import actions, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from tests.test_building import BuildingCase
from tests.test_e2e import PROJECT, BenchWithoutCi, done

ROOT = Path(__file__).resolve().parent.parent
THREE = "confirmed, refuted, inconclusive"


def _ctx(host, data=None, reports=None, issue=95):
    """The context of an action: issue #95 and the last report of the run, that of node `spike`."""
    if reports is None:
        reports = {"spike": {"result": "done", "summary": "s", **({"data": data} if data else {})}}
    state = SimpleNamespace(project=PROJECT, issue=issue, context={"reports": reports})
    return SimpleNamespace(state=state, ports=SimpleNamespace(code_host=host))


class MarkTheOutcome(unittest.TestCase):
    """C3: a single `outcome:*` label, and nothing set without a known conclusion."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.issue = self.host.add_issue(PROJECT, 95, type="Spike")

    def mark(self, outcome):
        return actions.mark_outcome(_ctx(self.host, {"outcome": outcome}))

    def label_calls(self):
        return [call[0] for call in self.host.calls if call[0] in ("add_label", "remove_label")]

    def test_c3_the_outcome_becomes_a_label(self):
        result = self.mark("refuted")
        self.assertEqual(("ok", {"outcome": "refuted", "label": "outcome:refuted"}), (result.result, result.data))
        self.assertEqual(["outcome:refuted"], self.issue.labels)

    def test_c3_the_new_outcome_replaces_the_old_one_and_keeps_the_other_labels(self):
        self.issue.labels.extend(["outcome:refuted", "filed-by:x"])
        self.mark("confirmed")
        self.assertEqual(["filed-by:x", "outcome:confirmed"], sorted(self.issue.labels))

    def test_c3_replaying_the_action_changes_nothing(self):
        self.mark("inconclusive")
        self.mark("inconclusive")
        self.assertEqual(["outcome:inconclusive"], self.issue.labels)

    def test_c3_an_unknown_outcome_raises_without_touching_the_labels(self):
        self.issue.labels.append("outcome:refuted")
        with self.assertRaisesRegex(ValueError, f"outcome 'x' is not one of {THREE}"):
            self.mark("x")
        self.assertEqual([], self.label_calls())

    def test_c3_a_missing_outcome_raises_without_touching_the_labels(self):
        for name, reports in (("no report", {}), ("no data", {"spike": {"result": "done"}}),
                              ("no outcome", {"spike": {"result": "done", "data": {"size": "small"}}})):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, f"the report gives no outcome: it must be one of {THREE}"):
                    actions.mark_outcome(_ctx(self.host, reports=reports))
                self.assertEqual([], self.label_calls())


class CloseTheIssue(unittest.TestCase):
    """C3: the Spike issue is closed at the end, without error if it already is or without an issue."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.issue = self.host.add_issue(PROJECT, 95, type="Spike")

    def test_c3_close_issue_closes_the_issue(self):
        result = actions.close_issue(_ctx(self.host))
        self.assertEqual(("ok", {}), (result.result, result.data))
        self.assertEqual("closed", self.issue.state)

    def test_c3_replaying_close_issue_changes_nothing(self):
        actions.close_issue(_ctx(self.host))
        self.assertEqual("ok", actions.close_issue(_ctx(self.host)).result)
        self.assertEqual("closed", self.issue.state)

    def test_c3_without_an_issue_close_issue_passes(self):
        result = actions.close_issue(_ctx(self.host, issue=None))
        self.assertEqual(("ok", {"skipped": True}), (result.result, result.data))
        self.assertEqual([], [call for call in self.host.calls if call[0] == "close_issue"])


class AReadySpikeStartsSpike(BuildingCase):
    """C1: a `ready` Spike launches the `spike` workflow, without going by its Size."""

    def test_c1_next_launches_spike_on_a_ready_spike(self):
        self.host.add_issue(PROJECT, 95, type="Spike", fields={"Runwright Size": "small"})
        self.ready(95)
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched spike-95-\w+ \(spike: triggers ready\.Spike, plugin\)$")

    def test_c1_the_effective_config_names_spike(self):
        self.assertEqual("spike", self.config["triggers"]["ready.Spike"])
        self.assertIn("spike", workflow.discover(None))


class SpikeEndToEnd(unittest.TestCase):
    """C2, C3: the branch is pushed without PR or merge, then the conclusion is labelled, commented, the issue
    closed."""

    def setUp(self):
        self.bench = BenchWithoutCi()
        self.bench.host.add_issue(PROJECT, 95, "Does the queue survive a restart", type="Spike")

    def play(self, report):
        self.bench.sessions.script("architect", [report])
        return self.bench.play(self.bench.run("spike", self.bench.state("spike", "s95", issue=95)))

    def issue(self):
        return self.bench.host.get_issue(PROJECT, 95)

    def test_c2_the_run_pushes_the_branch_without_pr_or_merge_then_cleans_up(self):
        self.assertEqual("done", self.play(done("Outcome: confirmed — it survives", outcome="confirmed")))
        self.assertEqual([("worktree", "ok"), ("spike", "done"), ("push", "ok"), ("label", "ok"), ("source", "ok"),
                          ("report", "ok"), ("close", "ok"), ("cleanup", "ok")], self.bench.results("s95"))
        pushes = [args for args, _ in self.bench.processes if args[:2] == ["git", "push"]]
        self.assertEqual(1, len(pushes))
        self.assertRegex(pushes[0][-1], r"^HEAD:refs/heads/spike/95-")
        self.assertEqual({}, self.bench.host.pulls)
        self.assertEqual([], [call for call in self.bench.host.calls if call[0] in ("open_pull_request", "merge")])
        self.assertEqual([], self.bench.worktrees.worktrees)

    def test_c3_the_outcome_is_labelled_commented_and_the_issue_closed(self):
        self.play(done("Outcome: confirmed — it survives", outcome="confirmed"))
        (comment,) = [body for _, _, body in self.bench.host.comments]
        self.assertTrue(comment.startswith("**done** — Outcome: confirmed — "))
        self.assertEqual(["outcome:confirmed"], self.issue().labels)
        self.assertEqual("closed", self.issue().state)

    def test_c3_an_unknown_outcome_escalates_without_comment_or_label_and_the_issue_stays_open(self):
        self.assertEqual("escalated", self.play(done("Outcome: x", outcome="x")))
        escalation = self.bench.mail.messages_to("first-mate", "escalation")[-1].body
        self.assertEqual("action.error", escalation["cause"])
        self.assertIn(f"mark_outcome: outcome 'x' is not one of {THREE}", escalation["context"])
        self.assertEqual([], self.bench.host.comments)
        self.assertEqual([], self.issue().labels)
        self.assertEqual("open", self.issue().state)


def _in_spike() -> str:
    """The "In spike" section of the architect's skill."""
    skill = (ROOT / "skills" / "architect" / "SKILL.md").read_text(encoding="utf-8")
    return skill.split("\n## In spike")[1].split("\n## ")[0]


class TheArchitectKnowsWhatItReturns(unittest.TestCase):
    """C4: the skill and the node instruction ask for the conclusion, the report, the proposed ADR and never a push."""

    def texts(self) -> dict:
        prompt = workflow.load(ROOT / "workflows" / "spike.yaml").nodes["spike"].prompt
        return {"prompt": prompt, "skill": _in_spike()}

    def test_c4_the_outcome_and_the_report_sections(self):
        phrases = ("Outcome:", "confirmed", "refuted", "inconclusive", "Hypothesis", "Tried", "Result", "Branch",
                   "Proposed ADR")
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertEqual([], [phrase for phrase in phrases if phrase not in text])

    def test_c4_the_adr_is_proposed_without_a_number_on_the_branch(self):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertIn("docs/adr/spike-<issue>-<slug>.md", text)
                self.assertIn("`Proposed`", text)

    def test_c4_the_adr_is_a_link_and_the_result_says_what_it_changes_for_shaping(self):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertIn("/blob/<branch>/docs/adr/spike-<issue>-<slug>.md", text)
                self.assertIn("decision in one line", text)
                self.assertIn("what it means for the shaping", text)

    def test_c4_never_a_push_nor_a_pull_request(self):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertIn("never push", text.lower())
                self.assertIn("pull request", text)

    def test_c4_the_scope_names_the_exception(self):
        skill = (ROOT / "skills" / "architect" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("The one exception to « never production code » is a spike", skill.split("## At shaping")[0])
