"""#147 : la page d'une mission a une tête légère, et son programme se lit comme un voyage en mer. La page se joue dans
`node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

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


if __name__ == "__main__":
    unittest.main()
