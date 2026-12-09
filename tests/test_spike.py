"""Tests de `spike` (#177) : une hypothèse vérifiée par du code jetable, sur la branche du run de l'architecte."""

import unittest
from types import SimpleNamespace

from runwright import actions, workflow
from runwright.adapters.fake_code_host import FakeCodeHost
from tests.test_building import BuildingCase
from tests.test_e2e import PROJECT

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
