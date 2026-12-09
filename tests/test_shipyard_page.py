"""#161 : la page du Shipyard (onglet Workflows). Elle se joue dans `node`, comme les autres pages ; sans lui, ces tests
sont sautés."""

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from runwright import cli, commands, shipyard
from tests.test_dashboard_english import EMPTY_OVERVIEW, FAKE_BROWSER, PAGE, _labels, _play, _words

PLUGIN = ["build", "frame", "heal", "qualify", "quick", "shape", "strict-quick"]
DESCRIPTIONS = {"build": "Plan, code, prove and review an issue.", "shape": "Frame a request into issues."}


def _row(name, layer, family="building", input="issue", **more):
    return {"name": name, "layer": layer, "family": family, "input": input, "description": DESCRIPTIONS.get(name, ""),
            "valid": True, "error": None, "line": None, "overrides": [], "overridden_by": None, **more}


def _flownest() -> dict:
    """Le projet `bdridi/flownest` : les 7 workflows du plugin, `review-only` de la machine, `build` du projet."""
    plugin = [_row(name, "plugin", "shaping" if name in ("shape", "frame") else "building",
                   "request" if name == "shape" else "issue or request" if name == "quick" else "issue",
                   **({"overridden_by": "project"} if name == "build" else {})) for name in PLUGIN]
    plugin[4]["input"] = "issue_or_request"
    return {"project": "bdridi/flownest", "project_layer": True,
            "workflows": plugin + [_row("review-only", "machine"), _row("build", "project", overrides=["plugin"])]}


def _list(found: dict, project: str = "all") -> str:
    return _play(f"project = {json.dumps(project)}; return shipyardPage();", {**EMPTY_OVERVIEW, "aliases": {}}, found)


