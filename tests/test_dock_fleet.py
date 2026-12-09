"""#195 : la mer du bandeau est l'image de la flotte : un bateau par run vivant, un bateau à l'ancre par issue qui
attend. La page se joue dans `node` (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule

FLOWNEST, MURPHY, RUNWRIGHT, OUTSIDE = "acme/flownest", "acme/anti-murphy", "acme/runwright", "else/where"
REGISTRY = {FLOWNEST: "flownest", MURPHY: "antimurphy", RUNWRIGHT: "runwright"}


def _live(project: str, issue: int, workflow: str, progress: float | None) -> dict:
    return {"id": f"{workflow}-{issue}", "project": project, "issue": issue, "workflow": workflow,
            "status": "running", "progress": progress}


BUSY = [_live(FLOWNEST, 49, "build", .62), _live(FLOWNEST, 56, "heal", .18),
        _live(MURPHY, 31, "quick", .85), _live(RUNWRIGHT, 192, "quick", .35)]


def _band(live: list = BUSY, waiting: list | None = None, state: str = "sailing") -> str:
    return _play("return dockBanner();", {**EMPTY_OVERVIEW, "dock": {"state": state}, "aliases": REGISTRY,
                                          "live": live, "waiting": waiting})


def _boats(html: str, kind: str = "at-sea") -> list[dict]:
    """Chaque bateau de ce genre, dans l'ordre du HTML : son texte au survol, sa couleur et sa place."""
    found = re.findall(rf'<span class="dk-boat {kind}[^"]*"[^>]*style="--c:([^;"]+)(?:;--x:([^"]+))?"[^>]*title="([^"]*)"', html)
    return [{"colour": colour, "place": place, "title": title} for colour, place, title in found]


def _words_of(html: str) -> str:
    return _words(re.search(r'<span class="dk-txt">(.*?</span>)</span>', html, re.S).group(1))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RunsAtSeaTest(unittest.TestCase):
    """C1 : les runs en mer."""

    def test_un_bateau_par_run_de_gauche_a_droite_selon_son_avancement(self):
        self.assertEqual(["flownest · #56 · heal", "runwright · #192 · quick", "flownest · #49 · build",
                          "antimurphy · #31 · quick"], [boat["title"] for boat in _boats(_band())])

    def test_la_place_suit_l_avancement(self):
        places = [boat["place"] for boat in _boats(_band())]
        self.assertEqual(["0.18", "0.35", "0.62", "0.85"], [re.search(r"([\d.]+) \*", p).group(1) for p in places])

    def test_un_avancement_inconnu_est_au_depart(self):
        place = _boats(_band([_live(FLOWNEST, 1, "build", None)]))[0]["place"]
        self.assertIn("+ 0 *", place)

    def test_deux_runs_d_un_projet_ont_la_meme_couleur_et_deux_projets_non(self):
        colours = {boat["title"]: boat["colour"] for boat in _boats(_band())}
        self.assertEqual(colours["flownest · #56 · heal"], colours["flownest · #49 · build"])
        self.assertEqual(3, len(set(colours.values())))

    def test_la_couleur_suit_l_ordre_du_registre(self):
        shown = _play("return [FLEET_COLOURS, FLEET_GREY];")
        colours = [boat["colour"] for boat in _boats(_band([_live(RUNWRIGHT, 3, "quick", .9),
                                                            _live(FLOWNEST, 1, "quick", .1)]))]
        self.assertEqual([shown[0][0], shown[0][2]], colours)

    def test_un_projet_hors_du_registre_est_gris(self):
        grey = _play("return FLEET_GREY;")
        boat = _boats(_band([_live(OUTSIDE, 4, "quick", .5)]))[0]
        self.assertEqual((grey, f"{OUTSIDE} · #4 · quick"), (boat["colour"], boat["title"]))

    def test_un_run_sans_issue_se_nomme_par_son_projet_et_son_workflow(self):
        boat = _boats(_band([_live(FLOWNEST, None, "shape", .5)]))[0]
        self.assertEqual("flownest · shape", boat["title"])

    def test_le_survol_se_lit_aussi_sans_la_souris(self):
        self.assertIn('role="img" aria-label="flownest · #56 · heal"', _band())
        self.assertNotRegex(_band(), r'<span class="dk-scene fleet" aria-hidden')

    def test_un_run_fini_n_a_plus_de_bateau(self):
        self.assertEqual(3, len(_boats(_band(BUSY[1:]))))

    def test_les_mots_comptent_les_runs(self):
        self.assertEqual("Sailing · 4 runs at sea", _words_of(_band()))
        self.assertEqual("Sailing · 1 run at sea", _words_of(_band(BUSY[:1])))
        self.assertEqual("Sailing · no run at sea", _words_of(_band([])))

    def test_une_mer_vide_n_a_que_sa_vague(self):
        band = _band([])
        self.assertIn('<span class="dk-wave"', band)
        self.assertNotIn("dk-boat", band)

    def test_le_retour_au_port_garde_son_dessin(self):
        self.assertEqual([], _boats(_band(state="docking")))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MovingOnTest(unittest.TestCase):
    """C1 et C4 : d'un rafraîchissement à l'autre un bateau glisse de son ancienne place à la nouvelle."""

    def moves(self, reduced: bool) -> list:
        return _play(f"matchMedia = () => ({{matches:{str(reduced).lower()}}}); const moves = [];"
                     "const boat = (run, offsetLeft) => ({dataset:{run}, offsetLeft,"
                     " animate:frames => moves.push([run, frames.map(f => f.left)])});"
                     "sailOn({querySelectorAll:() => [boat('moved', 90), boat('same', 40), boat('new', 10)]},"
                     " {moved:60, same:40}); return moves;")

    def test_seul_le_bateau_qui_a_avance_glisse(self):
        self.assertEqual([["moved", ["60px", "90px"]]], self.moves(reduced=False))

    def test_avec_moins_d_animations_aucun_ne_glisse(self):
        self.assertEqual([], self.moves(reduced=True))


class FleetStyleTest(unittest.TestCase):

    def test_un_bateau_en_mer_est_a_sa_place_dans_sa_couleur(self):
        self.assertIn("left:var(--x)", _rule(".dk-scene.fleet .dk-boat"))
        self.assertIn("color:var(--c)", _rule(".dk-scene.fleet .dk-boat"))


if __name__ == "__main__":
    unittest.main()
