"""La philosophie par défaut : les sets de règles qu'un projet liste, et ceux qu'un rôle lit toujours
(bdridi/runwright#129)."""

import unittest

from runwright import philosophy
from tests.test_director_philosophy import PhilosophieTestCase


class SetsTestCase(PhilosophieTestCase):
    def lists(self, written: str) -> None:
        self.write(self.project / ".runwright" / "config.toml", f"[philosophy]\nsets = {written}\n")

    def plugin_rule(self, name: str, set_name: str) -> None:
        self.plugin_text(f"rules/{name}.md", f"---\nset: {set_name}\n---\nBody of {name}.\n")

    def philosophy_files(self) -> list[str]:
        return [inside for _, inside, _ in philosophy.files(str(self.project), self.plugin)]


class RegleDUnSetTest(SetsTestCase):
    def setUp(self):
        super().setUp()
        self.plugin_rule("R-red-test", "tdd")

    def test_un_set_non_liste_n_est_pas_lu(self):
        self.lists('["clean-code"]')
        self.assertNotIn("R-red-test", self.section())

    def test_un_set_liste_est_lu_sous_un_titre_qui_le_nomme(self):
        self.lists('["tdd"]')
        self.assertIn("### Rule R-red-test (plugin, set tdd)\nBody of R-red-test.", self.section())

    def test_un_set_ecrit_seul_vaut_une_liste_d_un_mot(self):
        self.lists('"tdd"')
        self.assertIn("R-red-test", self.section())

    def test_le_diagnoser_lit_tdd_meme_sans_aucun_set(self):
        self.lists("[]")
        self.assertIn("R-red-test", self.section("diagnoser"))

    def test_le_reviewer_lit_clean_code_meme_sans_aucun_set(self):
        self.plugin_rule("R-intent-names", "clean-code")
        self.lists("[]")
        self.assertIn("R-intent-names", self.section("reviewer"))
        self.assertNotIn("R-intent-names", self.section("developer"))

    def test_un_set_inconnu_ne_s_applique_jamais(self):
        self.plugin_rule("R-pairing", "pairing")
        self.lists('["pairing"]')
        self.assertNotIn("R-pairing", self.section())

    def test_une_regle_sans_set_est_lue_comme_avant(self):
        self.plugin_text("rules/R-batch.md", "One batch of points.\n")
        self.assertIn("### Rule R-batch (plugin)\nOne batch of points.", self.section())


class SetsDansLEmpreinteTest(SetsTestCase):
    def setUp(self):
        super().setUp()
        self.plugin_rule("R-given-when-then", "bdd")

    def test_la_regle_d_un_set_que_personne_ne_lit_n_y_est_pas(self):
        self.lists("[]")
        self.assertNotIn("philosophy/rules/R-given-when-then.md", self.philosophy_files())

    def test_la_regle_d_un_set_liste_y_est(self):
        self.lists('["bdd"]')
        self.assertIn("philosophy/rules/R-given-when-then.md", self.philosophy_files())

    def test_la_regle_d_un_set_qu_un_role_lit_toujours_y_est(self):
        self.plugin_rule("R-intent-names", "clean-code")
        self.lists("[]")
        self.assertIn("philosophy/rules/R-intent-names.md", self.philosophy_files())


if __name__ == "__main__":
    unittest.main()
