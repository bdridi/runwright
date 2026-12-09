"""Tests de `spike` (#177) : une hypothèse vérifiée par du code jetable, sur la branche du run de l'architecte."""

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
    """Le contexte d'une action : l'issue #95 et le dernier rapport du run, celui du nœud `spike`."""
    if reports is None:
        reports = {"spike": {"result": "done", "summary": "s", **({"data": data} if data else {})}}
    state = SimpleNamespace(project=PROJECT, issue=issue, context={"reports": reports})
    return SimpleNamespace(state=state, ports=SimpleNamespace(code_host=host))


class MarqueLaConclusion(unittest.TestCase):
    """C3 : un seul label `outcome:*`, et rien de posé sans une conclusion connue."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.issue = self.host.add_issue(PROJECT, 95, type="Spike")

    def mark(self, outcome):
        return actions.mark_outcome(_ctx(self.host, {"outcome": outcome}))

    def label_calls(self):
        return [call[0] for call in self.host.calls if call[0] in ("add_label", "remove_label")]

    def test_c3_la_conclusion_devient_un_label(self):
        result = self.mark("refuted")
        self.assertEqual(("ok", {"outcome": "refuted", "label": "outcome:refuted"}), (result.result, result.data))
        self.assertEqual(["outcome:refuted"], self.issue.labels)

    def test_c3_la_nouvelle_conclusion_remplace_l_ancienne_et_garde_les_autres_labels(self):
        self.issue.labels.extend(["outcome:refuted", "filed-by:x"])
        self.mark("confirmed")
        self.assertEqual(["filed-by:x", "outcome:confirmed"], sorted(self.issue.labels))

    def test_c3_rejouer_l_action_ne_change_rien(self):
        self.mark("inconclusive")
        self.mark("inconclusive")
        self.assertEqual(["outcome:inconclusive"], self.issue.labels)

    def test_c3_une_conclusion_inconnue_leve_sans_toucher_aux_labels(self):
        self.issue.labels.append("outcome:refuted")
        with self.assertRaisesRegex(ValueError, f"outcome 'x' is not one of {THREE}"):
            self.mark("x")
        self.assertEqual([], self.label_calls())

    def test_c3_une_conclusion_absente_leve_sans_toucher_aux_labels(self):
        for name, reports in (("no report", {}), ("no data", {"spike": {"result": "done"}}),
                              ("no outcome", {"spike": {"result": "done", "data": {"size": "small"}}})):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, f"the report gives no outcome: it must be one of {THREE}"):
                    actions.mark_outcome(_ctx(self.host, reports=reports))
                self.assertEqual([], self.label_calls())


class FermeLIssue(unittest.TestCase):
    """C3 : l'issue du Spike est fermée à la fin, sans erreur si elle l'est déjà ni sans issue."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.issue = self.host.add_issue(PROJECT, 95, type="Spike")

    def test_c3_close_issue_ferme_l_issue(self):
        result = actions.close_issue(_ctx(self.host))
        self.assertEqual(("ok", {}), (result.result, result.data))
        self.assertEqual("closed", self.issue.state)

    def test_c3_rejouer_close_issue_ne_change_rien(self):
        actions.close_issue(_ctx(self.host))
        self.assertEqual("ok", actions.close_issue(_ctx(self.host)).result)
        self.assertEqual("closed", self.issue.state)

    def test_c3_sans_issue_close_issue_passe(self):
        result = actions.close_issue(_ctx(self.host, issue=None))
        self.assertEqual(("ok", {"skipped": True}), (result.result, result.data))
        self.assertEqual([], [call for call in self.host.calls if call[0] == "close_issue"])


class UnSpikeReadyDemarreSpike(BuildingCase):
    """C1 : un Spike `ready` lance le workflow `spike`, sans en passer par sa Size."""

    def test_c1_next_lance_spike_sur_un_spike_ready(self):
        self.host.add_issue(PROJECT, 95, type="Spike", fields={"Runwright Size": "small"})
        self.ready(95)
        (line,) = self.next_lines()
        self.assertRegex(line, r"^launched spike-95-\w+ \(spike: triggers ready\.Spike, plugin\)$")

    def test_c1_la_config_effective_nomme_spike(self):
        self.assertEqual("spike", self.config["triggers"]["ready.Spike"])
        self.assertIn("spike", workflow.discover(None))


