"""#141 : la marque, le menu des sections et ses comptes. La page se joue dans `node`, comme pour l'anglais (#139)."""

import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, PAGE, _play, _words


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


SECTIONS = ["Overview", "Workflows", "Missions", "Shipyard", "Costs", "Clinic"]
ICONS = ["fa-compass", "fa-diagram-project", "fa-flag", "fa-ship", "fa-coins", "fa-stethoscope"]


def _entries(menu: str) -> list[str]:
    """Chaque lien d'un menu, dans l'ordre."""
    return re.findall(r"<a\b.*?</a>", menu, re.S)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SectionMenuTest(unittest.TestCase):
    """C2 : le menu des sections, en haut sur un écran large et en bas sur un téléphone."""

    def test_six_entrees_dans_l_ordre_chacune_avec_une_icone_et_son_nom(self):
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

    def test_sur_un_telephone_les_six_tiennent_sur_une_rangee_d_au_moins_44_px(self):
        page = PAGE.read_text()
        self.assertIn(".tabbar { display:grid; grid-template-columns:repeat(6, minmax(0, 1fr));", page)
        height = re.search(r"\.tabbar a \{[^}]*min-height:(\d+)px", page).group(1)
        self.assertGreaterEqual(int(height), 44)


def _busy(running: int = 5, needing: int = 2, missions: int = 1) -> dict:
    """La machine occupée : des runs qui tournent (dont un en attente), des runs à décider, des missions actives."""
    runs = [{"id": f"r{i}", "project": "shop", "status": "waiting" if i == 0 else "running"} for i in range(running)]
    escalated = [{"id": f"e{i}", "project": "shop", "status": "escalated"} for i in range(needing)]
    active = [{"id": f"m{i}", "project": "shop", "milestone": f"v{i}", "status": "active"} for i in range(missions)]
    done = {"id": "old", "project": "shop", "milestone": "v0", "status": "done"}
    return {**EMPTY_OVERVIEW, "projects": ["shop"], "live": runs + escalated,
            "escalations": [{"run": run["id"], "project": "shop"} for run in escalated], "missions": active + [done]}


def _counted(overview: dict) -> dict[str, tuple]:
    """Par entrée du menu du haut : son compte, la couleur du compte et ce que dit son survol."""
    found = {}
    for entry in _entries(_play("return menu(route()).nav;", overview)):
        count = re.search(r'<span class="cnt ?(\w*)">(\d+)</span>', entry)
        tip = re.search(r'title="([^"]*)"', entry)
        name = _words(entry).split()[0]
        found[name] = (count and count.group(2), count and count.group(1), tip and tip.group(1))
    return found


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OneMeaningPerCountTest(unittest.TestCase):
    """C3 : chaque compte n'a qu'un sens, et le survol le dit."""

    def test_la_machine_occupee(self):
        found = _counted(_busy())
        self.assertEqual(("2", "q", "2 runs need a decision"), found["Overview"])
        self.assertEqual(("5", "teal", "5 runs running"), found["Workflows"])
        self.assertEqual(("1", "", "1 active mission"), found["Missions"])
        self.assertEqual((None, None, None), found["Costs"])

    def test_au_singulier_et_au_pluriel(self):
        found = _counted(_busy(running=1, needing=1, missions=2))
        self.assertEqual("1 run needs a decision", found["Overview"][2])
        self.assertEqual("1 run running", found["Workflows"][2])
        self.assertEqual("2 active missions", found["Missions"][2])

    def test_a_zero_ni_compte_ni_survol(self):
        found = _counted(_busy(running=0, needing=0, missions=0))
        for name in ("Overview", "Workflows", "Missions"):
            self.assertEqual((None, None, None), found[name], name)

    def test_la_vue_d_ensemble_ne_compte_jamais_les_runs_qui_tournent(self):
        found = _counted(_busy(needing=0))
        self.assertEqual((None, None, None), found["Overview"])
        self.assertEqual("5", found["Workflows"][0])

    def test_la_barre_du_telephone_compte_pareil(self):
        tabs = _play("return menu(route()).tabs;", _busy())
        self.assertEqual(["2 Overview", "5 Workflows", "1 Missions", "Shipyard", "Costs", "Clinic"],
                         [_words(entry) for entry in _entries(tabs)])
        self.assertIn('title="2 runs need a decision"', _entries(tabs)[0])

    def test_le_compte_des_workflows_est_sarcelle(self):
        self.assertIn(".cnt.teal { background:#14b8a6;", PAGE.read_text())


OVERVIEW_ORDER = ["Needs a decision", "Health · agents", "Costs", "Live runs", "Ready, waiting to start", "Workflows"]


def _headings(page: str) -> list[str]:
    """Les titres de section de la vue d'ensemble, sans leur compte ni leur lien."""
    titles = re.findall(r"<section><h3>(.*?)</h3>", page, re.S)
    return [re.split(r"\s*<", title)[0] for title in titles]


def _escalation(run: str, issue: int, cause: str, holder: str) -> dict:
    return {"run": run, "project": "shop", "workflow": "build", "issue": issue, "node": "proof", "cause": cause,
            "holder": holder, "at": "2026-12-07T10:00:00+00:00"}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OverviewStartsWithDecisionsTest(unittest.TestCase):
    """C4 : la vue d'ensemble commence par ce qui attend une décision."""

    def test_les_runs_a_decider_sont_la_premiere_section_au_dessus_des_agents(self):
        escalations = [_escalation("e0", 136, "wait_ci.no_checks", "first-mate"),
                       _escalation("e1", 44, "gate.plan", "director")]
        page = _play("return overviewPage();", {**_busy(), "escalations": escalations})
        self.assertEqual(OVERVIEW_ORDER, _headings(page))
        first = _words(re.search(r"<section>.*?</section>", page, re.S).group())
        self.assertTrue(first.startswith("Needs a decision 2 "), first)
        for shown in ("wait_ci.no_checks with the first-mate", "build #136", "plan gate with you", "build #44", "shop"):
            self.assertIn(shown, first)

    def test_sur_une_machine_au_repos_la_section_le_dit_et_la_page_garde_son_ordre(self):
        page = _play("return overviewPage();", {**EMPTY_OVERVIEW, "dock": {"state": "docked"}})
        self.assertEqual(OVERVIEW_ORDER, _headings(page))
        first = _words(re.search(r"<section>.*?</section>", page, re.S).group())
        self.assertEqual("Needs a decision Nothing needs a decision.", first)


if __name__ == "__main__":
    unittest.main()
