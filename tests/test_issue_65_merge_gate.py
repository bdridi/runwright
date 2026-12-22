"""Reproduction of #65: the merge gate opens while a PR of the run is red or never had a CI."""

import unittest

from tests.test_e2e import API, BLOCK, PROJECT, SPECS, WEB, Bench, done


class ScriptedCi:
    """Successive CI states per PR; the last one repeats."""

    def __init__(self, host, sequences):
        self.sequences = {key: list(states) for key, states in sequences.items()}
        host.ci_status = self.ci_status

    def ci_status(self, project, pr):
        states = self.sequences.get((project, pr), ["none"])
        return states.pop(0) if len(states) > 1 else states[0]


class TestMergeGateWithoutGreenProof(unittest.TestCase):

    def test_a_web_pr_left_red_does_not_open_the_gate_after_the_api_fix(self):
        bench = Bench(repos=[SPECS, API, WEB])
        bench.host.add_issue(PROJECT, 7, "Add a wishlist", body=BLOCK.format('["api", "web"]'))
        ScriptedCi(bench.host, {("acme/api", 8): ["red", "green"], ("acme/web", 9): ["red"]})
        bench.sessions.script("architect", [done("plan")])
        bench.sessions.script("developer", [done("api"), done("web"), done("api fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}] * 3)

        bench.play(bench.run("build", bench.state("build", "b1", issue=7, mode="review")))

        causes = [m.body["cause"] for m in bench.mail.messages_to("first-mate", "escalation")]
        self.assertNotIn("gate.merge", causes, "merge gate opened while web PR #9 is still red")

    def test_a_pr_without_any_check_does_not_pass_wait_ci(self):
        # conflicting PR: GitHub launches no `pull_request` CI, ci_status stays "none"
        bench = Bench()
        bench.host.add_issue(PROJECT, 9, "Proof returns ok in 2 ms", type="Bug")
        bench.sessions.script("diagnoser", [{"result": "reproduced", "summary": "repro"}])
        bench.sessions.script("developer", [done("fixed")])
        bench.sessions.script("reviewer", [{"result": "approved", "summary": "ok"}])

        bench.play(bench.run("heal", bench.state("heal", "h1", issue=9, mode="review")))

        self.assertNotIn(("wait_ci", "ok"), bench.results("h1"), "wait_ci returned ok on a PR with no checks")
        causes = [m.body["cause"] for m in bench.mail.messages_to("first-mate", "escalation")]
        self.assertNotIn("gate.merge", causes)


if __name__ == "__main__":
    unittest.main()
