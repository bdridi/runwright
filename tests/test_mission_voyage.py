"""#147 : la page d'une mission a une tête légère, et son programme se lit comme un voyage en mer. La page se joue dans
`node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest
import xml.etree.ElementTree as ElementTree

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _mission, _play, _words
from tests.test_project_cards import _rule
from tests.test_project_list import _drive

MILESTONE = "CAP-007 · Sourced assumptions"
OBJECTIVE = "Deliver the issues of this milestone, nothing beyond them, in the proposed order."


def _sourced(**values) -> dict:
    return _mission(**{"id": "cap7", "milestone": MILESTONE, "objective": OBJECTIVE, **values})


def _card(mission: dict) -> str:
    return _play("return missionCard(OV.missions[0]);", {**EMPTY_OVERVIEW, "missions": [mission]})


def _fitted(scroll_height: int, client_height: int) -> bool:
    """« more » est-il caché après la peinture d'un objectif de cette hauteur, coupé à cette hauteur ?"""
    return _play("const more = {hidden:true};"
                 f"const text = {{scrollHeight:{scroll_height}, clientHeight:{client_height}, nextElementSibling:more}};"
                 "document.querySelectorAll = asked => asked === '.obj-t.clamp' ? [text] : [];"
                 "fitObjectives(); return more.hidden;")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LighterHeadTest(unittest.TestCase):
    """C1 : la tête légère."""

    def test_l_objectif_est_un_texte_simple_coupe_avec_more_cache_tant_qu_on_n_a_pas_mesure(self):
        head = _card(_sourced())
        self.assertIn(f'<p class="obj-t clamp">{OBJECTIVE}</p>', head)
        self.assertRegex(head, r'<button class="obj-more" data-objective="cap7" aria-expanded="false" hidden>more</button>')

    def test_une_mission_sans_objectif_n_a_pas_de_bloc(self):
        self.assertNotIn('class="obj', _card(_sourced(objective=None)))

    def test_un_objectif_de_cinq_lignes_montre_more(self):
        self.assertFalse(_fitted(scroll_height=5 * 22, client_height=3 * 22))

    def test_un_objectif_d_une_ligne_ne_montre_rien(self):
        self.assertTrue(_fitted(scroll_height=22, client_height=22))

    def test_un_clic_montre_tout_et_less_un_second_recoupe(self):
        folded, unfolded, again = _drive(
            "location.hash = '#/missions/cap7'; const page = () => elements.page.innerHTML;"
            "fire('hashchange', {}); await settle(); const folded = page();"
            "await click('[data-objective]', {objective:'cap7'}); const unfolded = page();"
            "await click('[data-objective]', {objective:'cap7'}); return [folded, unfolded, page()];",
            {**EMPTY_OVERVIEW, "missions": [_sourced()]})
        self.assertIn('class="obj-t clamp"', folded)
        self.assertIn('<p class="obj-t">', unfolded)
        self.assertRegex(unfolded, r'aria-expanded="true">less</button>')
        self.assertIn('class="obj-t clamp"', again)


class LighterHeadStyleTest(unittest.TestCase):
    """C1 : les tailles et le fond."""

    def test_le_titre_fait_23_px_en_semi_gras(self):
        self.assertIn("font-size:23px; font-weight:600", _rule(".m-title"))

    def test_l_objectif_fait_14_px_en_normal_sur_un_fond_clair(self):
        self.assertIn("font-size:14px; font-weight:400", _rule(".obj-t"))
        self.assertIn("background:var(--soft)", _rule(".obj"))

    def test_il_est_coupe_a_trois_lignes(self):
        self.assertIn("-webkit-line-clamp:3", _rule(".obj-t.clamp"))

    def test_un_bouton_cache_ne_se_voit_pas(self):
        self.assertIn("display:none", _rule(".obj-more[hidden]"))

    def test_la_mesure_suit_chaque_peinture(self):
        self.assertRegex(PAGE.read_text(), r"paintTicks\(\);\s*fitObjectives\(\);")


SLUGS = {
    70: "market-returns · Market returns follow the official statistics",
    71: "sourced-engine-values · Every engine value carries its source",
    72: "assumptions · The assumptions behind the trajectory",
    73: "retirement-age-by-birth-year · Retirement age follows the birth year",
    74: "unemployment-allowance-rule · Unemployment allowance follows the insurer's rules",
    75: "capital-taxes-2026 · Capital taxes and the 2026 property tax",
    76: "household-expenses-from-income · Household expenses follow income",
}


