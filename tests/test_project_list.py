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


def _search(text: str, projects: int = 8) -> tuple[str, str]:
    """Ce que montrent All projects et la liste quand le director tape ce texte."""
    return tuple(_play(f"paintSide(); searchProjects('{text}');"
                       "return [elements['all-projects'].innerHTML, elements.projects.innerHTML];", _machine(projects)))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SearchBoxTest(unittest.TestCase):
    """C2 : la recherche des projets."""

    def test_la_boite_apparait_a_partir_de_six_projets(self):
        shown = [_play("paintSide(); return !elements.psearchbox.hidden;", _machine(count)) for count in (3, 5, 6, 8)]
        self.assertEqual([False, False, True, True], shown)
        self.assertRegex(_sidebar_markup(), r'<label class="psearch" id="psearchbox" hidden>')
        self.assertIn(".psearch[hidden] { display:none; }", PAGE.read_text())

    def test_une_partie_de_l_alias_ne_garde_que_ce_projet(self):
        above, listed = _search("harb")
        self.assertEqual(["harbor"], _titles(listed))
        self.assertIn("acme-labs/harbor-api", listed)
        self.assertEqual(["All projects"], _titles(above))

    def test_le_proprietaire_garde_tous_ses_projets(self):
        self.assertEqual(["runwright", "antimurphy", "tether"], _titles(_search("bdridi")[1]))

    def test_la_casse_et_les_blancs_autour_ne_comptent_pas(self):
        self.assertEqual(["flownest"], _titles(_search("  FLOWnest ")[1]))

    def test_un_projet_sans_alias_se_cherche_par_son_nom_complet(self):
        listed = _play("paintSide(); searchProjects('harbor'); return elements.projects.innerHTML;",
                       _machine(aliases={}))
        self.assertEqual(["acme-labs/harbor-api"], _titles(listed))

    def test_rien_ne_correspond_la_liste_le_dit_et_propose_d_effacer(self):
        above, listed = _search("zzz")
        self.assertEqual("No project matches Clear search", _words(listed))
        self.assertIn("data-clear-search", listed)
        self.assertEqual(["All projects"], _titles(above))

    def test_effacer_la_recherche_vide_la_boite_et_rend_tous_les_projets(self):
        text, listed = _play("paintSide(); document.getElementById('psearch').value = 'zzz'; searchProjects('zzz'); clearSearch();"
                             "return [elements.psearch.value, elements.projects.innerHTML];", _machine())
        self.assertEqual("", text)
        self.assertEqual(list(EIGHT.values()), _titles(listed))

    def test_sans_boite_une_recherche_passee_ne_cache_aucun_projet(self):
        listed = _play("paintSide(); searchProjects('harb'); OV.projects = OV.projects.slice(0, 3); paintSide();"
                       "return elements.projects.innerHTML;", _machine())
        self.assertEqual(["runwright", "antimurphy", "tether"], _titles(listed))


if __name__ == "__main__":
    unittest.main()