def _sections(html: str) -> dict:
    return {_words(title): body for title, body in
            re.findall(r'<section class="card sy-group"><h3>(.*?)</h3>(.*?)</section>', html, re.S)}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardListTest(unittest.TestCase):
    def test_c1_les_sections_par_couche_avec_leur_compte(self):
        sections = _sections(_list(_flownest(), "bdridi/flownest"))
        self.assertEqual(["Plugin 7", "Machine 1", "Project flownest 1"], list(sections))

    def test_c1_une_ligne_dit_le_nom_la_famille_l_entree_et_la_description(self):
        plugin = _sections(_list(_flownest(), "bdridi/flownest"))["Plugin 7"]
        rows = {_words(row).split()[0]: _words(row) for row in re.findall(r'<a class="sy-row.*?</a>', plugin, re.S)}
        self.assertIn("build building input: issue Plan, code, prove and review an issue.", rows["build"])
        self.assertIn("shape shaping input: request Frame a request into issues.", rows["shape"])
        self.assertIn("input: issue or request", rows["quick"])
        self.assertIn('class="wfb"', plugin)

    def test_c1_le_build_du_plugin_est_grise_et_celui_du_projet_remplace_le_plugin(self):
        sections = _sections(_list(_flownest(), "bdridi/flownest"))
        under = re.search(r'<a class="sy-row under".*?</a>', sections["Plugin 7"], re.S).group()
        self.assertIn("overridden by project", _words(under))
        self.assertEqual(1, sections["Plugin 7"].count("sy-row under"))
        self.assertIn("overrides plugin", _words(sections["Project flownest 1"]))
        self.assertNotIn("sy-row under", sections["Project flownest 1"])

    def test_c1_sous_tous_les_projets_la_couche_projet_est_remplacee_par_une_note(self):
        found = {**_flownest(), "project": None, "project_layer": False,
                 "workflows": [w for w in _flownest()["workflows"] if w["layer"] != "project"]}
        html = _list(found)
        self.assertEqual(["Plugin 7", "Machine 1"], list(_sections(html)))
        self.assertIn("Choose a project to see its own workflows.", _words(html))

    def test_c1_un_workflow_dont_la_famille_est_inconnue_n_a_pas_de_pastille(self):
        found = {"project": None, "project_layer": False, "workflows": [_row("odd", "machine", family=None, input=None)]}
        machine = _sections(_list(found))["Machine 1"]
        self.assertNotIn('class="wfb"', machine)

    def test_c1_le_shipyard_n_est_lu_qu_au_changement_de_route_ou_de_projet(self):
        keys = _play("const keys = []; location.hash = '#/shipyard/workflows'; keys.push(shipyardKey());"
                     "project = 'bdridi/flownest'; keys.push(shipyardKey());"
                     "location.hash = '#/shipyard/workflows/plugin/build'; keys.push(shipyardKey()); return keys;")
        self.assertEqual(["shipyard/workflows//@all", "shipyard/workflows//@bdridi/flownest",
                          "shipyard/workflows/plugin/build@bdridi/flownest"], keys)

    def test_c1_une_route_shipyard_se_lit_et_se_decode(self):
        route = _play("location.hash = '#/shipyard/workflows/machine/review%20only'; return [route().page, shipyardRoute()];")
        self.assertEqual(["shipyard", {"view": "workflows", "layer": "machine", "name": "review only"}], route)
        self.assertEqual("#/shipyard/workflows", _play("return sectionHref('shipyard');"))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardValidityTest(unittest.TestCase):
    def _flownest_with_broken_review(self):
        message = "line 41: node 'review': unknown target node 'ship'"
        found = _flownest()
        found["workflows"][-1].update(valid=False, error=message, line=41)
        return _sections(_list(found, "bdridi/flownest")), message

    def test_c2_un_workflow_invalide_porte_un_badge_avec_icone_et_mot_et_la_raison_avec_sa_ligne(self):
        sections, message = self._flownest_with_broken_review()
        project = sections["Project flownest 1"]
        self.assertIn('<span class="sy-v bad"><i class="fa-solid fa-triangle-exclamation"></i>invalid</span>', project)
        self.assertIn(f'<span class="err">{message}</span>', project)

    def test_c2_chaque_ligne_valide_dit_valid_sans_erreur(self):
        sections, _ = self._flownest_with_broken_review()
        for layer in ("Plugin 7", "Machine 1"):
            self.assertEqual(len(re.findall(r'<a class="sy-row', sections[layer])), sections[layer].count(">valid<"))
            self.assertNotIn("invalid", sections[layer])
            self.assertNotIn('class="err"', sections[layer])

    def test_c2_une_erreur_sans_ligne_est_dite_telle_quelle(self):
        found = {"project": None, "project_layer": False, "workflows": [
            _row("odd", "machine", valid=False, error="missing key 'input'", line=0)]}
        self.assertIn('<span class="err">missing key \'input\'</span>',
                      _sections(_list(found))["Machine 1"])


def _open(found: dict, project: str = "all") -> str:
    hash_ = f"#/shipyard/workflows/{found.get('layer', 'plugin')}/{found.get('name', 'build')}"
    return _play(f"project = {json.dumps(project)}; location.hash = {json.dumps(hash_)}; DATA = given.data; return shipyardPage();",
                 {**EMPTY_OVERVIEW, "aliases": {}}, found)


def _build() -> dict:
    """Le workflow `build` du plugin, comme le sert le fournisseur (son YAML et son dessin)."""
    return shipyard.workflow(None, "plugin", "build")


