"""#145 : le quai est un bandeau nautique bas, ses trois états se lisent à leurs mots et à leur dessin. La page se joue
dans `node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule


def _band(state: str, live: tuple[str, ...] = ()) -> str:
    """Le HTML du bandeau d'une machine dans cet état, avec ces runs vivants."""
    runs = [{"id": run, "project": "shop", "status": "running"} for run in live]
    return _play("return dockBanner();", {**EMPTY_OVERVIEW, "dock": {"state": state}, "live": runs})


def _part(html: str, name: str) -> str:
    """Le texte lu dans la partie `dk-txt` ou `dock-acts` du bandeau, jusqu'à la partie suivante."""
    return _words(re.search(rf'<span class="{name}">(.*?)(?=<span class="(?:dk-scene|dock-acts)|$)', html, re.S).group(1))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SailingBandTest(unittest.TestCase):
    """C1 : en mer."""

    def test_le_bandeau_dit_ce_que_fait_la_machine(self):
        self.assertEqual("Sailing · the machine takes new runs", _part(_band("sailing"), "dk-txt"))

    def test_le_voilier_est_sur_la_vague(self):
        self.assertRegex(_band("sailing"), r'<span class="dk-scene" aria-hidden="true"><span class="dk-wave"></span>'
                                           r'<span class="dk-boat"><svg')

    def test_le_bouton_dock_et_son_indice(self):
        self.assertEqual("park runs waiting on a gate Dock", _part(_band("sailing"), "dock-acts"))


class GlidingBoatStyleTest(unittest.TestCase):
    """C1 : le bateau glisse lentement le long de la vague."""

    def test_le_bateau_traverse_la_scene_en_28_secondes(self):
        self.assertIn("animation:dkglide 28s linear infinite", _rule(".dk-boat"))
        self.assertIn("@keyframes dkglide { from { left:-30px; } to { left:100%; } }", PAGE.read_text())


if __name__ == "__main__":
    unittest.main()
