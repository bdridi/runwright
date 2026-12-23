"""Tests of the source of a Spike (#178, ADR 0006): the "Spiked in" line, the rework of the source, the guard."""

import contextlib
import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from runwright import actions, cli, filing, issue_block, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)
from tests.test_building import BuildingCase
from tests.test_e2e import PROJECT, BenchWithoutCi, done
from tests.test_rework import ReworkCase

ROOT = Path(__file__).resolve().parent.parent
BRANCH = "spike/95-does-it-hold"
LINE = f"Spiked in #95: refuted — https://github.com/{PROJECT}/tree/{BRANCH}"
BLOCK = "```toml # runwright\nsource = 90\n```"


def _ctx(host, outcome="refuted"):
    """The context of `comment_source`: Spike #95, its repo and the branch `push` pushed."""
    context = {"reports": {"spike": {"result": "done", "data": {"outcome": outcome}}},
               "repos": {"home": {"branch": BRANCH}}}
    state = SimpleNamespace(project=PROJECT, issue=95, context=context)
    return SimpleNamespace(state=state, ports=SimpleNamespace(code_host=host), repo={"name": "home"})


class ReportOnTheSource(unittest.TestCase):
    """C1: one line on the source, only once; nothing elsewhere."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.source = self.host.add_issue(PROJECT, 90, type="Opportunity", labels=["verdict:not-yet"],
                                          fields={"Runwright Status": "qualified"})

    def spike(self, body=BLOCK):
        self.host.add_issue(PROJECT, 95, type="Spike", body=body)

    def test_c1_the_source_receives_the_line_without_changing_labels_or_status(self):
        self.spike()
        result = actions.comment_source(_ctx(self.host))
        self.assertEqual(("ok", {"source": 90, "comment": LINE}), (result.result, result.data))
        self.assertEqual([(PROJECT, 90, LINE)], self.host.comments)
        self.assertEqual((["verdict:not-yet"], {"Runwright Status": "qualified"}, "open"),
                         (self.source.labels, self.source.fields, self.source.state))

    def test_c1_replaying_the_action_adds_nothing(self):
        self.spike()
        ctx = _ctx(self.host)
        actions.comment_source(ctx)
        actions.comment_source(ctx)
        self.assertEqual(1, len(self.host.comments))

    def test_c1_without_a_source_nothing_is_commented(self):
        for name, body in (("no block", "a hypothesis"), ("no source", '```toml # runwright\nworkflow = "spike"\n```')):
            with self.subTest(name):
                self.spike(body)
                result = actions.comment_source(_ctx(self.host))
                self.assertEqual(("ok", {"skipped": True}), (result.result, result.data))
                self.assertEqual([], self.host.comments)

    def test_c1_a_source_that_is_not_a_number_raises_without_commenting(self):
        for value in ('"x"', "0", "-3", "true"):
            with self.subTest(value):
                self.spike(f"```toml # runwright\nsource = {value}\n```")
                with self.assertRaisesRegex(ValueError, f"source must be an issue number of {PROJECT}, got "):
                    actions.comment_source(_ctx(self.host))
                self.assertEqual([], self.host.comments)


class ReportEndToEnd(unittest.TestCase):
    """C1: the run of a Spike with a source comments it after its label and before its report."""

    def test_c1_the_run_comments_the_source_once(self):
        bench = BenchWithoutCi()
        bench.host.add_issue(PROJECT, 90, type="Opportunity")
        bench.host.add_issue(PROJECT, 95, "Does it hold", type="Spike", body=BLOCK)
        bench.sessions.script("architect", [done("Outcome: refuted — it does not", outcome="refuted")])
        self.assertEqual("done", bench.play(bench.run("spike", bench.state("spike", "s95", issue=95))))
        self.assertEqual([("worktree", "ok"), ("spike", "done"), ("push", "ok"), ("label", "ok"), ("source", "ok"),
                          ("report", "ok"), ("close", "ok"), ("cleanup", "ok")], bench.results("s95"))
        (line,) = [body for _, number, body in bench.host.comments if number == 90]
        self.assertRegex(line, rf"^Spiked in #95: refuted — https://github\.com/{PROJECT}/tree/spike/95-")


class RequalifyWithTheSpikes(ReworkCase):
    """C2: the rework of the source replays `qualify`, whose instruction carries the lines of its spikes."""

    def test_c2_qualify_leaves_again_with_both_spiked_in_lines(self):
        self.rework(90, type="Opportunity")
        run_id = self.past_run(90, "qualify")
        lines = ("Spiked in #95: refuted — https://github.com/o/r/tree/a",
                 "Spiked in #96: confirmed — https://github.com/o/r/tree/b")
        for seconds, line in enumerate(lines, start=2):
            self.comment_after(run_id, line, 90, seconds=seconds, author="same-account")
        (launched,) = self.next_lines()
        self.assertRegex(launched, rf"^launched qualify-90-\w+ \(qualify: rework of {run_id}; ")
        instruction = self.instructions_of(launched)["draft"]
        self.assertEqual([], [line for line in lines if line not in instruction])

    def test_c2_the_product_instructions_make_it_read_and_weigh_the_spikes(self):
        nodes = workflow.load(ROOT / "workflows" / "qualify.yaml").nodes
        for node in ("draft", "verdict"):
            with self.subTest(node):
                prompt = nodes[node].prompt
                phrases = ("Spiked in", "Outcome:", "Value and Proof", "#<n>")
                self.assertEqual([], [phrase for phrase in phrases if phrase not in prompt])


class NoReworkDuringASpike(ReworkCase):
    """C4: `runwright rework` refuses while a spike of the issue runs, except `--anyway`; it launches nothing."""

    def setUp(self):
        super().setUp()
        self.source = self.host.add_issue(PROJECT, 90, type="Opportunity", fields={"Runwright Status": "qualified"})

    def spike(self, number, source=90, status="running"):
        body = f"```toml # runwright\nsource = {source}\n```"
        self.host.add_issue(PROJECT, number, type="Spike", body=body)
        self.store.save_run({"id": f"spike-{number}", "workflow": "spike", "family": "building", "project": PROJECT,
                             "issue": number, "node": "spike", "status": status, "context": {}})

    def command(self, *options):
        """The exit code, the output and the error of `runwright rework` on #90."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["rework", "--project", PROJECT, "--issue", "90", *options],
                            wiring=lambda _: (self.ports, self.config))
        return code, out.getvalue(), err.getvalue()

    def status(self):
        return self.source.fields["Runwright Status"]

    def test_c4_a_spike_in_progress_refuses_without_setting_the_status(self):
        self.spike(96)
        self.spike(97, status="escalated")
        code, _, err = self.command()
        self.assertEqual(1, code)
        for number in (96, 97):
            self.assertIn(f"#{number} is still running on #90: rework now, without its result?", err)
        self.assertIn("(--anyway to rework all the same)", err)
        self.assertEqual("qualified", self.status())

    def test_c4_anyway_sets_rework_despite_the_spike(self):
        self.spike(96)
        code, out, _ = self.command("--anyway")
        self.assertEqual((0, "#90 set to rework: the monitor starts its last workflow again\n"), (code, out))
        self.assertEqual("rework", self.status())

    def test_c4_without_a_spike_in_progress_on_it_the_status_is_set_without_launching(self):
        self.spike(95, status="done")
        self.spike(96, source=80)
        code, _, _ = self.command()
        self.assertEqual((0, "rework"), (code, self.status()))
        self.assertEqual(["spike-95", "spike-96"], sorted(run["id"] for run in self.store.runs(PROJECT)))

    def test_c4_a_status_github_refuses_is_an_error(self):
        with mock.patch.object(self.host, "set_field", side_effect=RuntimeError("no such option")):
            code, out, err = self.command()
        self.assertEqual((1, ""), (code, out))
        self.assertIn("#90 is not set to rework (cannot set 'Runwright Status': no such option)", err)


