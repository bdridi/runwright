"""#141 : la marque, le menu des sections et ses comptes. La page se joue dans `node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import PAGE, _play, _words


def _sidebar() -> str:
    return re.search(r'<aside class="side">.*?</aside>', PAGE.read_text(), re.S).group()


def _brand() -> str:
    """Le premier élément de la sidebar."""
    return re.match(r'<aside class="side">\s*(<a class="brand".*?</a>)', _sidebar(), re.S).group(1)


class BrandTest(unittest.TestCase):
    """C1 : la marque en tête de la sidebar."""

    def test_la_sidebar_commence_par_le_logo_et_le_nom(self):
        self.assertEqual("Runwright", _words(_brand()))
        self.assertIn('<svg class="logo" viewBox="0 0 32 32" aria-hidden="true">', _brand())

    def test_le_logo_est_un_dessin_vectoriel_d_un_chapeau_a_ruban_rouge_sur_une_barre_a_roue(self):
        for part in ('class="wheel"', 'class="hat"', 'class="hat-band"'):
            self.assertIn(part, _brand())
        self.assertNotIn("<image", _brand())
        self.assertIn(".logo .hat-band { fill:#d62839; }", PAGE.read_text())

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_un_clic_depuis_les_workflows_ouvre_la_vue_d_ensemble(self):
        href = re.search(r'href="([^"]*)"', _brand()).group(1)
        before, after = _play(f"location.hash = '#/wf'; const before = route().page; location.hash = '{href}';"
                              "return [before, route().page];")
        self.assertEqual(("wf", "overview"), (before, after))


if __name__ == "__main__":
    unittest.main()
