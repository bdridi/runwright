"""La philosophie par défaut : les sets de règles qu'un projet liste, et ceux qu'un rôle lit toujours
(bdridi/runwright#129)."""

import os
import unittest
from pathlib import Path
from unittest import mock

from runwright import philosophy
from tests.test_director_philosophy import PhilosophieTestCase, developer_prompt

ROOT = Path(__file__).resolve().parent.parent
RULES = sorted((ROOT / "philosophy" / "rules").glob("*.md"))
SKILL_TEXTS = {path: path.read_text(encoding="utf-8") for path in (ROOT / "skills").rglob("*.md")}
GONE = ("tdd", "bdd", "clean-code")  # leurs pratiques sont des règles : plus rien à garder dans un skill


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


def split(rule: Path) -> tuple[list[str], str]:
    """Les lignes du front matter d'une règle livrée, et son corps."""
    _, meta, body = rule.read_text(encoding="utf-8").split("---\n", 2)
    return meta.splitlines(), body.strip()


class ReglesLivreesTest(PhilosophieTestCase):
    """Les pratiques que portaient les skills sont les règles du plugin : déplacées, jamais copiées."""

    def test_c1_un_projet_qui_liste_tdd_donne_la_regle_a_son_developer_et_nulle_part_ailleurs(self):
        self.write(self.project / ".runwright" / "config.toml", '[philosophy]\nsets = ["tdd"]\n')
        _, body = split(ROOT / "philosophy" / "rules" / "R-red-test.md")
        self.assertIn(f"### Rule R-red-test (plugin, set tdd)\n{body}", developer_prompt(self.project))
        for line in body.splitlines():
            self.assertEqual([], [path for path, skill in SKILL_TEXTS.items() if line in skill], line)

    def test_chaque_regle_livree_nomme_son_set_et_ses_roles(self):
        self.assertEqual(21, len(RULES))
        for rule in RULES:
            with self.subTest(rule=rule.stem):
                meta = dict(line.split(": ", 1) for line in split(rule)[0])
                self.assertIn(meta["set"], philosophy.SETS)
                self.assertRegex(meta["roles"], r"^\[(product|architect|developer|diagnoser|reviewer)(, \w+)*\]$")

    def test_le_controle_de_structure_ne_leur_trouve_rien(self):
        # la couche contrôlée est la plus forte : la machine, posée ici sur le dossier du plugin
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(ROOT)}):
            self.assertEqual([], philosophy.layer_problems(None))

    def test_aucune_ligne_d_une_regle_n_est_restee_dans_un_skill(self):
        for rule in RULES:
            for line in (line.strip() for line in split(rule)[1].splitlines()):
                if len(line) >= 20:
                    with self.subTest(rule=rule.stem, line=line):
                        self.assertEqual([], [path for path, skill in SKILL_TEXTS.items() if line in skill])

    def test_seuls_les_guides_de_conception_restent_des_skills(self):
        for name in GONE:
            self.assertFalse((ROOT / "skills" / name).exists(), name)
        for guide in ("ddd", "ux"):
            self.assertTrue((ROOT / "skills" / guide / "SKILL.md").is_file(), guide)


if __name__ == "__main__":
    unittest.main()
