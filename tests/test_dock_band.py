"""#145 : le quai est un bandeau nautique bas, ses trois états se lisent à leurs mots et à leur dessin. La page se joue
dans `node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule
from tests.test_project_list import _drive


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


LIVE_RUNS = ("build-73-3ae2", "heal-21-9c0d")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DockingBandTest(unittest.TestCase):
    """C2 : on rentre au port."""

    def test_les_mots_comptent_les_runs_encore_en_mer_puis_les_nomment(self):
        self.assertEqual("Docking · 2 runs still at sea build-73-3ae2 , heal-21-9c0d",
                         _part(_band("docking", LIVE_RUNS), "dk-txt"))

    def test_chaque_run_est_un_lien(self):
        self.assertEqual(list(LIVE_RUNS),
                         re.findall(r'<a class="mono" href="#/run/([^"]+)">\1</a>', _band("docking", LIVE_RUNS)))

    def test_un_seul_run(self):
        self.assertIn("· 1 run still at sea", _part(_band("docking", LIVE_RUNS[:1]), "dk-txt"))

    def test_le_bateau_rejoint_un_phare(self):
        self.assertRegex(_band("docking", LIVE_RUNS),
                         r'<span class="dk-scene approach" aria-hidden="true"><span class="dk-wave"></span>'
                         r'<span class="dk-boat"><svg.*?</svg></span><span class="dk-lh"><svg')

    def test_en_mer_il_n_y_a_pas_de_phare(self):
        self.assertNotIn("dk-lh", _band("sailing"))


class AmberBandStyleTest(unittest.TestCase):
    """C2 : le bandeau est ambre et le bateau va jusqu'au phare."""

    def test_le_bandeau_est_ambre_la_mer_aussi(self):
        self.assertIn("background:var(--warn-bg); --sea-line:var(--q-dot)", _rule(".dockbar.docking"))

    def test_le_bateau_s_arrete_au_phare(self):
        self.assertIn("animation:dkapproach", _rule(".dk-scene.approach .dk-boat"))
        self.assertIn("85% { left:calc(100% - 62px); opacity:1; }", PAGE.read_text())


def _requests(command: str) -> list:
    """Les requêtes qu'envoie la page quand le director confirme cette commande du quai."""
    return _play("const sent = []; globalThis.confirm = () => true;"
                 "globalThis.fetch = (url, asked) => { sent.push([asked.method, url, JSON.parse(asked.body)]); return new Promise(() => {}); };"
                 f"dockCommand('{command}'); return sent;")


def _question(command: str) -> list:
    """Ce que la page demande au director après un clic sur ce bouton du bandeau."""
    return _drive("const asked = []; globalThis.confirm = text => { asked.push(text); return false; };"
                  f"await click('[data-dock]', {{dock:'{command}'}}); return asked;")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DockedBandTest(unittest.TestCase):
    """C3 : à quai."""

    def test_les_mots_disent_que_rien_ne_part(self):
        self.assertEqual("Docked · in harbour, no new runs", _part(_band("docked"), "dk-txt"))

    def test_une_ancre_sur_une_eau_calme_sans_bateau(self):
        band = _band("docked")
        self.assertRegex(band, r'<span class="dk-ic"><svg[^>]*data-drawing="anchor"')
        self.assertIn('<span class="dk-wave calm"></span>', band)
        self.assertNotIn("dk-boat", band)

    def test_le_seul_bouton_est_set_sail(self):
        self.assertEqual("Set sail", _part(_band("docked"), "dock-acts"))
        self.assertIn('data-dock="sail"', _band("docked"))

    def test_en_rentrant_au_port_on_peut_aussi_repartir(self):
        self.assertEqual("Set sail", _part(_band("docking"), "dock-acts"))

    def test_les_deux_boutons_appellent_les_memes_actions(self):
        self.assertEqual([["POST", "/api/dock", {"park_gated": False}]], _requests("dock"))
        self.assertEqual([["POST", "/api/sail", {}]], _requests("sail"))

    def test_un_clic_demande_confirmation_dans_les_mots_du_bouton(self):
        self.assertEqual(["Set sail: launches resume and the parked runs are relaunched. Continue?"], _question("sail"))
        self.assertEqual(["Dock the machine: nothing new starts, live runs finish. Continue?"], _question("dock"))


class CalmWaterStyleTest(unittest.TestCase):
    """C3 : à quai l'eau est calme."""

    def test_la_vague_calme_ne_bouge_pas(self):
        self.assertIn("animation:none", _rule(".dk-wave.calm"))


if __name__ == "__main__":
    unittest.main()
