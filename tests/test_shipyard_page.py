"""#161 : la page du Shipyard (onglet Workflows). Elle se joue dans `node`, comme les autres pages ; sans lui, ces tests
sont sautés."""

import json
import re
import shutil
import unittest

from tests.test_dashboard_english import EMPTY_OVERVIEW, _play, _words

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


if __name__ == "__main__":
    unittest.main()
