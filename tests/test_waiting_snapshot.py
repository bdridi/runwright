"""#194 : le monitor note les issues prêtes qui attendent de démarrer dans `~/.runwright/waiting.json` (ADR 0007)."""

import json
from datetime import datetime, timezone
from unittest import mock

from runwright import monitor, waiting_snapshot
from runwright.ports.code_host import RateLimited
from tests.test_building import BuildingCase

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
MURPHY, TETHER = "acme/anti-murphy", "acme/tether"


class SnapshotCase(BuildingCase):
    def setUp(self):
        super().setUp()
        self.config["projects"] = {"murphy": {"project": MURPHY}, "tether": {"project": TETHER}}

    def issue(self, project, number, title="", status="ready", **fields):
        self.host.add_issue(project, number, title, url=f"https://github.com/{project}/issues/{number}", **fields)
        self.host.set_field(project, number, "Runwright Status", status)

    def probe(self):
        return monitor.probe_issues(self.ports, self.config, NOW)

    def noted(self):
        return waiting_snapshot.read(waiting_snapshot.default_path())

    def rows(self):
        return [(row["project"], row["issue"]) for row in self.noted()["waiting"]]


class MonitorWritesTheQueueTest(SnapshotCase):
    def test_une_ligne_par_issue_prete_avec_son_titre_son_url_et_son_workflow(self):
        self.issue(MURPHY, 4, "Retry the upload", fields={"Runwright Size": "small"})
        self.probe()
        self.assertEqual(self.noted(), {"captured_at": "2026-12-09T12:00:00+00:00", "waiting": [
            {"project": MURPHY, "issue": 4, "title": "Retry the upload",
             "url": f"https://github.com/{MURPHY}/issues/4", "workflow": "strict-quick"}]})

    def test_un_run_parque_qui_se_reprend_donne_son_workflow(self):
        self.issue(MURPHY, 2)
        self.store.save_run({"id": "quick-2", "workflow": "quick", "family": "building", "project": MURPHY, "issue": 2,
                             "mode": "review", "node": "code", "status": "parked", "context": {}})
        self.probe()
        self.assertEqual([row["workflow"] for row in self.noted()["waiting"]], ["quick"])

    def test_les_projets_dans_l_ordre_du_registre_puis_l_ordre_de_la_file(self):
        self.config["projects"] = {"tether": {"project": TETHER}, "murphy": {"project": MURPHY}}
        self.issue(MURPHY, 9)
        self.issue(MURPHY, 2)
        self.issue(TETHER, 5)
        self.probe()
        self.assertEqual(self.rows(), [(TETHER, 5), (MURPHY, 9), (MURPHY, 2)])

    def test_ni_une_proposee_ni_une_issue_au_bloqueur_ouvert(self):
        self.issue(MURPHY, 1, status="proposed", type="Opportunity")
        self.issue(MURPHY, 2)
        self.issue(MURPHY, 3, blocked_by=[2])
        self.host.add_issue(MURPHY, 7, state="closed")
        self.issue(MURPHY, 4, blocked_by=[7])
        self.probe()
        self.assertEqual(self.rows(), [(MURPHY, 2), (MURPHY, 4)])

    def test_une_issue_au_run_vivant_n_y_est_pas(self):
        self.issue(MURPHY, 2)
        self.store.save_run({"id": "build-2", "workflow": "build", "family": "building", "project": MURPHY, "issue": 2,
                             "node": "code", "status": "running", "context": {}})
        self.probe()
        self.assertEqual(self.rows(), [])

    def test_a_quai_la_file_est_notee_sans_aucun_signal(self):
        self.issue(MURPHY, 2)
        with mock.patch("runwright.monitor.dock_state", return_value="docked"):
            self.assertEqual(self.probe(), [])
        self.assertEqual(self.rows(), [(MURPHY, 2)])
        self.assertEqual(self.store.events(kind="fact"), [])

    def test_une_lecture_en_echec_laisse_le_dernier_instantane(self):
        self.issue(MURPHY, 2)
        self.probe()
        before = waiting_snapshot.default_path().read_text()
        with mock.patch.object(self.host, "issues_with_field", side_effect=RateLimited(0, "secondary")):
            done = self.probe()
        self.assertTrue(done[0].startswith("error on "))
        self.assertEqual(waiting_snapshot.default_path().read_text(), before)

    def test_sans_issue_prete_la_liste_est_vide_et_non_absente(self):
        self.probe()
        self.assertEqual(self.noted()["waiting"], [])


class ReadTheSnapshotTest(SnapshotCase):
    def test_absent_ou_illisible_il_ne_dit_rien(self):
        path = waiting_snapshot.default_path()
        self.assertIsNone(waiting_snapshot.read(path))
        for text in ("{", "[]", json.dumps({"waiting": []}), json.dumps({"captured_at": "2026-12-09", "waiting": 3})):
            path.write_text(text)
            self.assertIsNone(waiting_snapshot.read(path), text)
