"""#145: the dock is a low nautical banner, its three states are read by their words and their drawing. The page runs
in `node`, as for English (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words
from tests.test_project_cards import _rule
from tests.test_project_list import _drive


def _band(state: str, live: tuple[str, ...] = ()) -> str:
    """The HTML of the banner of a machine in this state, with these live runs."""
    runs = [{"id": run, "project": "shop", "status": "running"} for run in live]
    return _play("return dockBanner();", {**EMPTY_OVERVIEW, "dock": {"state": state}, "live": runs})


def _part(html: str, name: str) -> str:
    """The text read in the `dk-txt` or `dock-acts` part of the banner, up to the next part."""
    return _words(re.search(rf'<span class="{name}">(.*?)(?=<span class="(?:dk-chips|dk-scene|dock-acts)|$)', html, re.S).group(1))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SailingBandTest(unittest.TestCase):
    """C1: at sea."""

    def test_the_banner_says_what_the_machine_is_doing(self):
        self.assertEqual("Sailing · no run at sea", _part(_band("sailing"), "dk-txt"))

    def test_the_sea_carries_the_wave(self):
        self.assertIn('<span class="dk-scene fleet"><span class="dk-wave" aria-hidden="true"></span>', _band("sailing"))

    def test_the_dock_button_and_its_hint(self):
        self.assertEqual("park runs waiting on a gate Dock", _part(_band("sailing"), "dock-acts"))


LIVE_RUNS = ("build-73-3ae2", "heal-21-9c0d")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DockingBandTest(unittest.TestCase):
    """C2: heading back to port."""

    def test_the_words_count_the_runs_still_at_sea_then_name_them(self):
        self.assertEqual("Docking · 2 runs still at sea build-73-3ae2 , heal-21-9c0d",
                         _part(_band("docking", LIVE_RUNS), "dk-txt"))

    def test_each_run_is_a_link(self):
        self.assertEqual(list(LIVE_RUNS),
                         re.findall(r'<a class="mono" href="#/run/([^"]+)">\1</a>', _band("docking", LIVE_RUNS)))

    def test_a_single_run(self):
        self.assertIn("· 1 run still at sea", _part(_band("docking", LIVE_RUNS[:1]), "dk-txt"))

    def test_the_boat_joins_a_lighthouse(self):
        self.assertRegex(_band("docking", LIVE_RUNS),
                         r'<span class="dk-scene approach" aria-hidden="true"><span class="dk-wave"></span>'
                         r'<span class="dk-boat"><svg.*?</svg></span><span class="dk-lh"><svg')

    def test_at_sea_there_is_no_lighthouse(self):
        self.assertNotIn("dk-lh", _band("sailing"))


class AmberBandStyleTest(unittest.TestCase):
    """C2: the banner is amber and the boat goes up to the lighthouse."""

    def test_the_banner_is_amber_and_so_is_the_sea(self):
        self.assertIn("background:var(--warn-bg); --sea-line:var(--q-dot)", _rule(".dockbar.docking"))

    def test_the_boat_stops_at_the_lighthouse(self):
        self.assertIn("animation:dkapproach", _rule(".dk-scene.approach .dk-boat"))
        self.assertIn("85% { left:calc(100% - 62px); opacity:1; }", PAGE.read_text())


def _requests(command: str) -> list:
    """The requests the page sends when the director confirms this dock command."""
    return _play("const sent = []; globalThis.confirm = () => true;"
                 "globalThis.fetch = (url, asked) => { sent.push([asked.method, url, JSON.parse(asked.body)]); return new Promise(() => {}); };"
                 f"dockCommand('{command}'); return sent;")


def _question(command: str) -> list:
    """What the page asks the director after a click on this banner button."""
    return _drive("const asked = []; globalThis.confirm = text => { asked.push(text); return false; };"
                  f"await click('[data-dock]', {{dock:'{command}'}}); return asked;")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class DockedBandTest(unittest.TestCase):
    """C3: docked."""

    def test_the_words_say_nothing_leaves(self):
        self.assertEqual("Docked · in harbour, no new runs", _part(_band("docked"), "dk-txt"))

    def test_an_anchor_on_calm_water_without_a_boat(self):
        band = _band("docked")
        self.assertRegex(band, r'<span class="dk-ic"><svg[^>]*data-drawing="anchor"')
        self.assertIn('<span class="dk-wave calm"></span>', band)
        self.assertNotIn("dk-boat", band)

    def test_the_only_button_is_set_sail(self):
        self.assertEqual("Set sail", _part(_band("docked"), "dock-acts"))
        self.assertIn('data-dock="sail"', _band("docked"))

    def test_heading_back_to_port_one_can_also_leave_again(self):
        self.assertEqual("Set sail", _part(_band("docking"), "dock-acts"))

    def test_both_buttons_call_the_same_actions(self):
        self.assertEqual([["POST", "/api/dock", {"park_gated": False}]], _requests("dock"))
        self.assertEqual([["POST", "/api/sail", {}]], _requests("sail"))

    def test_a_click_asks_confirmation_in_the_words_of_the_button(self):
        self.assertEqual(["Set sail: launches resume and the parked runs are relaunched. Continue?"], _question("sail"))
        self.assertEqual(["Dock the machine: nothing new starts, live runs finish. Continue?"], _question("dock"))


class CalmWaterStyleTest(unittest.TestCase):
    """C3: docked, the water is calm."""

    def test_the_calm_wave_does_not_move(self):
        self.assertIn("animation:none", _rule(".dk-wave.calm"))


def _band_style() -> str:
    """The banner rules: from its comment to the header's."""
    page = PAGE.read_text()
    return page[page.index("/* the dock: a low nautical banner"):page.index("/* the header: the name")]


