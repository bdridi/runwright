"""Tests de la source d'un Spike (#178, ADR 0006) : la ligne « Spiked in », le rework de la source, le garde-fou."""

import unittest
from pathlib import Path
from types import SimpleNamespace

from runwright import actions, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from tests.test_e2e import PROJECT, BancSansCi, done
from tests.test_rework import ReworkCase

ROOT = Path(__file__).resolve().parent.parent
BRANCH = "runwright/95-does-it-hold"
LINE = f"Spiked in #95: refuted — https://github.com/{PROJECT}/tree/{BRANCH}"
BLOCK = "```toml # runwright\nsource = 90\n```"


def _ctx(host, outcome="refuted"):
    """Le contexte de `comment_source` : le Spike #95, son repo et la branche que `push` a poussée."""
    context = {"reports": {"spike": {"result": "done", "data": {"outcome": outcome}}},
               "repos": {"home": {"branch": BRANCH}}}
    state = SimpleNamespace(project=PROJECT, issue=95, context=context)
    return SimpleNamespace(state=state, ports=SimpleNamespace(code_host=host), repo={"name": "home"})


class RapporteSurLaSource(unittest.TestCase):
    """C1 : une ligne sur la source, une seule fois ; rien ailleurs."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.source = self.host.add_issue(PROJECT, 90, type="Opportunity", labels=["verdict:not-yet"],
                                          fields={"Runwright Status": "qualified"})

    def spike(self, body=BLOCK):
        self.host.add_issue(PROJECT, 95, type="Spike", body=body)

    def test_c1_la_source_recoit_la_ligne_sans_changer_ni_de_labels_ni_de_statut(self):
        self.spike()
        result = actions.comment_source(_ctx(self.host))
        self.assertEqual(("ok", {"source": 90, "comment": LINE}), (result.result, result.data))
        self.assertEqual([(PROJECT, 90, LINE)], self.host.comments)
        self.assertEqual((["verdict:not-yet"], {"Runwright Status": "qualified"}, "open"),
                         (self.source.labels, self.source.fields, self.source.state))

    def test_c1_rejouer_l_action_n_ajoute_rien(self):
        self.spike()
        ctx = _ctx(self.host)
        actions.comment_source(ctx)
        actions.comment_source(ctx)
        self.assertEqual(1, len(self.host.comments))

    def test_c1_sans_source_rien_n_est_commente(self):
        for name, body in (("no block", "a hypothesis"), ("no source", '```toml # runwright\nworkflow = "spike"\n```')):
            with self.subTest(name):
                self.spike(body)
                result = actions.comment_source(_ctx(self.host))
                self.assertEqual(("ok", {"skipped": True}), (result.result, result.data))
                self.assertEqual([], self.host.comments)

    def test_c1_une_source_qui_n_est_pas_un_numero_leve_sans_rien_commenter(self):
        for value in ('"x"', "0", "-3", "true"):
            with self.subTest(value):
                self.spike(f"```toml # runwright\nsource = {value}\n```")
                with self.assertRaisesRegex(ValueError, f"source must be an issue number of {PROJECT}, got "):
                    actions.comment_source(_ctx(self.host))
                self.assertEqual([], self.host.comments)


class RapporteDeBoutEnBout(unittest.TestCase):
    """C1 : le run d'un Spike avec une source la commente après son label et avant son rapport."""

    def test_c1_le_run_commente_la_source_une_fois(self):
        banc = BancSansCi()
        banc.host.add_issue(PROJECT, 90, type="Opportunity")
        banc.host.add_issue(PROJECT, 95, "Does it hold", type="Spike", body=BLOCK)
        banc.orch.script("architect", [done("Outcome: refuted — it does not", outcome="refuted")])
        self.assertEqual("done", banc.play(banc.run("spike", banc.state("spike", "s95", issue=95))))
        self.assertEqual([("worktree", "ok"), ("spike", "done"), ("push", "ok"), ("label", "ok"), ("source", "ok"),
                          ("report", "ok"), ("close", "ok"), ("cleanup", "ok")], banc.results("s95"))
        (line,) = [body for _, number, body in banc.host.comments if number == 90]
        self.assertRegex(line, rf"^Spiked in #95: refuted — https://github\.com/{PROJECT}/tree/runwright/95-")


class RequalifieAvecLesSpikes(ReworkCase):
    """C2 : le rework de la source rejoue `qualify`, dont la consigne porte les lignes de ses spikes."""

    def test_c2_qualify_repart_avec_les_deux_lignes_spiked_in(self):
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

    def test_c2_les_consignes_du_product_font_lire_et_peser_les_spikes(self):
        nodes = workflow.load(ROOT / "workflows" / "qualify.yaml").nodes
        for node in ("draft", "verdict"):
            with self.subTest(node):
                prompt = nodes[node].prompt
                phrases = ("Spiked in", "Outcome:", "Value and Proof", "#<n>")
                self.assertEqual([], [phrase for phrase in phrases if phrase not in prompt])


if __name__ == "__main__":
    unittest.main()
