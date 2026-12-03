"""Reproduction de #68 : les noms par défaut des champs d'issue contiennent un deux-points, que GitHub refuse."""

import re
import unittest

from runwright import config as cfg
from runwright.adapters.fake_code_host import FakeCodeHost

# Ce que `createIssueField` refuse : « Quotes, colons, and @ are not allowed. »
REFUSES_PAR_GITHUB = re.compile(r"[:\"'@]")

# Décision du director (2026-12-03) sur #68 : les noms par défaut, déjà créés sur les deux propriétaires.
NOMS_DECIDES = {"status": "Runwright Status", "size": "Runwright Size", "trust": "Runwright Trust"}


class TestNomsDeChampsAcceptesParGitHub(unittest.TestCase):
    def test_les_noms_par_defaut_n_ont_ni_deux_points_ni_guillemets_ni_arobase(self):
        for cle, nom in cfg.FIELD_DEFAULTS.items():
            with self.subTest(champ=cle):
                self.assertIsNone(REFUSES_PAR_GITHUB.search(nom), f"GitHub refuses the field name {nom!r}")

    def test_la_config_du_plugin_donne_les_noms_decides_par_le_director(self):
        self.assertEqual(cfg.field_names(cfg.load_config(None)), NOMS_DECIDES)

    def test_les_defauts_du_code_sont_les_noms_decides_par_le_director(self):
        self.assertEqual(cfg.FIELD_DEFAULTS, NOMS_DECIDES)

    def test_le_fake_refuse_comme_github_un_nom_de_champ_interdit(self):
        host = FakeCodeHost()
        host.add_issue("acme/app", 1)
        for nom in ("A: B", 'A "B"', "A 'B'", "A @B"):
            with self.subTest(nom=nom), self.assertRaises(RuntimeError):
                host.set_field("acme/app", 1, nom, "ready")
        self.assertEqual(host.get_issue("acme/app", 1).fields, {})


if __name__ == "__main__":
    unittest.main()
