"""La preview d'un écran (#182) : une branche à elle, que l'issue désigne et que personne ne compare au pixel."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "philosophy" / "rules"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ReviewRuleTest(unittest.TestCase):
    def test_le_reviewer_juge_les_criteres_jamais_la_ressemblance(self):
        rule = _text(RULES / "R-preview-not-compared.md")
        self.assertIn("set: ux\nroles: [developer, reviewer]\n", rule)
        self.assertIn("never the likeness to the screenshots", rule)
        self.assertFalse((RULES / "R-preview-compared.md").exists())

    def test_la_regle_ux_nomme_la_regle_qui_existe(self):
        named = re.findall(r"R-[a-z-]+[a-z]", _text(ROOT / "skills" / "ux" / "SKILL.md"))
        self.assertEqual([], [rule for rule in named if not (RULES / f"{rule}.md").exists()])


def _skill(name: str) -> str:
    return _text(ROOT / "skills" / name / "SKILL.md")


class PreviewBranchTest(unittest.TestCase):
    def test_la_preview_part_de_la_branche_par_defaut_et_se_pousse_sur_la_sienne(self):
        ux = _skill("ux")
        self.assertIn('git worktree add -b preview/<slug> "$(mktemp -d)/preview" origin/<default branch>', ux)
        self.assertIn("git push -u origin preview/<slug>", ux)
        self.assertNotIn("drop the preview code", ux)
        self.assertNotIn("with the feature, keep", ux)

    def test_rien_n_en_entre_dans_les_specs_et_seul_le_director_la_supprime(self):
        ux = _skill("ux")
        self.assertIn("Nothing of it enters the specs branch, its pull request or `features/`", ux)
        self.assertIn("the director deletes it, never you", ux)
        self.assertIn("is written as a criterion, never as a screenshot", ux)

    def test_le_shaping_et_le_product_disent_l_exception_a_leur_frontiere(self):
        for name in ("shape", "product"):
            with self.subTest(skill=name):
                self.assertIn("preview/<slug>", _skill(name))


class IssuePointsToPreviewTest(unittest.TestCase):
    def test_l_issue_lie_la_branche_et_chaque_capture_ou_dit_que_c_est_saute(self):
        ux = _skill("ux")
        self.assertIn("https://github.com/<repo>/tree/preview/<slug>", ux)
        self.assertIn("https://github.com/<repo>/blob/preview/<slug>/<path of the screenshot>", ux)

    def test_le_format_des_drafts_du_product_porte_la_section(self):
        product = _skill("product")
        self.assertIn("`## Preview`", product)
        self.assertIn("`Preview: skipped`", product)


if __name__ == "__main__":
    unittest.main()
