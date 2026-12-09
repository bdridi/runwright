"""#165 : l'éditeur de workflows du Shipyard. La page se joue dans `node`, avec un navigateur et un serveur faux ; sans
`node`, ces tests sont sautés. Le verdict et les refus sont ceux du vrai fournisseur, passés tels quels à la page."""

import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import shipyard
from tests.node_script import run_node
from tests.test_dashboard_english import EMPTY_OVERVIEW, FAKE_BROWSER, PAGE, _words
from tests.test_shipyard_page import _flownest, _row

HINT = "a workflow name is lowercase letters, digits and hyphens (e.g. review-only)"
ALIASES = {**EMPTY_OVERVIEW, "aliases": {"bdridi/flownest": "flownest"}}

# Les éléments que la page touche, avec ce qu'il faut pour qu'elle les peigne ; `fetch` note chaque appel et répond
# par `given.respond[<route>]` (une file : la dernière réponse se répète).
PRELUDE = """
const given = JSON.parse(require('fs').readFileSync(0, 'utf8')); OV = given.overview;
for (const id of ['sy-name', 'sy-save', 'sy-banner', 'sy-validity', 'sy-graph', 'sy-file', 'sy-name-hint', 'sy-gutter'])
  document.getElementById(id);
Object.assign(document.getElementById('sy-mark'), {style:{}});
Object.assign(document.getElementById('sy-modal'), {remove() {}});
const area = Object.assign(document.getElementById('sy-text'), {scrollTop:0, clientHeight:440, listeners:{},
  addEventListener(type, fn) { this.listeners[type] = fn; }});
document.getElementById('sy-name').addEventListener = function (type, fn) { this.listener = fn; };
const calls = [], modals = [];
globalThis.fetch = async (url, init) => {
  const route = url.replace('/api/shipyard/', '').split('?')[0], queue = given.respond[route] || [{}];
  const reply = queue.length > 1 ? queue.shift() : queue[0];
  calls.push({route, url, body: init?.body ? JSON.parse(init.body) : null});
  return {ok: reply.status === undefined, json: async () => reply.body ?? reply};
};
openModal = html => modals.push(html);
const wait = ms => new Promise(done => setTimeout(done, ms));
"""


