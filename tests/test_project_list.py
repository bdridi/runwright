"""#144 : la liste des projets défile seule, se cherche, et devient un tiroir sur un téléphone. La page se joue dans
`node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule, _title

# La machine occupée de l'aperçu : huit projets, dont trois du même propriétaire.
EIGHT = {"bdridi/runwright": "runwright", "bdridi/anti-murphy": "antimurphy", "bdridi/tether": "tether",
         "FlowNestFR/flownest-specs": "flownest", "acme-labs/harbor-api": "harbor", "acme-labs/atelier-shop": "atelier",
         "lumo-app/lumo": "lumo", "nova-co/orbit": "orbit"}


def _machine(projects: int = 8, **values) -> dict:
    """La vue d'ensemble d'une machine de ses `projects` premiers projets."""
    aliases = dict(list(EIGHT.items())[:projects])
    return {**EMPTY_OVERVIEW, "projects": list(aliases), "aliases": aliases, **values}


def _titles(html: str) -> list[str]:
    return [_title(card) for card in re.findall(r"<button\b[^>]*data-project.*?</button>", html, re.S)]


def _sidebar_markup() -> str:
    return re.search(r'<aside class="side">.*?</aside>', PAGE.read_text(), re.S).group()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AllProjectsAboveTheListTest(unittest.TestCase):
    """C1 : « All projects » reste au-dessus de la liste qui défile."""

    def test_all_projects_est_peint_hors_de_la_liste(self):
        above, listed = _play("paintSide(); return [elements['all-projects'].innerHTML, elements.projects.innerHTML];",
                              _machine())
        self.assertEqual(["All projects"], _titles(above))
        self.assertEqual(list(EIGHT.values()), _titles(listed))


class OwnScrollStyleTest(unittest.TestCase):
    """C1 : la liste défile seule, l'état de la machine reste au pied de la sidebar."""

    def test_la_sidebar_empile_all_projects_la_liste_puis_son_pied(self):
        markup = _sidebar_markup()
        places = [markup.index(mark) for mark in ('id="all-projects"', 'id="projects"', 'class="side-foot"')]
        self.assertEqual(sorted(places), places)

    def test_la_liste_prend_la_place_restante_et_defile(self):
        for declaration in ("flex:1 1 0", "overflow-y:auto", "align-content:start"):
            self.assertIn(declaration, _rule(".plist"))

    def test_le_reste_de_la_sidebar_ne_se_comprime_pas(self):
        self.assertIn(".side > * { flex:none; }", PAGE.read_text())


if __name__ == "__main__":
    unittest.main()
