"""#139 : le dashboard parle anglais. Les pages sont du JavaScript : on charge le script de la page dans `node` (présent
sur la CI), devant un document factice, et on lit le HTML qu'il peint ; sans `node`, ces tests sont sautés."""

import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.node_script import run_node

PAGE = Path(__file__).resolve().parent.parent / "runwright" / "dashboard" / "index.html"

FAKE_BROWSER = """
const elements = {};
const document = {documentElement:{dataset:{}}, activeElement:null, querySelector:() => null, querySelectorAll:() => [],
  getElementById:id => elements[id] ||= {innerHTML:'', textContent:'', title:'', value:'', dataset:{}, clientWidth:900, focus() {}}};
const matchMedia = () => ({matches:false});
const location = {hash:''};
const history = {replaceState:(_s, _t, url) => { location.hash = url; }};
const localStorage = {getItem:() => '', setItem() {}};
"""

# Une machine au repos : ni run, ni mission, ni projet.
EMPTY_OVERVIEW = {
    "projects": [], "agents": [], "live": [], "escalations": [], "workflows": [], "missions": [], "quota": None,
    "capacity": None, "dock": {"state": "sailing"}, "plugin_version": "1.0.0",
    "costs": {"usd": 0, "runs": 0, "priced": 0,
              "periods": {name: {"usd": 0, "piloting": 0} for name in ("today", "week", "month")}},
}


def _play(body: str, overview: dict | None = None, data: dict | None = None):
    """Ce que rend `body` (le corps d'une fonction), joué après le script de la page, sur cette vue d'ensemble."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    given = "const given = JSON.parse(require('fs').readFileSync(0, 'utf8')); OV = given.overview; DATA = given.data;"
    play = f"process.stdout.write(JSON.stringify((() => {{ {body} }})()));"
    done = run_node("\n".join([FAKE_BROWSER, script, given, play]),
                          input=json.dumps({"overview": overview or EMPTY_OVERVIEW, "data": data}),
                          capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def _words(html: str) -> str:
    """Le texte qu'on lit dans un HTML : sans ses balises, les blancs réduits."""
    return " ".join(re.sub(r"<[^>]*>", " ", html).split())