def _boxes(html: str) -> dict:
    pattern = r'<div class="gn bp([^"]*)" style="[^"]*left:([\d.]+)px;top:([\d.]+)px;.*?<b>([^<]*)</b>'
    return {name: {"kind": kind.strip(), "x": float(x), "y": float(y)} for kind, x, y, name in re.findall(pattern, html, re.S)}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardWorkflowTest(unittest.TestCase):
    def test_c3_le_nominal_tient_sur_une_ligne_de_home_worktree_a_done_dans_l_ordre(self):
        boxes = _boxes(_open(_build()))
        nominal = [n for n in ("home_worktree", "plan", "plan_gate", "worktree", "code", "proof", "publish", "review", "wait_ci",
                               "merge", "done") if n in boxes]
        self.assertEqual("home_worktree", nominal[0])
        self.assertEqual("done", nominal[-1])
        self.assertEqual({boxes["home_worktree"]["y"]}, {boxes[n]["y"] for n in nominal})
        self.assertEqual(sorted(boxes[n]["x"] for n in nominal), [boxes[n]["x"] for n in nominal])

    def test_c3_les_retours_sont_en_pointilles_avec_leur_max_et_les_fins_sont_dessous(self):
        html = _open(_build())
        boxes = _boxes(html)
        self.assertIn("escalate", boxes)
        self.assertEqual(html.count("stroke-dasharray:6 4"), html.count('class="gl bk"'))  # chaque retour : une arche et sa pastille
        self.assertGreaterEqual(html.count("back ≤2</span>"), 2)
        for end in [name for name in ("escalate", "park") if name in boxes]:
            self.assertGreater(boxes[end]["y"], boxes["done"]["y"])
        self.assertIn("title=\"rejected → code, at most 2 times\"", html)
        self.assertIn("title=\"red → code, at most 2 times\"", html)

    def test_c3_chaque_noeud_est_au_repos_et_le_dessin_de_la_page_de_run_ne_bouge_pas(self):
        html = _open(_build())
        self.assertEqual(html.count('<div class="gn '), html.count('<div class="gn bp'))
        self.assertNotIn('class="gn now', html)

    def test_c3_le_yaml_est_numerote_et_garde_ses_commentaires(self):
        found = _build()
        html = _open(found)
        lines = re.findall(r'<div class="yl"><i>(\d+)</i>', html)
        self.assertEqual([str(i) for i in range(1, len(found["text"].rstrip("\n").split("\n")) + 1)], lines)
        self.assertIn("<em>#", html)

    def test_c3_un_workflow_invalide_marque_sa_ligne_et_n_a_pas_de_graphe(self):
        found = {**_build(), "valid": False, "flow": None, "line": 3, "error": "line 3: node 'review': unknown target node 'ship'"}
        html = _open(found)
        self.assertEqual(1, html.count('<div class="yl bad"><i>3</i>'))
        self.assertIn("No graph: the workflow does not load", _words(html))
        self.assertNotIn('class="gn', html)
        self.assertIn("line 3: node 'review': unknown target node 'ship'", _words(html))

    def test_c3_une_erreur_sans_ligne_ne_marque_aucune_ligne(self):
        html = _open({**_build(), "valid": False, "flow": None, "line": 0, "error": "missing key 'input'"})
        self.assertNotIn('yl bad', html)
        self.assertIn("No graph", html)

    def test_c3_l_adresse_ouvre_le_workflow_et_le_shipyard_le_demande_au_serveur(self):
        route = _play("location.hash = '#/shipyard/workflows/plugin/build'; return shipyardRoute();")
        self.assertEqual({"view": "workflows", "layer": "plugin", "name": "build"}, route)
        asked = _play("location.hash = '#/shipyard/workflows/machine/review-only'; project = 'bdridi/flownest';"
                      "const one = shipyardUrl(); location.hash = '#/shipyard/workflows'; project = 'all'; return [one, shipyardUrl()];")
        self.assertEqual(["/api/shipyard/workflow?project=bdridi%2Fflownest&layer=machine&name=review-only",
                          "/api/shipyard/workflows?project="], asked)

    def test_c3_un_workflow_introuvable_le_dit(self):
        self.assertIn("not found any more", _open({"error": "not found"}))