def _row(issue, state, **values) -> dict:
    return {"issue": issue, "title": SLUGS.get(issue), "key": None, "state": state, "blocked_by": [], "run": None,
            "node": None, "worker": None, **values}


def _voyaging(*states: str) -> dict:
    """La mission des sept issues #70 à #76, chacune dans cet état."""
    programme = [_row(issue, state) for issue, state in zip(SLUGS, states)]
    return _sourced(programme=programme, progress={"done": states.count("done"), "total": len(programme)})


UNDERWAY = _voyaging("done", "done", "done", "running", "todo", "todo", "todo")


def _sea(mission: dict, width: int = 900):
    """Le dessin du voyage, lu comme du XML, sur une page de cette largeur."""
    svg = _play(f"document.getElementById('page').clientWidth = {width}; return voyage(OV.missions[0]);",
                {**EMPTY_OVERVIEW, "missions": [mission]})
    return ElementTree.fromstring(svg)


def _classed(sea, name: str) -> list:
    return [part for part in sea.iter() if name in part.get("class", "").split()]


def _place(part) -> tuple[float, float]:
    x, y = re.search(r"translate\(([-\d.]+) ([-\d.]+)\)", part.get("transform")).groups()
    return float(x), float(y)


def _islands(sea) -> list:
    """Les îles des issues, le trésor à part."""
    return [isle for isle in _classed(sea, "isl") if "treasure" not in isle.get("class")]


def _label(isle) -> str:
    return "".join(text.text for text in isle.iter("text"))


def _ship_x(sea) -> float:
    return _place(_classed(sea, "ship")[0])[0]


def _counter(mission: dict) -> str:
    bar = re.search(r'<div class="v-bar">(.*?)</div>', _card(mission), re.S).group(1)
    return _words(bar)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class VoyageUnderwayTest(unittest.TestCase):
    """C2 : le voyage en cours."""

    def setUp(self):
        self.sea = _sea(UNDERWAY)
        self.islands = _islands(self.sea)

    def test_le_port_puis_sept_iles_dans_l_ordre_du_programme_puis_le_tresor(self):
        self.assertEqual([f"#{issue}" for issue in SLUGS], [_label(isle) for isle in self.islands])
        places = [_place(part)[0] for part in (*_classed(self.sea, "port"), *self.islands, *_classed(self.sea, "treasure"))]
        self.assertEqual(9, len(places))
        self.assertEqual(sorted(places), places)

    def test_le_tresor_est_l_objectif(self):
        self.assertEqual("Treasure: the objective", _label(_classed(self.sea, "treasure")[0]))

    def test_l_ordre_est_celui_du_programme_meme_quand_une_issue_finit_avant_son_tour(self):
        islands = _islands(_sea(_voyaging("todo", "done", "running", "todo", "todo", "todo", "todo")))
        self.assertEqual([f"#{issue}" for issue in SLUGS], [_label(isle) for isle in islands])

    def test_les_trois_premieres_ont_un_drapeau_la_73_est_en_vue_les_dernieres_sont_estompees(self):
        self.assertEqual(["done"] * 3 + ["current"] + ["future"] * 3,
                         [isle.get("class").split()[1] for isle in self.islands])
        self.assertEqual([1, 1, 1, 0, 0, 0, 0], [len(_classed(isle, "flag")) for isle in self.islands])
        self.assertEqual([0, 0, 0, 1, 0, 0, 0], [len(_classed(isle, "cur-halo")) for isle in self.islands])

    def test_le_bateau_est_entre_la_72_et_la_73(self):
        before, current = (_place(isle)[0] for isle in self.islands[2:4])
        self.assertAlmostEqual((before + current) / 2, _ship_x(self.sea), delta=1)

    def test_une_issue_escaladee_est_aussi_celle_en_cours(self):
        islands = _islands(_sea(_voyaging("done", "done", "done", "escalated", "todo", "todo", "todo")))
        self.assertIn("current", islands[3].get("class"))

    def test_le_compteur(self):
        self.assertEqual("3 / 7 islands taken · 1 running · 3 planned", _counter(UNDERWAY))

    def test_une_issue_bloquee_ou_en_brouillon_reste_prevue_et_les_autres_etats_se_comptent_a_part(self):
        mission = _voyaging("done", "waiting", "escalated", "stopped", "blocked", "draft", "todo")
        self.assertEqual("1 / 7 islands taken · 1 running · 3 planned · 1 needs a decision · 1 stopped", _counter(mission))

    def test_une_mission_sans_programme_attend(self):
        self.assertEqual("Waiting for the programme from the preparation", _counter(_sourced()))

    def test_la_bulle_de_la_73(self):
        self.assertEqual("#73 · retirement-age-by-birth-year · Retirement age follows the birth year",
                         self.islands[3].get("data-tip"))
        self.assertEqual("0", self.islands[3].get("tabindex"))

    def test_la_bulle_d_une_issue_sans_titre_et_d_un_brouillon(self):
        rows = [_row(80, "todo"), _row(None, "draft", key="wishlist", title="Wishlist <v2>")]
        islands = _islands(_sea(_sourced(programme=rows, progress={"done": 0, "total": 2})))
        self.assertEqual(["#80 · issue added on the way", "draft wishlist · Wishlist <v2>"],
                         [isle.get("data-tip") for isle in islands])
        self.assertEqual(["#80", "wishlist"], [_label(isle) for isle in islands])