class SpikeDeBoutEnBout(unittest.TestCase):
    """C2, C3 : la branche est poussée sans PR ni merge, puis la conclusion est labellée, commentée, l'issue fermée."""

    def setUp(self):
        self.banc = BenchWithoutCi()
        self.banc.host.add_issue(PROJECT, 95, "Does the queue survive a restart", type="Spike")

    def play(self, report):
        self.banc.orch.script("architect", [report])
        return self.banc.play(self.banc.run("spike", self.banc.state("spike", "s95", issue=95)))

    def issue(self):
        return self.banc.host.get_issue(PROJECT, 95)

    def test_c2_le_run_pousse_la_branche_sans_pr_ni_merge_puis_nettoie(self):
        self.assertEqual("done", self.play(done("Outcome: confirmed — it survives", outcome="confirmed")))
        self.assertEqual([("worktree", "ok"), ("spike", "done"), ("push", "ok"), ("label", "ok"), ("source", "ok"),
                          ("report", "ok"), ("close", "ok"), ("cleanup", "ok")], self.banc.results("s95"))
        pushes = [args for args, _ in self.banc.processes if args[:2] == ["git", "push"]]
        self.assertEqual(1, len(pushes))
        self.assertRegex(pushes[0][-1], r"^HEAD:refs/heads/spike/95-")
        self.assertEqual({}, self.banc.host.pulls)
        self.assertEqual([], [call for call in self.banc.host.calls if call[0] in ("open_pull_request", "merge")])
        self.assertEqual([], self.banc.orch.worktrees)

    def test_c3_la_conclusion_est_labellee_commentee_et_l_issue_fermee(self):
        self.play(done("Outcome: confirmed — it survives", outcome="confirmed"))
        (comment,) = [body for _, _, body in self.banc.host.comments]
        self.assertTrue(comment.startswith("**done** — Outcome: confirmed — "))
        self.assertEqual(["outcome:confirmed"], self.issue().labels)
        self.assertEqual("closed", self.issue().state)

    def test_c3_une_conclusion_inconnue_escalade_sans_commentaire_ni_label_et_l_issue_reste_ouverte(self):
        self.assertEqual("escalated", self.play(done("Outcome: x", outcome="x")))
        escalation = self.banc.orch.messages_to("first-mate", "escalation")[-1].body
        self.assertEqual("action.error", escalation["cause"])
        self.assertIn(f"mark_outcome: outcome 'x' is not one of {THREE}", escalation["context"])
        self.assertEqual([], self.banc.host.comments)
        self.assertEqual([], self.issue().labels)
        self.assertEqual("open", self.issue().state)


def _in_spike() -> str:
    """La section « In spike » du skill de l'architecte."""
    skill = (ROOT / "skills" / "architect" / "SKILL.md").read_text(encoding="utf-8")
    return skill.split("\n## In spike")[1].split("\n## ")[0]


class LArchitecteSaitCeQuIlRend(unittest.TestCase):
    """C4 : le skill et la consigne du nœud demandent la conclusion, le rapport, l'ADR proposé et jamais de push."""

    def texts(self) -> dict:
        prompt = workflow.load(ROOT / "workflows" / "spike.yaml").nodes["spike"].prompt
        return {"prompt": prompt, "skill": _in_spike()}

    def test_c4_la_conclusion_et_les_sections_du_rapport(self):
        phrases = ("Outcome:", "confirmed", "refuted", "inconclusive", "Hypothesis", "Tried", "Result", "Branch",
                   "Proposed ADR")
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertEqual([], [phrase for phrase in phrases if phrase not in text])

    def test_c4_l_adr_est_propose_sans_numero_sur_la_branche(self):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertIn("docs/adr/spike-<issue>-<slug>.md", text)
                self.assertIn("`Proposed`", text)

    def test_c4_l_adr_est_un_lien_et_le_resultat_dit_ce_qu_il_change_pour_le_shaping(self):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertIn("/blob/<branch>/docs/adr/spike-<issue>-<slug>.md", text)
                self.assertIn("decision in one line", text)
                self.assertIn("what it means for the shaping", text)

    def test_c4_jamais_de_push_ni_de_pull_request(self):
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertIn("never push", text.lower())
                self.assertIn("pull request", text)

    def test_c4_le_perimetre_nomme_l_exception(self):
        skill = (ROOT / "skills" / "architect" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("The one exception to « never production code » is a spike", skill.split("## At shaping")[0])
