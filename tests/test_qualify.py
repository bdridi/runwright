"""Tests de `qualify` (#124) : une Opportunity étudiée comme une hypothèse produit, avec un verdict parmi cinq."""

import unittest
from types import SimpleNamespace

from runwright import actions
from runwright.adapters.fake_code_host import FakeCodeHost
from tests.test_e2e import PROJECT, BancSansCi, done

FIVE = "pursue, reshape, not yet, drop, director decides"


def _ctx(host, data=None, reports=None):
    """Le contexte d'une action : l'issue #90 et le dernier rapport du run, celui du nœud `verdict`."""
    if reports is None:
        reports = {"verdict": {"result": "done", "summary": "s", **({"data": data} if data else {})}}
    state = SimpleNamespace(project=PROJECT, issue=90, context={"reports": reports})
    return SimpleNamespace(state=state, ports=SimpleNamespace(code_host=host))


class MarqueLeVerdict(unittest.TestCase):
    """C3 : un seul label `verdict:*`, et rien de posé sans un verdict connu."""

    def setUp(self):
        self.host = FakeCodeHost()
        self.issue = self.host.add_issue(PROJECT, 90, type="Opportunity")

    def mark(self, verdict):
        return actions.mark_verdict(_ctx(self.host, {"verdict": verdict}))

    def label_calls(self):
        return [call[0] for call in self.host.calls if call[0] in ("add_label", "remove_label")]

    def test_c3_le_verdict_devient_un_label(self):
        outcome = self.mark("reshape")
        self.assertEqual(("ok", {"verdict": "reshape", "label": "verdict:reshape"}), (outcome.result, outcome.data))
        self.assertEqual(["verdict:reshape"], self.issue.labels)

    def test_c3_les_espaces_du_verdict_deviennent_des_tirets(self):
        for verdict, label in (("not yet", "verdict:not-yet"), ("director decides", "verdict:director-decides")):
            with self.subTest(verdict=verdict):
                self.assertEqual(label, actions.verdict_label(verdict))

    def test_c3_le_nouveau_verdict_remplace_l_ancien_et_garde_les_autres_labels(self):
        self.issue.labels.extend(["verdict:reshape", "filed-by:x"])
        self.mark("pursue")
        self.assertEqual(["filed-by:x", "verdict:pursue"], sorted(self.issue.labels))

    def test_c3_rejouer_l_action_ne_change_rien(self):
        self.mark("not yet")
        self.mark("not yet")
        self.assertEqual(["verdict:not-yet"], self.issue.labels)

    def test_c3_un_verdict_inconnu_leve_sans_toucher_aux_labels(self):
        self.issue.labels.append("verdict:reshape")
        with self.assertRaisesRegex(ValueError, f"verdict 'maybe' is not one of {FIVE}"):
            self.mark("maybe")
        self.assertEqual([], self.label_calls())

    def test_c3_un_verdict_absent_leve_sans_toucher_aux_labels(self):
        for name, reports in (("no report", {}), ("no data", {"verdict": {"result": "done"}}),
                              ("no verdict", {"verdict": {"result": "done", "data": {"size": "small"}}})):
            with self.subTest(name):
                with self.assertRaisesRegex(ValueError, f"the report gives no verdict: it must be one of {FIVE}"):
                    actions.mark_verdict(_ctx(self.host, reports=reports))
                self.assertEqual([], self.label_calls())


class QualifyDeBoutEnBout(unittest.TestCase):
    """C3 : le verdict est vérifié et labellé avant le commentaire et le statut."""

    def setUp(self):
        self.banc = BancSansCi()
        self.banc.host.add_issue(PROJECT, 90, "Let the captain retry a failed run", type="Opportunity")

    def play(self, *verdicts):
        self.banc.orch.script("product", [done("draft"), *verdicts])
        self.banc.orch.script("architect", [{"result": "objections", "summary": "risky"}] * 2)
        return self.banc.play(self.banc.run("qualify", self.banc.state("qualify", "q90", issue=90)))

    def issue(self):
        return self.banc.host.get_issue(PROJECT, 90)

    def test_c3_le_run_pose_le_label_puis_commente_puis_qualifie(self):
        verdict = done("Verdict: reshape — the value is in a lighter form", verdict="reshape")
        self.assertEqual("done", self.play(verdict))
        self.assertEqual([("draft", "done"), ("advice", "objections"), ("verdict", "done"), ("label", "ok"),
                          ("report", "ok"), ("mark", "ok")], self.banc.results("q90"))
        self.assertEqual("qualified", self.issue().fields["Runwright Status"])
        self.assertEqual(["verdict:reshape"], self.issue().labels)
        (comment,) = [body for _, _, body in self.banc.host.comments]
        self.assertTrue(comment.startswith("**done** — Verdict: reshape — "))

    def test_c3_un_verdict_inconnu_escalade_sans_commentaire_ni_statut_ni_label(self):
        self.assertEqual("escalated", self.play(done("Verdict: x", verdict="x")))
        escalation = self.banc.orch.messages_to("first-mate", "escalation")[-1].body
        self.assertEqual("action.error", escalation["cause"])
        self.assertIn(f"mark_verdict: verdict 'x' is not one of {FIVE}", escalation["context"])
        self.assertEqual([], self.banc.host.comments)
        self.assertNotIn("Runwright Status", self.issue().fields)
        self.assertEqual([], self.issue().labels)

    def test_c3_le_product_peut_demander_revise_une_fois(self):
        revise = {"result": "revise", "summary": "changed draft"}
        self.assertEqual("done", self.play(revise, done("Verdict: drop — a duplicate", verdict="drop")))
        self.assertEqual(["draft", "advice", "verdict", "advice", "verdict", "label", "report", "mark"],
                         [node for node, _ in self.banc.results("q90")])