def _pointing(gesture: str) -> list:
    """La bulle après ce geste sur l'île #73, puis après le même geste à côté."""
    return _drive("const tip = document.getElementById('tip'); tip.hidden = true; tip.style = {};"
                  "const isle = {dataset:{tip:'#73 · title'}, getBoundingClientRect:() => ({left:100, top:200, width:44})};"
                  f"fire('{gesture}', {{target:{{closest:asked => asked === '[data-tip]' ? isle : null}}}});"
                  "const shown = [tip.hidden, tip.textContent];"
                  f"fire('{gesture}', {{target:{{closest:() => null}}}}); return [...shown, tip.hidden];")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class IslandTipTest(unittest.TestCase):
    """C2 : au survol, ou au toucher sur un téléphone, une île dit son issue."""

    def test_au_survol(self):
        self.assertEqual([False, "#73 · title", True], _pointing("mouseover"))

    def test_au_toucher(self):
        self.assertEqual([False, "#73 · title", True], _pointing("click"))

    def test_au_clavier(self):
        self.assertEqual([False, "#73 · title", True], _pointing("focusin"))

    def test_la_bulle_est_dans_la_page_cachee(self):
        self.assertIn('<div class="tip" id="tip" role="tooltip" hidden></div>', PAGE.read_text())
        self.assertIn("display:none", _rule(".tip[hidden]"))


START = _voyaging(*["todo"] * 7)
COMPLETE = _voyaging(*["done"] * 7)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class VoyageEndsTest(unittest.TestCase):
    """C3 : les deux bouts."""

    def _closer_to(self, sea, here, there):
        self.assertLess(abs(_ship_x(sea) - _place(here)[0]), abs(_ship_x(sea) - _place(there)[0]) / 2)

    def test_rien_de_commence_le_bateau_est_au_port(self):
        sea = _sea(START)
        self._closer_to(sea, _classed(sea, "port")[0], _islands(sea)[0])

    def test_rien_de_commence_toutes_les_iles_sont_estompees_et_la_route_reste_a_faire(self):
        sea = _sea(START)
        self.assertEqual(["future"] * 7, [isle.get("class").split()[1] for isle in _islands(sea)])
        self.assertEqual([], _classed(sea, "vy-done"))

    def test_rien_de_commence_le_compteur(self):
        self.assertEqual("0 / 7 islands taken · 0 running · 7 planned", _counter(START))

    def test_la_premiere_en_cours_le_bateau_a_quitte_le_port(self):
        sea = _sea(_voyaging("running", *["todo"] * 6))
        port, first = _place(_classed(sea, "port")[0])[0], _place(_islands(sea)[0])[0]
        self.assertAlmostEqual((port + first) / 2, _ship_x(sea), delta=1)

    def test_tout_est_pris_chaque_ile_a_son_drapeau_et_le_bateau_est_au_tresor(self):
        sea = _sea(COMPLETE)
        self.assertEqual([1] * 7, [len(_classed(isle, "flag")) for isle in _islands(sea)])
        self._closer_to(sea, _classed(sea, "treasure")[0], _islands(sea)[-1])

    def test_tout_est_pris_le_compteur_ne_dit_que_les_iles(self):
        self.assertEqual("7 / 7 islands taken", _counter(COMPLETE))

    def test_une_mission_sans_programme_garde_son_bateau_au_port(self):
        sea = _sea(_sourced())
        self._closer_to(sea, _classed(sea, "port")[0], _classed(sea, "treasure")[0])


if __name__ == "__main__":
    unittest.main()