def _play_async(body: str):
    """Comme `_play`, pour un corps qui attend (`loadRoute`) : `fetch` note chaque adresse demandée et rend `{}`."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    fetching = "const urls = []; globalThis.fetch = async url => (urls.push(url), {json: async () => ({workflows: []})});"
    play = f"(async () => {{ {body} process.stdout.write(JSON.stringify(urls)); }})();"
    done = subprocess.run(["node", "-e", "\n".join([FAKE_BROWSER, script, fetching, "OV = " + json.dumps(EMPTY_OVERVIEW) + ";", play])],
                          capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardPollTest(unittest.TestCase):
    def test_c3_une_relecture_de_la_vue_d_ensemble_ne_relit_pas_le_shipyard_mais_un_autre_projet_oui(self):
        urls = _play_async("location.hash = '#/shipyard/workflows'; await loadRoute(); await loadRoute(); await loadRoute();"
                           "project = 'bdridi/flownest'; await loadRoute(); await loadRoute();")
        self.assertEqual(["/api/shipyard/workflows?project=", "/api/shipyard/workflows?project=bdridi%2Fflownest"], urls)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardPhoneTest(unittest.TestCase):
    def test_c4_un_projet_sans_workflow_a_lui_le_dit(self):
        found = {**_flownest(), "workflows": [w for w in _flownest()["workflows"] if w["layer"] != "project"]}
        project = _sections(_list(found, "bdridi/flownest"))["Project flownest 0"]
        self.assertEqual("No project workflow: the plugin's and the machine's apply", _words(project))

    def test_c4_sur_un_telephone_la_liste_tient_sur_une_colonne(self):
        phone = PAGE.read_text().split("@media (max-width:900px) {\n    .sy-row")[1].split("\n  }")[0]
        self.assertIn("grid-template-columns:minmax(0, 1fr)", phone.split("}")[0])
        self.assertIn("min-height:44px", phone)

    def test_c4_le_workflow_ouvert_montre_le_graphe_avant_le_yaml_et_le_graphe_defile_de_cote(self):
        html = _open(_build())
        self.assertLess(html.index("<h3>Graph</h3>"), html.index("<h3>YAML"))
        self.assertLess(html.index('class="gwrap"'), html.index('class="ycode"'))
        self.assertRegex(PAGE.read_text(), r"\.gwrap \{ overflow-x:auto;")



def _capacity_overview() -> dict:
    """flownest au plugin (2 couloirs), antimurphy à 3 couloirs par son projet, la machine à 10 (plugin)."""
    row = lambda lanes, layer, mission=None: {"mission": mission, "building": {"lanes": lanes, "layer": layer},
                                              "shaping": {"lanes": 2, "layer": "plugin"}}
    capacity = {"machine": {"building": 10, "shaping": 10}, "machine_layer": {"building": "plugin", "shaping": "plugin"},
                "projects": {"bdridi/antimurphy": row(3, "project"), "bdridi/flownest": row(2, "plugin"),
                             "bdridi/mission": row(4, "mission", "m1")},
                "findings": [], "used": {"bdridi/antimurphy": {"building": 1}, "bdridi/flownest": {"building": 0}}}
    return {**EMPTY_OVERVIEW, "aliases": {}, "capacity": capacity}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardCapacityTest(unittest.TestCase):
    """#162 : la capacité est un onglet du Shipyard, en lecture seule, et dit la couche de chaque valeur."""

    @classmethod
    def setUpClass(cls):
        cls.page = _play("location.hash = '#/shipyard/capacity'; return [shipyardPage(), menu(route()).sub];",
                         _capacity_overview())

    def test_c1_le_shipyard_a_l_onglet_capacity_et_le_dit_ouvert(self):
        sub = self.page[1]
        self.assertEqual(["Workflows", "Building blocks", "Commands", "Capacity"], _labels(sub, "a"))
        self.assertEqual(["false", "false", "false", "true"], re.findall(r'aria-selected="(\w+)"', sub))

    def test_c2_chaque_valeur_dit_sa_couche(self):
        cells = {_words(row).split()[0]: _words(row) for row in re.findall(r"<tr><td>.*?</tr>", self.page[0], re.S)}
        self.assertIn("1/3 project", cells["bdridi/antimurphy"])
        self.assertIn("0/2 plugin", cells["bdridi/flownest"])
        self.assertIn("4 mission", cells["bdridi/mission"])
        self.assertIn("1 / 10 on the machine · plugin", _words(self.page[0]))

    def test_c3_lecture_seule_avec_la_note_sous_le_tableau(self):
        html = self.page[0]
        self.assertNotRegex(html, r"<(input|button|select|textarea)")
        self.assertRegex(_words(html), r"Set in \.runwright/config\.toml or ~/\.runwright/config\.toml \.$")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardBlocksTest(unittest.TestCase):
    """#163 : l'onglet Building blocks rend ce que le fournisseur lit, sans rien écrire à la main dans la page."""

    @classmethod
    def setUpClass(cls):
        home = tempfile.TemporaryDirectory()  # la config de la machine de celui qui lance les tests n'entre pas ici
        cls.addClassCleanup(home.cleanup)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        cls.blocks = {**shipyard.blocks(None), "project_actions": [
            {"name": "reindex", "what": "A project action: runs its command in the worktree.", "command": "make reindex",
             "results": ["ok", "red"], "plays": "per repo or once", "layer": "project"}]}
        cls.page = _play("project = 'bdridi/flownest'; location.hash = '#/shipyard/blocks'; return [shipyardPage(), menu(route()).sub];",
                         {**EMPTY_OVERVIEW, "aliases": {"bdridi/flownest": "flownest"}}, cls.blocks)
        cls.all_projects = _play("project = 'all'; location.hash = '#/shipyard/blocks'; return shipyardPage();", {**EMPTY_OVERVIEW, "aliases": {}},
                                 shipyard.blocks(None))

    def _rows(self, html):
        return {_words(row).split()[0]: _words(row) for row in re.findall(r"<tr><td class=\"nm\">.*?</tr>", html, re.S)}

    def test_c1_l_onglet_est_ouvert_et_les_onze_actions_sont_listees(self):
        self.assertEqual(["Workflows", "Building blocks", "Commands", "Capacity"], _labels(self.page[1], "a"))
        self.assertEqual(["false", "true", "false", "false"], re.findall(r'aria-selected="(\w+)"', self.page[1]))
        rows = self._rows(self.page[0])
        for name in ("worktree", "proof", "push", "open_pull_request", "wait_ci", "merge", "publish_issues",
                     "comment_report", "mark_verdict", "mark_qualified", "cleanup"):
            self.assertIn(name, rows)
        self.assertIn("ok conflict base_modified", rows["merge"])

    def test_c1_l_action_du_projet_est_sous_project_avec_sa_commande_et_pas_pour_tous_les_projets(self):
        self.assertRegex(self.page[0], r"<td colspan=\"4\">Project flownest</td>")
        self.assertIn("reindex A project action: runs its command in the worktree. make reindex", self._rows(self.page[0])["reindex"])
        self.assertNotIn("Project flownest", self.all_projects)
        self.assertNotIn("reindex", self.all_projects)

    def test_c2_les_roles_disent_skill_modele_resultats_et_couche(self):
        self.assertIn("reviewer reviewer · sonnet approved rejected escalate plugin", self._rows(self.page[0])["reviewer"])

    def test_c3_gates_parallel_et_fins(self):
        rows = self._rows(self.page[0])
        self.assertIn("approve revise", rows["gate"])
        for name in ("parallel", "done", "escalate", "park"):
            self.assertIn(name, rows)

    def test_lecture_seule(self):
        self.assertNotRegex(self.page[0], r"<(input|button|select|textarea)")


