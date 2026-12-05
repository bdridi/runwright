"""Reproduction de #95 : une CI qui démarre et finit entre deux ticks du monitor n'est jamais signalée.

`heal-79-f8a0` : `wait_ci` (passage 1) reçoit `ci.green`, `merge` échoue (« Base branch was modified »), la branche
remise à jour relance la CI (08:11:44 → 08:12:04), le run revient à `wait_ci` (passage 2) et attend un fait `ci.*`.
Aucun tick ne voit la CI `pending` : le monitor dédoublonne sous la clé `pr:<run>:<projet>:<pr>`, dont le dernier
fait noté est déjà `ci.green`, et ne renvoie rien. Le run attend jusqu'au `retry` manuel (09:24).
"""

from tests.test_monitor import PROJECT, MonitorTestCase


class TestCiFinieEntreDeuxTicks(MonitorTestCase):
    def setUp(self):
        super().setUp()
        self.pr = self.host.open_pull_request(PROJECT, "fix/79", "t", "b")
        self.run = self.add_run(node="wait_ci", context={"pr": self.pr.number}, passes={"wait_ci": 1})

    def _revient_a_wait_ci(self, passage: int) -> None:
        """Le run repasse par `wait_ci` (après un `merge` refusé) et s'y remet en attente."""
        self.run["passes"] = {"wait_ci": passage, "merge": 1}
        self.store.save_run(self.run)

    def test_un_nouveau_passage_a_wait_ci_recoit_le_vert_meme_sans_pending_observe(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self._revient_a_wait_ci(2)  # nouveau commit poussé : sa CI tourne et finit verte entre deux ticks
        self.tick()
        self.assertEqual(["ci.green", "ci.green"], self.facts_to("run:r1"),
                         "wait_ci passage 2 is never told its new CI is green: the run waits forever")

    def test_un_meme_passage_n_est_pas_signale_deux_fois(self):
        self.host.set_ci(PROJECT, self.pr.number, "green")
        self.tick()
        self.tick()
        self.assertEqual(["ci.green"], self.facts_to("run:r1"))
