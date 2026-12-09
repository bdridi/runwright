"""Reproduction de #65 : le gate de merge s'ouvre alors qu'une PR du run est rouge ou n'a jamais eu de CI."""

import unittest

from tests.test_e2e import API, BLOCK, PROJECT, SPECS, WEB, Bench, done


class CiScriptee:
    """Des états de CI successifs par PR ; le dernier se répète."""

    def __init__(self, host, sequences):
        self.sequences = {key: list(states) for key, states in sequences.items()}
        host.ci_status = self.ci_status

    def ci_status(self, project, pr):
        states = self.sequences.get((project, pr), ["none"])
        return states.pop(0) if len(states) > 1 else states[0]


class TestMergeGateSansPreuveVerte(unittest.TestCase):

    def test_une_pr_web_restee_rouge_n_ouvre_pas_le_gate_apres_la_correction_d_api(self):
        banc = Bench(repos=[SPECS, API, WEB])
        banc.host.add_issue(PROJECT, 7, "Add a wishlist", body=BLOCK.format('["api", "web"]'))
        CiScriptee(banc.host, {("acme/api", 8): ["red", "green"], ("acme/web", 9): ["red"]})
        banc.orch.script("architect", [done("plan")])
        banc.orch.script("developer", [done("api"), done("web"), done("api fixed")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}] * 3)

        banc.play(banc.run("build", banc.state("build", "b1", issue=7, mode="review")))

        causes = [m.body["cause"] for m in banc.orch.messages_to("first-mate", "escalation")]
        self.assertNotIn("gate.merge", causes, "merge gate opened while web PR #9 is still red")

    def test_une_pr_sans_aucun_check_ne_passe_pas_wait_ci(self):
        # PR en conflit : GitHub ne lance aucune CI `pull_request`, ci_status reste « none »
        banc = Bench()
        banc.host.add_issue(PROJECT, 9, "Proof returns ok in 2 ms", type="Bug")
        banc.orch.script("diagnoser", [{"result": "reproduced", "summary": "repro"}])
        banc.orch.script("developer", [done("fixed")])
        banc.orch.script("reviewer", [{"result": "approved", "summary": "ok"}])

        banc.play(banc.run("heal", banc.state("heal", "h1", issue=9, mode="review")))

        self.assertNotIn(("wait_ci", "ok"), banc.results("h1"), "wait_ci returned ok on a PR with no checks")
        causes = [m.body["cause"] for m in banc.orch.messages_to("first-mate", "escalation")]
        self.assertNotIn("gate.merge", causes)


if __name__ == "__main__":
    unittest.main()
