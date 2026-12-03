import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import config as cfg
from runwright import trust


def _ecrire(dossier: Path, contenu: str) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "config.toml").write_text(contenu)


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.projet = self.tmp / "mon-projet"
        self.projet.mkdir()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_les_defauts_du_repo_sont_charges(self):
        c = cfg.load_config(None)
        self.assertEqual(c["max_exchange_rounds"], 3)
        self.assertEqual(c["roles"]["developer"]["model"], "sonnet")

    def test_en_review_la_proposition_d_une_improve_et_le_merge_attendent_le_director(self):
        c = cfg.load_config(None)
        self.assertEqual("ask", trust.policy(c, "review", "improve", "proposal"))
        self.assertEqual("ask", trust.policy(c, "review", "improve", "merge"))

    def test_runwright_home_suit_la_variable_denvironnement(self):
        self.assertEqual(cfg.runwright_home(), self.home)

    def test_la_machine_surcharge_les_defauts_en_profondeur(self):
        _ecrire(self.home, '[roles.developer]\nmodel = "opus"\n')
        c = cfg.load_config(None)
        self.assertEqual(c["roles"]["developer"]["model"], "opus")
        self.assertEqual(c["roles"]["developer"]["cli"], "claude")

    def test_le_projet_surcharge_la_machine(self):
        _ecrire(self.home, "[capacity]\nlanes = 3\n")
        _ecrire(self.projet / ".runwright", 'project = "acme/app"\n[capacity]\nlanes = 5\n')
        c = cfg.load_config(str(self.projet))
        self.assertEqual(c["capacity"]["building"], {"lanes": 5, "machine_lanes": 10})
        self.assertEqual(c["project"], "acme/app")

    def test_l_ancien_capacity_a_plat_devient_les_couloirs_de_building(self):
        _ecrire(self.home, "[capacity]\nlanes = 3\nmachine_lanes = 7\n")
        c = cfg.load_config(str(self.projet))
        self.assertEqual({"building": {"lanes": 3, "machine_lanes": 7},
                          "shaping": {"lanes": 2, "machine_lanes": 10}}, c["capacity"])

    def test_dans_une_meme_couche_la_forme_par_famille_gagne_sur_la_forme_a_plat(self):
        _ecrire(self.home, "[capacity]\nlanes = 3\n[capacity.building]\nlanes = 6\n")
        self.assertEqual(6, cfg.load_config(None)["capacity"]["building"]["lanes"])

    def test_le_projet_surcharge_une_valeur_a_plat_de_la_machine(self):
        _ecrire(self.home, "[capacity]\nlanes = 3\n")
        _ecrire(self.projet / ".runwright", "[capacity.building]\nlanes = 5\n")
        self.assertEqual(5, cfg.load_config(str(self.projet))["capacity"]["building"]["lanes"])

    def test_un_projet_sans_repos_a_un_repo_nomme_comme_son_dossier(self):
        c = cfg.load_config(str(self.projet))
        self.assertEqual(c["repos"], [{"name": "mon-projet", "path": str(self.projet)}])

    def test_un_projet_sans_repos_nomme_son_repo_comme_son_repo_github(self):
        """#36 : le clone garde un vieux nom de dossier ; la clé du repo est celle du repo GitHub de `project`."""
        _ecrire(self.projet / ".runwright", 'project = "acme/app"\n')
        c = cfg.load_config(str(self.projet))
        self.assertEqual(c["repos"], [{"name": "app", "path": str(self.projet)}])

    def test_les_repos_du_projet_sont_gardes(self):
        _ecrire(self.projet / ".runwright", '[[repos]]\nname = "api"\npath = "/x/api"\n')
        self.assertEqual(cfg.load_config(str(self.projet))["repos"], [{"name": "api", "path": "/x/api"}])

    def test_le_registre_rend_le_dossier_d_un_projet_par_son_repo_ou_son_alias(self):
        _ecrire(self.home, f'[projects.app]\nproject = "acme/app"\npath = "{self.projet}"\n')
        machine = cfg.load_config(None)
        self.assertEqual(cfg.registered_dir("acme/app", machine), str(self.projet))
        self.assertEqual(cfg.registered_dir("app", machine), str(self.projet))
        self.assertIsNone(cfg.registered_dir("acme/other", machine))
        self.assertIsNone(cfg.registered_dir(None, machine))

    def test_la_config_d_un_projet_inscrit_est_lue_dans_son_dossier(self):
        _ecrire(self.home, f'[projects.app]\nproject = "acme/app"\npath = "{self.projet}"\n')
        _ecrire(self.projet / ".runwright", '[fields]\nstatus = "Ballet status"\n')
        machine = cfg.load_config(None)
        projet = cfg.project_config("acme/app", machine)
        self.assertEqual(projet["fields"]["status"], "Ballet status")
        self.assertEqual(projet["project_dir"], str(self.projet))
        self.assertIs(cfg.project_config("acme/other", machine), machine)

    def test_merge_ne_modifie_pas_ses_entrees(self):
        base = {"a": {"b": 1}}
        resultat = cfg.merge(base, {"a": {"c": 2}, "d": 3})
        self.assertEqual(resultat, {"a": {"b": 1, "c": 2}, "d": 3})
        self.assertEqual(base, {"a": {"b": 1}})

    def test_merge_remplace_les_listes(self):
        self.assertEqual(cfg.merge({"x": [1, 2]}, {"x": [3]}), {"x": [3]})


class TestFile(unittest.TestCase):
    def test_la_file_connait_la_valeur_qualified(self):
        self.assertEqual(cfg.queue_settings({})["qualified"], "qualified")


if __name__ == "__main__":
    unittest.main()