def _play_clicks(body: str):
    """Comme `_play`, pour un corps `async` : le navigateur est faux, le presse-papiers et les minuteries aussi."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    play = f"(async () => {{ const out = await (async () => {{ {body} }})(); process.stdout.write(JSON.stringify(out)); }})();"
    done = subprocess.run(["node", "-e", "\n".join([FAKE_BROWSER, script, play])], capture_output=True, text=True, timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardCommandsTest(unittest.TestCase):
    """#164 : l'onglet Commands rend ce que lisent les skills et la CLI ; il copie, il ne lance rien."""

    @classmethod
    def setUpClass(cls):
        cls.found = commands.view(cli._parser())
        cls.page = _play("location.hash = '#/shipyard/commands'; return [shipyardPage(), menu(route()).sub];",
                         {**EMPTY_OVERVIEW, "aliases": {}}, cls.found)

    def _group(self, title):
        return re.search(rf"<h3>{title} .*?</section>", self.page[0], re.S).group(0)

    def test_c1_l_onglet_est_ouvert_et_les_slash_commands_sont_listees_avec_exemples(self):
        self.assertEqual(["Workflows", "Building blocks", "Commands", "Capacity"], _labels(self.page[1], "a"))
        self.assertEqual(["false", "false", "true", "false"], re.findall(r'aria-selected="(\w+)"', self.page[1]))
        slash = html.unescape(_words(self._group("Slash commands")))
        for line in ('/runwright:launch <workflow> #<issue> | "<request>" [full|review|supervised]', "/runwright:shape",
                     "/runwright:setup", "/runwright:upgrade", "/runwright:init-project", "/runwright:launch quick #42"):
            self.assertIn(line, slash)
        self.assertNotIn("/runwright:product", slash)

    def test_c2_le_terminal_liste_les_commandes_du_director_avec_exemples(self):
        terminal = html.unescape(_words(self._group("Terminal")))
        self.assertIn("runwright resume build-212-913a --instruction", terminal)
        self.assertIn("runwright config --effective --project flownest --issue 12", terminal)
        self.assertEqual(len(self.found["terminal"]), len(re.findall(r'class="sy-cmd"', self._group("Terminal"))))
        self.assertNotIn("runwright report", terminal)

    def test_c3_chaque_exemple_a_un_bouton_copy_et_la_page_ne_lance_rien(self):
        examples = sum(len(c["examples"]) for c in self.found["slash"] + self.found["terminal"])
        self.assertEqual(examples, self.page[0].count('data-copy="'))
        self.assertEqual(examples, len(re.findall(r"<button [^>]*>\s*<i [^>]*></i>Copy</button>", self.page[0])))
        self.assertEqual(examples, len(re.findall(r"<button", self.page[0])))
        self.assertNotRegex(self.page[0], r"<(input|select|textarea|form)")

    def test_c3_copy_met_la_ligne_au_presse_papiers_puis_redit_copy_apres_deux_secondes(self):
        out = _play_clicks("""
          let copied = null, later = null, delay = null;
          Object.defineProperty(globalThis, 'navigator', {value:{clipboard:{writeText: async text => { copied = text; }}}, configurable:true});
          globalThis.setTimeout = (fn, ms) => { later = fn; delay = ms; };
          const button = {dataset:{copy:'runwright doctor --project flownest'}, innerHTML:'Copy', classList:{add() {}, remove() {}}};
          await copyExample(button);
          const during = button.innerHTML; later();
          return {copied, during, after: button.innerHTML, delay};""")
        self.assertEqual("runwright doctor --project flownest", out["copied"])
        self.assertIn("Copied", out["during"])
        self.assertEqual(2000, out["delay"])
        self.assertIn("Copy", out["after"])
        self.assertNotIn("Copied", out["after"])

    def test_c3_quand_le_navigateur_refuse_le_presse_papiers_la_commande_est_selectionnee(self):
        out = _play_clicks("""
          let selected = null;
          Object.defineProperty(globalThis, 'navigator', {value:{clipboard:{writeText: async () => { throw new Error('denied'); }}}, configurable:true});
          const code = {};
          document.createRange = () => ({selectNodeContents: node => { selected = node; }});
          globalThis.getSelection = () => ({removeAllRanges() {}, addRange() {}});
          const button = {dataset:{copy:'x'}, innerHTML:'Copy', previousElementSibling: code, classList:{add() {}, remove() {}}};
          await copyExample(button);
          return {selectedCode: selected === code, label: button.innerHTML};""")
        self.assertEqual({"selectedCode": True, "label": "Copy"}, out)


if __name__ == "__main__":
    unittest.main()