def _selectors(declaration: str, style: str) -> set[str]:
    """The selectors of the `style` rules where a declaration matches this pattern."""
    rules = re.findall(r"([^{}\n;]+)\{([^{}]*)\}", re.sub(r'url\("[^"]*"\)', "url()", style))
    return {one.strip() for selectors, body in rules if re.search(declaration, body) for one in selectors.split(",")}


def _reduced_motion_style() -> str:
    return _band_style().split("@media (prefers-reduced-motion: reduce) {")[1]


class ReducedMotionStyleTest(unittest.TestCase):
    """C4: with "reduce motion", nothing moves in the banner."""

    def test_everything_animated_stops(self):
        moving = _selectors(r"animation:(?!none)", _band_style())
        self.assertIn(".dk-scene.approach .dk-boat", moving)
        self.assertEqual(set(), moving - _selectors(r"animation:none", _reduced_motion_style()))

    def test_nothing_but_animations_moves_the_banner(self):
        self.assertNotIn("transition:", _band_style())

    def test_the_stopped_boat_stays_near_the_lighthouse(self):
        self.assertIn(".dk-scene.approach .dk-boat { left:calc(100% - 62px); }", _reduced_motion_style())


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NoColourAloneTest(unittest.TestCase):
    """C4: without colour, the three states keep different words and drawings."""

    def test_each_state_has_its_word(self):
        words = [re.search(r"<b>(.*?)</b>", _band(state)).group(1) for state in ("sailing", "docking", "docked")]
        self.assertEqual(["Sailing", "Docking", "Docked"], words)

    def test_each_state_has_its_drawing(self):
        drawings = [re.sub(r'<span class="(?:dk-txt|dock-acts)">.*?(?=<span class="dk-scene|$)', "", _band(state))
                    for state in ("sailing", "docking", "docked")]
        self.assertEqual(3, len(set(drawings)))


class PhoneDrawingStyleTest(unittest.TestCase):
    """C4: on a phone the sea goes away, but the lighthouse stays: at sea and heading back do not share a drawing."""

    def test_the_lighthouse_stays_when_heading_back(self):
        phone = _band_style().split("@media (max-width:900px) {")[1].split("@media")[0]
        self.assertIn(".dk-scene { display:none; }", phone)
        self.assertIn(".dk-scene.approach { display:block;", phone)
        self.assertIn(".approach .dk-wave, .approach .dk-boat { display:none; }", phone)


if __name__ == "__main__":
    unittest.main()