class FileTheSpike(BuildingCase):
    """C3: the filing the first-mate and captain do, with and without a source, starts `spike`."""

    def file(self, body):
        plain = filing.Plain(project=PROJECT, type="Spike", title="One call sets three fields", body=body, state="ready")
        filing.file_plain(self.ports, self.config, plain)
        return self.host.find_issue_by_title(PROJECT, plain.title)

    def test_c3_the_filed_spike_keeps_its_source_and_starts(self):
        issue = self.file(f"Does one call set three fields?\n\n{BLOCK}")
        self.assertEqual(("Spike", ["filed-by:first-mate"], "ready"),
                         (issue.type, issue.labels, issue.fields["Runwright Status"]))
        self.assertEqual(90, issue_block.read(issue.body)["source"])
        (line,) = self.next_lines(issue.number)
        self.assertRegex(line, rf"^launched spike-{issue.number}-")

    def test_c3_without_a_block_the_spike_has_no_source(self):
        issue = self.file("Orca keeps a terminal alive across a reboot")
        self.assertNotIn("source", issue_block.read(issue.body))


class TheAgentsProposeTheSpike(unittest.TestCase):
    """C3, C4: the first-mate and captain skills say when to propose, how to file and how to rework."""

    def test_c3_c4_both_skills_say_the_moves(self):
        phrases = ("not yet", "--type Spike", "source = ", "« spike #n »", "« spike: ", "runwright rework", "--anyway")
        for agent in ("first-mate", "captain"):
            with self.subTest(agent):
                skill = (ROOT / "skills" / agent / "SKILL.md").read_text(encoding="utf-8")
                self.assertEqual([], [phrase for phrase in phrases if phrase not in skill])


if __name__ == "__main__":
    unittest.main()