def _editor(body: str, respond: dict | None = None, overview: dict | None = None):
    """Joue `body` (async) après le script de la page ; rend `[résultat, appels de fetch, modales ouvertes]`."""
    page = PAGE.read_text()
    script = page[page.index("<script>") + len("<script>"):page.index("document.addEventListener('click'")]
    play = ("(async () => { const result = await (async () => { " + body + " })();"
            " process.stdout.write(JSON.stringify([result, calls, modals])); })();")
    done = run_node("\n".join([FAKE_BROWSER, script, PRELUDE, play]),
                    input=json.dumps({"overview": overview or ALIASES, "respond": respond or {}}),
                    capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def _plugin_build() -> dict:
    return shipyard.workflow(None, "plugin", "build")


def _list(*extra, project_layer=True) -> dict:
    found = _flownest()
    return {**found, "project_layer": project_layer, "workflows": found["workflows"] + list(extra)}


def _open_editor(hash_: str, list_=None, source=None, project="bdridi/flownest", then="return ED;"):
    respond = {"workflows": [list_ or _list()], "workflow": [source or {"error": "not found"}]}
    return _editor(f"project = {json.dumps(project)}; location.hash = {json.dumps(hash_)};"
                   "await loadEditor(shipyardRoute()); " + then, respond)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardWaysInTest(unittest.TestCase):
    """C1 : trois entrées vers l'éditeur."""

    def test_c1_new_workflow_est_dans_l_en_tete_de_la_liste(self):
        html, _, _ = _editor("project = 'bdridi/flownest'; location.hash = '#/shipyard/workflows'; DATA = given.respond.data;"
                             "return shipyardPage();", {"data": _list()})
        self.assertIn('href="#/shipyard/new"', html)
        self.assertIn("New workflow", _words(html))

    def test_c1_un_workflow_du_plugin_a_duplicate_et_pas_edit(self):
        html = self._open(_plugin_build())
        self.assertIn('href="#/shipyard/new?from=plugin/build"', html)
        self.assertNotIn("/shipyard/edit/", html)

    def test_c1_un_workflow_de_la_machine_ou_du_projet_a_les_deux(self):
        for layer in ("machine", "project"):
            found = {**_plugin_build(), "layer": layer, "name": "review-only"}
            html = self._open(found)
            self.assertIn(f'href="#/shipyard/edit/{layer}/review-only"', html)
            self.assertIn('href="#/shipyard/new?from=' + layer + '/review-only"', html)

    def _open(self, found):
        hash_ = f"#/shipyard/workflows/{found['layer']}/{found['name']}"
        return _editor(f"project = 'bdridi/flownest'; location.hash = {json.dumps(hash_)}; DATA = given.respond.data;"
                       "return shipyardPage();", {"data": found})[0]

    def test_c1_dupliquer_un_workflow_du_plugin_ouvre_son_yaml_sous_le_nom_copy(self):
        ed, _, _ = _open_editor("#/shipyard/new?from=plugin/build", source=_plugin_build())
        self.assertEqual(("new", "build-copy", "project"), (ed["mode"], ed["name"], ed["layer"]))
        self.assertTrue(ed["text"].startswith("name: build-copy\n"))
        self.assertEqual(_plugin_build()["text"].split("\n", 1)[1], ed["text"].split("\n", 1)[1])

    def test_c1_le_nom_copy_est_pris_dans_n_importe_quelle_couche(self):
        taken = _row("build-copy", "machine")
        ed, _, _ = _open_editor("#/shipyard/new?from=plugin/build", _list(taken), _plugin_build())
        self.assertEqual("build-copy-2", ed["name"])
        more = _row("build-copy-2", "plugin")
        ed, _, _ = _open_editor("#/shipyard/new?from=plugin/build", _list(taken, more), _plugin_build())
        self.assertEqual("build-copy-3", ed["name"])

    def test_c1_l_editeur_d_un_doublon_propose_la_machine_et_le_projet(self):
        html, _, _ = _open_editor("#/shipyard/new?from=plugin/build", source=_plugin_build(), then="return shipyardEditor();")
        self.assertIn("Duplicate of build", _words(html))
        self.assertEqual(["Machine", "Project flownest"], re.findall(r'data-sy-layer="\w+" aria-pressed="\w+" >([^<]+)<', html))
        self.assertNotIn("Project", _open_editor("#/shipyard/new", _list(project_layer=False), project="all",
                                                   then="return shipyardEditor();")[0].split("Save in")[1])

    def test_c1_new_workflow_ouvre_le_squelette_valide_sous_le_nom_new_workflow(self):
        ed, _, _ = _open_editor("#/shipyard/new")
        self.assertEqual(("new-workflow", "project"), (ed["name"], ed["layer"]))
        self.assertTrue(ed["text"].startswith("name: new-workflow\n"))
        for layer in ("machine", "project"):
            answer = shipyard.check({"project": None, "layer": layer, "text": ed["text"]})
            self.assertTrue(answer["valid"], answer["error"])
            self.assertEqual("new-workflow", answer["name"])

    def test_c1_edit_montre_le_nom_et_la_couche_sans_les_laisser_changer(self):
        source = {**_plugin_build(), "layer": "machine", "name": "review-only"}
        html, _, _ = _open_editor("#/shipyard/edit/machine/review-only", source=source, then="return shipyardEditor();")
        self.assertIn('id="sy-name" value="review-only" disabled', html)
        self.assertEqual(1, len(re.findall(r"data-sy-layer", html)))
        self.assertIn("disabled>Machine<", html)
        ed, _, _ = _open_editor("#/shipyard/edit/machine/review-only", source=source)
        self.assertEqual((source["digest"], "edit"), (ed["base"], ed["mode"]))

    def test_c1_un_workflow_du_plugin_n_a_pas_d_edition(self):
        html, calls, _ = _open_editor("#/shipyard/edit/plugin/build", then="return shipyardEditor();")
        self.assertIn("cannot be edited", html)
        self.assertEqual(["workflows"], [call["route"] for call in calls])

    def test_c1_un_nom_hors_regle_se_dit_et_bloque_enregistrer(self):
        flow = _plugin_build()["flow"]
        out, _, _ = _open_editor("#/shipyard/new", then=f"""
          ED.name = 'Build'; ED.check = {{valid:true, error:null, line:null, name:null, flow:{json.dumps(flow)}}};
          paintVerdict(); const bad = [elements['sy-name-hint'].textContent, elements['sy-save'].disabled];
          ED.name = 'build-2'; paintVerdict(); const good = [elements['sy-name-hint'].textContent, elements['sy-save'].disabled];
          ED.name = 'last'; const last = nameProblem(); return [bad, good, last];""")
        self.assertEqual([[HINT, True], ["", False], HINT], out)


def _broken(text: str) -> str:
    return text.replace("      rejected:\n        next: code\n", "      rejected:\n        next: coder\n")


def _copy_text() -> str:
    return _plugin_build()["text"].replace("name: build", "name: build-copy", 1)


def _verdict(text: str, layer="project") -> dict:
    return shipyard.check({"project": None, "layer": layer, "text": text})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardLiveCheckTest(unittest.TestCase):
    """C2 : le graphe et la validité, pendant la frappe ; le verdict est celui du serveur."""

    def _open(self, then):
        return _open_editor("#/shipyard/new?from=plugin/build", source=_plugin_build(), then=then)

    def test_c2_la_frappe_envoie_le_texte_apres_le_delai_et_une_seule_fois(self):
        valid = _verdict(_plugin_build()["text"])
        out, calls, _ = _editor("""
          project = 'bdridi/flownest'; location.hash = '#/shipyard/new?from=plugin/build';
          await loadEditor(shipyardRoute()); ED.shell = shipyardEditor(); mountEditor();
          calls.length = 0;
          for (const text of ['a', 'ab', 'abc']) { area.value = text; area.listeners.input(); }
          await wait(100); const early = calls.length; await wait(400);
          return [early, ED.dirty];""", {"workflows": [_list()], "workflow": [_plugin_build()], "check": [valid]})
        self.assertEqual([0, True], out)
        self.assertEqual([{"project": "bdridi/flownest", "layer": "project", "text": "abc"}],
                         [call["body"] for call in calls if call["route"] == "check"])

    def test_c2_une_reponse_plus_vieille_que_la_derniere_envoyee_est_jetee(self):
        valid = _verdict(_plugin_build()["text"])
        out, _, _ = self._open(f"""
          const old = {json.dumps({**valid, 'name': 'old'})}, fresh = {json.dumps({**valid, 'name': 'fresh'})};
          let release; const slow = new Promise(done => release = done);
          globalThis.fetch = (url, init) => JSON.parse(init.body).text === 'first'
            ? slow.then(() => ({{ok:true, json: async () => old}})) : Promise.resolve({{ok:true, json: async () => fresh}});
          ED.text = 'first'; const first = checkNow(); ED.text = 'second'; await checkNow();
          release(); await first; return ED.check.name;""")
        self.assertEqual("fresh", out)

    def test_c2_un_yaml_invalide_dit_son_erreur_sa_ligne_et_garde_le_dernier_graphe_grise(self):
        text = _copy_text()
        good, bad = _verdict(text), _verdict(_broken(text))
        self.assertEqual(f"line {bad['line']}: node 'review': unknown target node 'coder'", bad["error"])
        out, _, _ = self._open(f"""
          elements['sy-text'].value = {json.dumps(_broken(text))};
          ED.check = {json.dumps(good)}; ED.lastValid = ED.check.flow; paintVerdict(); const ok = _snapshot();
          ED.check = {json.dumps(bad)}; paintVerdict(); paintGutter();
          function _snapshot() {{ return [elements['sy-validity'].innerHTML, elements['sy-graph'].innerHTML]; }}
          return [ok, _snapshot(), elements['sy-gutter'].innerHTML, elements['sy-save'].disabled, elements['sy-mark'].hidden];""")
        (ok_validity, ok_graph), (bad_validity, bad_graph), gutter, disabled, mark_hidden = out
        self.assertIn(">valid<", ok_validity)
        self.assertIn("invalid", bad_validity)
        self.assertIn("node 'review': unknown target node 'coder'", bad_validity)
        self.assertIn("Last valid graph", bad_graph)
        self.assertIn('class="sy-stale"', bad_graph)
        self.assertNotIn("sy-stale", ok_graph)
        self.assertIn(f'<div class="bad">{bad["line"]}</div>', gutter)
        self.assertEqual((True, False), (disabled, mark_hidden))

    def test_c2_corrige_il_redit_valid_et_redessine_les_retours_en_pointilles(self):
        good = _verdict(_copy_text())
        out, _, _ = self._open(f"""
          ED.check = {json.dumps(good)}; paintVerdict(); return [elements['sy-validity'].innerHTML, elements['sy-graph'].innerHTML,
          elements['sy-save'].disabled];""")
        validity, graph, disabled = out
        self.assertIn(">valid<", validity)
        self.assertNotIn("invalid", validity)
        self.assertIn("stroke-dasharray:6 4", graph)
        self.assertIn('class="gl bk"', graph)
        self.assertFalse(disabled)

    def test_c2_un_nom_du_yaml_different_du_nom_choisi_se_dit_et_bloque_enregistrer(self):
        good = _verdict(_plugin_build()["text"])
        out, _, _ = self._open(f"""
          ED.check = {json.dumps(good)}; ED.name = 'build-copy'; paintVerdict();
          return [elements['sy-name-hint'].textContent, elements['sy-save'].disabled];""")
        self.assertEqual(["the YAML's name: is build, it must be build-copy", True], out)

    def test_c2_changer_de_couche_relance_le_verdict_avec_cette_couche(self):
        out, calls, _ = self._open("""
          calls.length = 0; const seg = {dataset:{syLayer:'machine'}, disabled:false, setAttribute() {}};
          shipyardClick(seg); await wait(50); return ED.layer;""")
        self.assertEqual("machine", out)
        self.assertEqual(["machine"], [call["body"]["layer"] for call in calls if call["route"] == "check"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardSaveTest(unittest.TestCase):
    """C3 : enregistrer, ce que la page dit d'avance, et ce qu'elle montre du refus."""

    def _copy(self, then, *extra, respond=None):
        return _open_editor("#/shipyard/new?from=plugin/build", _list(*extra), _plugin_build(), then=then) if respond is None \
            else _editor("project = 'bdridi/flownest'; location.hash = '#/shipyard/new?from=plugin/build';"
                         "await loadEditor(shipyardRoute()); " + then, respond)

    def _notes(self, layer, name, *rows, project="bdridi/flownest"):
        return _editor(f"project = {json.dumps(project)}; ED = {{mode:'new', layer:{json.dumps(layer)}, name:{json.dumps(name)},"
                       f" list:given.respond.list}}; return overrideNote();",
                       {"list": _list(*rows)})[0]

    def test_c3_les_trois_avertissements_d_ecrasement(self):
        self.assertEqual("overrides the plugin's build in flownest", self._notes("project", "build", _row("x", "machine")))
        self.assertEqual("overrides the machine's review-only in flownest",
                         self._notes("project", "review-only", _row("review-only", "machine")))
        self.assertEqual("overrides the plugin's build in every project that has no build of its own",
                         self._notes("machine", "build"))
        self.assertEqual("", self._notes("machine", "brand-new"))

    def test_c3_la_couche_la_plus_haute_en_dessous_l_emporte(self):
        rows = (_row("review-only", "plugin"), _row("review-only", "machine"))
        self.assertEqual("overrides the machine's review-only in flownest", self._notes("project", "review-only", *rows))

    def test_c3_ecraser_demande_confirmation_avant_toute_requete(self):
        out, calls, modals = self._copy("""
          ED.name = 'quick'; ED.layer = 'project'; await saveWorkflow(); const asked = calls.filter(c => c.route === 'save').length;
          return asked;""")
        self.assertEqual(0, out)
        self.assertEqual(1, len(modals))
        self.assertIn("overrides the plugin's quick in flownest", _words(modals[0]))
        self.assertIn('data-sy="save-override"', modals[0])
        self.assertIn("Nothing is committed", _words(modals[0]))

    def test_c3_un_nom_deja_pris_dans_la_couche_est_dit_sans_requete(self):
        out, calls, modals = self._copy("""
          ED.name = 'review-only'; ED.layer = 'machine'; await saveWorkflow();
          return [elements['sy-banner'].innerHTML, calls.filter(c => c.route === 'save').length];""",
                                        _row("review-only", "machine"))
        self.assertIn("a machine workflow named review-only already exists", out[0])
        self.assertEqual(0, out[1])
        self.assertEqual([], modals)

    def test_c3_un_enregistrement_envoie_le_corps_puis_va_au_workflow_enregistre(self):
        out, calls, _ = self._copy("""
          ED.name = 'build-copy'; await saveWorkflow(); return [location.hash, ED];""",
                                   respond={"workflows": [_list()], "workflow": [_plugin_build()], "save": [{"name": "build-copy"}]})
        self.assertEqual(["#/shipyard/workflows/project/build-copy", None], out)
        sent = next(call["body"] for call in calls if call["route"] == "save")
        self.assertEqual({"project": "bdridi/flownest", "layer": "project", "name": "build-copy", "mode": "new",
                          "base": None, "confirm": False}, {k: v for k, v in sent.items() if k != "text"})
        self.assertTrue(sent["text"].startswith("name: build-copy\n"))

    def test_c3_un_workflow_non_commite_porte_la_marque_dans_la_liste_et_la_fiche(self):
        found = _list()
        found["workflows"][-1]["uncommitted"] = True
        html, _, _ = _editor("project = 'bdridi/flownest'; location.hash = '#/shipyard/workflows'; DATA = given.respond.data;"
                             "return shipyardPage();", {"data": found})
        rows = re.findall(r'<a class="sy-row.*?</a>', html, re.S)
        marked = [_words(row).split()[0] for row in rows if "uncommitted: commit it to share it" in row]
        self.assertEqual(["build"], marked)
        self.assertIn("fa-code-commit", html)
        open_ = {**_plugin_build(), "layer": "project", "uncommitted": True}
        page, _, _ = _editor("project = 'bdridi/flownest'; location.hash = '#/shipyard/workflows/project/build';"
                             "DATA = given.respond.data; return shipyardPage();", {"data": open_})
        self.assertIn("uncommitted: commit it to share it", _words(page))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ShipyardRefusalsTest(unittest.TestCase):
    """C4 : les refus du serveur, la sortie de l'éditeur, le téléphone."""

    RUNS = [{"id": "run-1", "project": "bdridi/flownest", "issue": 7, "status": "running"},
            {"id": "run-2", "project": "bdridi/flownest", "issue": 9, "status": "parked"}]
    MESSAGE = "2 live runs use review-only: they take the new version when they resume"

    def _edit(self, then, save):
        source = {**_plugin_build(), "layer": "machine", "name": "review-only"}
        return _editor("project = 'bdridi/flownest'; location.hash = '#/shipyard/edit/machine/review-only';"
                       "await loadEditor(shipyardRoute()); " + then,
                       {"workflows": [_list(_row("review-only", "machine"))], "workflow": [source], "save": save})

    def test_c4_des_runs_vivants_ouvrent_la_confirmation_avec_leurs_liens_et_renvoient_confirm(self):
        out, calls, modals = self._edit("""
          ED.text += '# edit\\n'; await saveWorkflow(); const first = location.hash; await saveWorkflow(true, true);
          return [first, location.hash];""", [{"status": 409, "body": {"error": self.MESSAGE, "runs": self.RUNS}}, {"name": "review-only"}])
        self.assertEqual(["#/shipyard/edit/machine/review-only", "#/shipyard/workflows/machine/review-only"], out)
        self.assertIn(self.MESSAGE, _words(modals[0]))
        self.assertEqual(['#/run/run-1', '#/run/run-2'], re.findall(r'href="(#/run/[^"]+)"', modals[0]))
        self.assertIn("run-1 · bdridi/flownest#7", _words(modals[0]))
        self.assertIn('data-sy="save-live"', modals[0])
        sent = [call["body"] for call in calls if call["route"] == "save"]
        self.assertEqual([False, True], [body["confirm"] for body in sent])
        self.assertEqual(["edit", "edit"], [body["mode"] for body in sent])
        self.assertTrue(all(body["base"] == _plugin_build()["digest"] for body in sent))

    def test_c4_un_fichier_change_sur_le_disque_se_dit_et_l_editeur_garde_le_texte(self):
        message = "review-only changed on disk since you opened it: reload it"
        out, _, modals = self._edit("""
          ED.text += '# mine\\n'; const mine = ED.text; await saveWorkflow();
          return [elements['sy-banner'].innerHTML, ED.text === mine, ED.dirty, location.hash];""",
                                    [{"status": 409, "body": {"error": message, "runs": []}}])
        self.assertIn(message, out[0])
        self.assertEqual([True, "#/shipyard/edit/machine/review-only"], [out[1], out[3]])
        self.assertEqual([], modals)

    def test_c4_quitter_avec_des_changements_demande_de_les_abandonner(self):
        out, _, modals = self._edit("""
          shipyardEditor(); ED.dirty = true; shipyardClick({dataset:{sy:'cancel'}}); const asked = modals.length;
          const event = {target:{closest: () => ({getAttribute: () => '#/missions'})}, preventDefault() {}, stopPropagation() {}};
          const guarded = leaveGuard(event); shipyardClick({dataset:{sy:'discard', href:'#/missions'}});
          return [asked, guarded, location.hash];""", [{}])
        self.assertEqual([1, True, "#/missions"], out)
        self.assertEqual(2, len(modals))
        for html in modals:
            self.assertIn("Discard your changes?", _words(html))
            self.assertIn("Keep editing", html)

    def test_c4_abandonner_puis_rouvrir_relit_le_fichier(self):
        out, _, _ = self._edit("""
          const disk = ED.text; ED.text += '# discarded\\n'; ED.dirty = true;
          shipyardClick({dataset:{sy:'discard', href:'#/missions'}}); forgetEditorAway();
          const gone = ED; location.hash = '#/shipyard/edit/machine/review-only'; await loadEditor(shipyardRoute());
          return [gone, ED.text === disk, !!ED.dirty];""", [{}, {}])
        self.assertEqual([None, True, False], out)

    def test_c4_sans_changement_rien_n_est_demande(self):
        out, _, modals = self._edit("""
          shipyardEditor(); const event = {target:{closest: () => ({getAttribute: () => '#/missions'})}, preventDefault() {}, stopPropagation() {}};
          const guarded = leaveGuard(event); shipyardClick({dataset:{sy:'cancel'}}); return [guarded, location.hash];""", [{}])
        self.assertEqual([False, "#/shipyard/workflows/machine/review-only"], out)
        self.assertEqual([], modals)

    def test_c4_un_texte_change_puis_remis_n_est_plus_un_changement(self):
        dirty, _, _ = self._edit("""
          shipyardEditor(); const before = ED.text; ED.text += 'x'; const a = isDirty(); ED.text = before; return [a, isDirty()];""", [{}])
        self.assertEqual([True, False], dirty)

    def test_c4_sur_telephone_le_graphe_passe_avant_le_yaml_en_une_colonne(self):
        html, _, _ = _open_editor("#/shipyard/new", then="return shipyardEditor();")
        self.assertLess(html.index('class="card sy-gcard"'), html.index("<textarea"))
        page = PAGE.read_text()
        phone = page[page.index("@media (max-width:900px) {\n    .sy-head .sy-act"):]
        phone = phone[:phone.index("\n  }\n")]
        self.assertIn(".sy-ed { grid-template-columns:minmax(0, 1fr); } .sy-ed .sy-gcard { order:-1; }", phone)