def _labels(html: str, tag: str) -> list[str]:
    """Le texte de chaque élément `tag`, dans l'ordre."""
    return [_words(inside) for inside in re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", html, re.S)]


def _workflows_data(**counts) -> dict:
    """La réponse de `/api/runs` d'un périmètre sans run actif ni run qui passe les filtres."""
    facet = {status: 0 for status in ("", "running", "needs", "parked", "done", "failed")}
    return {"scope": {"project": "", "runs": 3}, "total": 0, "page": 1, "per_page": 10, "runs": [],
            "active": {"running": 0, "needs": 0, "families": []},
            "facets": {"status": facet, "family": [], "workflow": []}, **counts}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MenuHeadingsAndFiltersTest(unittest.TestCase):
    """C1 : le menu, les titres et les filtres."""

    def test_les_sections_du_menu(self):
        nav = _play("return menu(route()).nav;")
        self.assertEqual(["Overview", "Workflows", "Missions", "Shipyard", "Costs", "Clinic"], _labels(nav, "a"))

    def test_les_titres_des_pages_vue_d_ensemble_et_couts(self):
        costs = {"runs": {"totals": {"usd": 1, "tokens_in": 0, "tokens_out": 0, "cache_read": 0, "cache_write": 0,
                                     "responses": 0},
                          "coverage": {"runs": 0, "costed": 0, "unpriced_rows": 0}, "by_day": [{"day": "2026-12-07", "usd": 0}],
                          "by_workflow": [], "distribution": [], "by_role": [], "by_model": [], "shaping": [], "top": []},
                 "piloting": {"usd": 58.72}, "quota": None}
        overview, spent = _play("return [overviewPage(), costsPage(route())];", data=costs)
        self.assertEqual(["Overview"], _labels(overview, "h1"))
        self.assertEqual(["Costs"], _labels(spent, "h1"))
        self.assertIn("incl. steering $58.72", _words(spent))

    def test_la_sidebar_nomme_tous_les_projets(self):
        projects = _play("paintSide(); return elements['all-projects'].innerHTML;")
        self.assertIn("All projects", _words(projects))

    def test_le_filtre_de_statut_et_le_bouton_de_remise_a_zero(self):
        page = _play("return workflowsPage();", data=_workflows_data())
        chips = re.search(r'<div class="stseg".*?</div>', page, re.S).group()
        self.assertEqual(["All 0", "Running 0", "Needs a decision 0", "Parked 0", "Done 0", "Failed 0"],
                         _labels(chips, "button"))
        self.assertIn("Reset filters", _labels(page, "button"))

    def test_les_mots_des_statuts(self):
        statuses = ["running", "waiting", "escalated", "done", "failed", "parked"]
        pills = _play(f"return {json.dumps(statuses)}.map(status => pill(status));")
        self.assertEqual(["Running", "Running", "Needs a decision", "Done", "Failed", "Parked"],
                         [_words(pill) for pill in pills])


def _mission(**values) -> dict:
    """Une mission telle que `/api/overview` la rend, sans programme."""
    return {"id": "v1", "milestone": "v1", "project": "shop", "captain": "captain:shop:v1", "status": "active",
            "objective": None, "orders": {}, "started_at": "2026-12-05T16:00:00+00:00", "runs": [], "programme": [],
            "phases": {"shaping": [], "building": []}, "progress": {"done": 0, "total": 0}, "budget_usd": None,
            "spent_usd": None, "report": None, "decided_alone": [], **values}


def _ago(seconds: int) -> str:
    return _play(f"return ago(new Date(Date.now() - {seconds} * 1000).toISOString());")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RelativeDatesAndDurationsTest(unittest.TestCase):
    """C3 : les dates relatives et les durées."""

    def test_au_dela_d_une_minute_les_secondes_tombent(self):
        self.assertEqual("5 min ago", _ago(5 * 60 + 53))
        self.assertEqual("3 min ago", _ago(3 * 60))

    def test_sous_la_minute(self):
        self.assertEqual("just now", _ago(30))

    def test_en_heures_puis_en_jours(self):
        self.assertEqual("46 h ago", _ago(46 * 3600 + 12 * 60))
        self.assertEqual("3 d ago", _ago(3 * 86400))

    def test_une_longue_duree_compte_en_jours(self):
        self.assertEqual("3 d", _play("return dur(3 * 86400);"))

    def test_une_mission_dit_depuis_quand_elle_a_demarre(self):
        card = _play("return missionCard(OV.missions[0]);", {**EMPTY_OVERVIEW, "missions": [_mission()]})
        self.assertIn('started <time class="tick"', card)

    def test_le_quota_repart_un_jour_de_semaine_anglais_sur_24_heures(self):
        quota = {"captured_at": "2026-12-07T10:00:00+00:00", "stale": False,
                 "windows": {"seven_day": {"used_percent": 42, "resets_at": "2026-12-07T22:48:00+00:00"}}}
        gauge = _play("return quotaGauge(given.data);", data=quota)
        self.assertIn("resets Mon 22:48", _words(gauge))
        self.assertIn('title="7-day window: 42% used, resets Mon 22:48"', gauge)


def _workflow_card(runs: int, live: int = 0, escalated: int = 0) -> str:
    workflow = {"name": "build", "family": "building", "runs": runs, "live": live, "escalated": escalated, "last_at": None}
    return _words(_play("return overviewPage();", {**EMPTY_OVERVIEW, "workflows": [workflow]}))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NumbersAndDatesTest(unittest.TestCase):
    """C4 : les nombres et les dates."""

    def test_un_cout_et_des_tokens_a_l_anglaise(self):
        line = {"node": "code", "role": "developer", "model": "m", "responses": 1500, "tokens_in": 1234,
                "tokens_out": 0, "cache_read": 0, "cache_write": 0, "usd": 6.4}
        tab = _play("return costTab(given.data);", data={"costs": [line], "run": {"cost_usd": 1234.5}})
        cells = _labels(tab, "td")
        for shown in ("$6.40", "1,234", "1,500", "$1,234.50"):
            self.assertIn(shown, cells)

    def test_les_tokens_sont_exacts_sous_dix_mille_puis_abreges(self):
        expected = {0: "0", 1234: "1,234", 9999: "9,999", 10000: "10 k", 12345: "12 k", 845000: "845 k",
                    999499: "999 k", 999500: "1.0 M", 1234567: "1.2 M", 1096991873: "1,097.0 M"}
        shown = _play(f"return {json.dumps(list(expected))}.map(tok);")
        self.assertEqual(list(expected.values()), shown)

    def test_le_depart_d_un_run(self):
        self.assertEqual("7 Dec, 14:05", _play("return stamp('2026-12-07T14:05:00+00:00');"))

    def test_un_run_deux_runs(self):
        self.assertTrue(_workflow_card(1).endswith("build building 1 run"), _workflow_card(1))
        card = _workflow_card(2, live=1, escalated=1)
        self.assertTrue(card.endswith("build building 2 runs · 1 live · 1 needs a decision"), card)
        self.assertNotIn("run(s)", PAGE.read_text())

    def test_les_grands_comptes_ont_leur_separateur_de_milliers(self):
        self.assertEqual("1,500 of 2,000 priced", _play("return known(2000, 1500);"))
        self.assertIn("1–10 of 1,234", _words(_play("return pagerOf('wf', 0, 1234);")))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class EmptyStatesTooltipsAndButtonsTest(unittest.TestCase):
    """C2 : les états vides, les infobulles et les boutons."""

    def test_une_base_vide(self):
        overview, missions = _play("return [overviewPage(), missionList()];")
        self.assertIn("No run in the database.", _words(overview))
        self.assertIn("No mission.", _words(missions))

    def test_un_perimetre_ou_rien_ne_tourne_et_des_filtres_qui_ne_trouvent_rien(self):
        page = _words(_play("return workflowsPage();", data=_workflows_data()))
        self.assertIn("Nothing is running in this scope.", page)
        self.assertIn("No run matches the filters. Clear filters", page)

    def test_aucun_projet_inscrit(self):
        capacity = {"machine": {"building": 4, "shaping": 4}, "projects": {}, "used": {}, "findings": []}
        page = _play("return capacityPage();", {**EMPTY_OVERVIEW, "capacity": capacity})
        self.assertIn("No project registered.", _words(page))

    def test_les_infobulles_du_theme_et_d_une_issue(self):
        theme, link = _play("return [elements.theme.title, issueLink({issue:7, project:'acme/shop'})];")
        self.assertEqual("Theme: auto (click to change)", theme)
        self.assertIn('title="Open the issue on GitHub"', link)


class NoFrenchLeftTest(unittest.TestCase):
    """C2 : la page servie ne porte plus un mot de français à l'écran."""

    def test_la_page_servie_ne_contient_aucun_des_mots_du_critere(self):
        page = PAGE.read_text()
        for word in ("Aucun", "Vue", "il y a", "Coûts", "terminé"):
            self.assertNotIn(word, page)

    def test_hors_des_commentaires_la_page_n_a_plus_d_accent(self):
        code = re.sub(r"/\*.*?\*/|<!--.*?-->|(?<![:\\])// [^\n]*$", "", PAGE.read_text(), flags=re.S | re.M)
        french = [line.strip()[:120] for line in code.splitlines() if re.search("[àâçéèêëîïôöûùüœÀÂÇÉÈÊÎÔÛ«»]", line)]
        self.assertEqual([], french)

    def test_la_page_se_declare_en_anglais(self):
        self.assertIn('<html lang="en">', PAGE.read_text())


if __name__ == "__main__":
    unittest.main()
