"""#166 : supprimer un workflow depuis le Shipyard. La page se joue dans `node` avec un serveur faux ; sans `node`, ces
tests sont sautés. Le refus est celui du vrai fournisseur (`test_shipyard`), passé tel quel à la page."""

import json
import shutil
import unittest

from tests.test_dashboard_english import _words
from tests.test_shipyard_editor_page import _editor, _plugin_build


def _open(found, then, respond=None, project="bdridi/flownest"):
    hash_ = f"#/shipyard/workflows/{found['layer']}/{found['name']}"
    return _editor(f"project = {json.dumps(project)}; location.hash = {json.dumps(hash_)}; DATA = given.respond.data;"
                   + then, {"data": found, **(respond or {})})


def _found(layer, name, **more):
    return {**_plugin_build(), "layer": layer, "name": name, "overrides": [], "uncommitted": False, **more}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardDeletePageTest(unittest.TestCase):
    def test_c1_un_workflow_du_plugin_n_a_pas_delete_et_ceux_de_la_machine_et_du_projet_l_ont(self):
        for layer, expected in (("plugin", False), ("machine", True), ("project", True)):
            html, _, _ = _open(_found(layer, "review-only"), "return shipyardPage();")
            self.assertEqual(expected, 'data-sy="delete"' in html, layer)

    def test_c1_delete_demande_confirmation_puis_supprime_et_revient_a_la_liste(self):
        result, calls, _ = _open(_found("machine", "review-only"),
                                 "await askDelete(DATA); const modal = modals[0]; await deleteWorkflow(DATA);"
                                 "return [modal, location.hash];", {"delete": [{"deleted": False}, {"deleted": True}]})
        modal, hash_ = result
        self.assertIn("Delete review-only from the machine?", _words(modal))
        self.assertIn("~/.runwright/workflows/review-only.yaml is removed.", _words(modal))
        self.assertEqual("#/shipyard/workflows", hash_)
        self.assertEqual([False, True], [call["body"]["confirm"] for call in calls if call["route"] == "delete"])

    def test_c2_ce_que_la_suppression_decouvre(self):
        every = "The plugin's review-only applies again in every project that has no review-only of its own."
        for layer, line in (("machine", every), ("project", "The plugin's review-only applies again in flownest.")):
            modal, _, _ = _open(_found(layer, "review-only", overrides=["plugin"]),
                                "await askDelete(DATA); return modals[0];")
            self.assertIn(line, _words(modal), layer)
        bare, _, _ = _open(_found("machine", "review-only"), "await askDelete(DATA); return modals[0];")
        self.assertNotIn("applies again", _words(bare))

    def test_c2_un_workflow_de_projet_commite_dit_que_la_suppression_ne_l_est_pas(self):
        said = "The deletion is not committed: commit it to share it."
        for uncommitted in (False, True):
            modal, _, _ = _open(_found("project", "build", uncommitted=uncommitted),
                                "await askDelete(DATA); return modals[0];")
            self.assertEqual(not uncommitted, said in _words(modal))
        machine, _, _ = _open(_found("machine", "build"), "await askDelete(DATA); return modals[0];")
        self.assertNotIn("not committed", _words(machine))

    def test_c3_un_run_vivant_refuse_avec_son_lien_et_rien_n_est_confirme(self):
        run = {"id": "r1", "project": "bdridi/flownest", "issue": 7, "status": "escalated"}
        refused = {"status": 409, "body": {"error": "1 live run uses review-only: finish or abandon it first",
                                           "runs": [run]}}
        modal, calls, _ = _open(_found("machine", "review-only"), "await askDelete(DATA); return modals[0];",
                                {"delete": [refused]})
        self.assertIn("1 live run uses review-only: finish or abandon it first", _words(modal))
        self.assertIn('href="#/run/r1"', modal)
        self.assertNotIn('data-sy="delete-confirmed"', modal)
        self.assertEqual(1, len(calls))


if __name__ == "__main__":
    unittest.main()
