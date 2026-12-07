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


SECTIONS = ["Overview", "Workflows", "Missions", "Costs", "Clinic"]
ICONS = ["fa-compass", "fa-diagram-project", "fa-flag", "fa-coins", "fa-stethoscope"]


def _entries(menu: str) -> list[str]:
    """Chaque lien d'un menu, dans l'ordre."""
    return re.findall(r"<a\b.*?</a>", menu, re.S)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SectionMenuTest(unittest.TestCase):
    """C2 : le menu des sections, en haut sur un écran large et en bas sur un téléphone."""

    def test_cinq_entrees_dans_l_ordre_chacune_avec_une_icone_et_son_nom(self):
        for menu in _play("const m = menu(route()); return [m.nav, m.tabs];"):
            self.assertEqual(SECTIONS, [_words(entry) for entry in _entries(menu)])
            self.assertEqual(ICONS, [re.search(r'<i class="fa-solid (fa-[\w-]+)" aria-hidden="true">', entry).group(1)
                                     for entry in _entries(menu)])

    def test_seule_la_page_courante_est_marquee(self):
        for menu in _play("location.hash = '#/costs/runs'; const m = menu(route()); return [m.nav, m.tabs];"):
            self.assertEqual(["Costs"], [_words(entry) for entry in _entries(menu) if 'class="on"' in entry])
            self.assertEqual(["Costs"], [_words(entry) for entry in _entries(menu) if 'aria-current="page"' in entry])

    def test_l_entree_courante_est_remplie_et_grasse(self):
        page = PAGE.read_text()
        self.assertIn(".top nav a.on { background:var(--accent-bg); color:var(--accent); font-weight:600;", page)
        self.assertIn(".tabbar a.on { color:var(--accent); font-weight:600; }", page)

    def test_sur_un_telephone_les_cinq_tiennent_sur_une_rangee_d_au_moins_44_px(self):
        page = PAGE.read_text()
        self.assertIn(".tabbar { display:grid; grid-template-columns:repeat(5, minmax(0, 1fr));", page)
        height = re.search(r"\.tabbar a \{[^}]*min-height:(\d+)px", page).group(1)
        self.assertGreaterEqual(int(height), 44)


if __name__ == "__main__":
    unittest.main()
