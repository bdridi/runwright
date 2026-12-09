import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import actions, blocks, shipyard


class BlocksTest(unittest.TestCase):
    def setUp(self):
        home, project = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.addCleanup(project.cleanup)
        self.home, self.folder = Path(home.name), Path(project.name)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _register(self, project_config=""):
        (self.home / "config.toml").write_text(f'[projects.flownest]\nproject = "bdridi/flownest"\npath = "{self.folder}"\n')
        (self.folder / ".runwright").mkdir()
        (self.folder / ".runwright" / "config.toml").write_text(project_config)

    def test_c1_chaque_action_integree_est_decrite_et_aucune_ne_manque(self):
        self.assertEqual(set(actions.ACTIONS), set(blocks.BUILTIN))
        built_in = shipyard.blocks(None)["actions"]
        self.assertEqual(14, len(built_in))
        self.assertTrue(all(a["what"] and a["results"] and a["plays"] for a in built_in))
        results = {a["name"]: a["results"] for a in built_in}
        self.assertEqual(["ok", "conflict", "base_modified", "red"], results["merge"])
        self.assertEqual(["ok", "red", "conflict", "unknown_mergeable", "no_checks"], results["wait_ci"])
        self.assertEqual(["ok", "red"], results["mark_qualified"])

    def test_c1_une_action_du_projet_montre_sa_commande_et_pas_pour_tous_les_projets(self):
        self._register('[actions.reindex]\ncommand = "make reindex"\n')
        mine = shipyard.blocks("bdridi/flownest")["project_actions"]
        self.assertEqual([("reindex", "make reindex", "project")], [(a["name"], a["command"], a["layer"]) for a in mine])
        self.assertEqual([], shipyard.blocks(None)["project_actions"])

    def test_c2_les_cinq_roles_disent_skill_modele_resultats_et_couche(self):
        self._register('[roles.developer]\nmodel = "opus"\n')
        roles = {r["name"]: r for r in shipyard.blocks("bdridi/flownest")["roles"]}
        self.assertEqual(["product", "architect", "developer", "diagnoser", "reviewer"], list(roles))
        self.assertEqual(("reviewer", "sonnet", ["approved", "rejected", "escalate"], "plugin"),
                         tuple(roles["reviewer"][k] for k in ("skill", "model", "results", "layer")))
        self.assertEqual(("opus", "project"), (roles["developer"]["model"], roles["developer"]["layer"]))

    def test_c2_un_role_du_projet_apparait_sans_toucher_au_tableau_de_bord(self):
        self._register('[roles.spiker]\nskill = "spiker"\nmodel = "haiku"\nresults = ["done"]\n')
        roles = {r["name"]: r for r in shipyard.blocks("bdridi/flownest")["roles"]}
        self.assertEqual(("haiku", ["done"], "project"), (roles["spiker"]["model"], roles["spiker"]["results"], roles["spiker"]["layer"]))

    def test_c3_les_gates_et_les_fins(self):
        view = shipyard.blocks(None)
        self.assertEqual([("gate", ["approve", "revise"]), ("parallel", ["ok", "(first failing branch's result)"])], [(k[0], k[2]) for k in view["kinds"]])
        self.assertEqual(["done", "escalate", "park"], [e[0] for e in view["ends"]])


if __name__ == "__main__":
    unittest.main()
