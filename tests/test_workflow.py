import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import workflow, yamlish
from runwright.workflow import WorkflowError

ROLES = {"product", "architect", "developer", "reviewer"}
ACTIONS = set(workflow.BUILTIN_ACTIONS)

MINIMAL = """\
name: mini
family: building
input: issue
start: code
nodes:
  code:
    role: developer
    on:
      done: proof
      blocked: escalate
  proof:
    action: proof
    on:
      ok: done
      red:
        next: code
        max: 2
"""


def _validate(text):
    return workflow.validate(yamlish.parse(text), ROLES, ACTIONS)


class TestWorkflow(unittest.TestCase):
    def test_valide_un_workflow_minimal(self):
        """Le graphe est construit : genres, cibles, transitions et plafonds."""
        flow = _validate(MINIMAL)
        self.assertEqual((flow.name, flow.family, flow.input, flow.start), ("mini", "building", "issue", "code"))
        self.assertEqual(flow.nodes["code"].kind, "role")
        self.assertEqual(flow.nodes["code"].target, "developer")
        self.assertEqual(flow.nodes["proof"].target, ["proof"])
        self.assertEqual(flow.nodes["proof"].on["red"], workflow.Transition(next="code", max=2))
        self.assertEqual(flow.nodes["proof"].on["ok"], workflow.Transition(next="done", max=None))

    def test_un_nom_de_workflow_valide_ou_refuse(self):
        for name in ("review-only", "build-copy-2", "9a", "a" * 64):
            self.assertTrue(workflow.valid_name(name), name)
        for name in ("Build", "-x", "a_b", "a/b", "..", "a.b", "a" * 65, "last", ""):
            self.assertFalse(workflow.valid_name(name), name)

    def test_last_est_reserve_et_ne_nomme_pas_un_workflow(self):
        with self.assertRaises(WorkflowError) as raised:
            _validate(MINIMAL.replace("name: mini", "name: last"))
        self.assertEqual("line 1: 'last' is reserved: it is the trigger value that replays the last workflow, "
                         "it cannot name a workflow", str(raised.exception))

    def test_c5_improve_n_est_plus_un_workflow_integre_et_la_note_nomme_son_remplacant(self):
        self.assertNotIn("improve", workflow.discover(None))
        self.assertEqual({"improve": "build"}, workflow.REMOVED)
        self.assertEqual("; improve was removed, use build", workflow.removed_note("improve"))
        self.assertEqual("", workflow.removed_note("nope"))

    def test_les_builtins_se_chargent_avec_la_config_par_defaut(self):
        """Les huit workflows intégrés sont valides avec les rôles de config/default.toml et les 10 actions."""
        found = workflow.discover(None)
        self.assertEqual(set(found), {"shape", "frame", "build", "quick", "strict-quick", "heal", "qualify", "spike"})
        for name, path in found.items():
            with self.subTest(workflow=name):
                flow = workflow.load(path)
                self.assertEqual(flow.name, name)

    def test_le_strict_quick_valide_avant_de_publier(self):
        """E1 (#20) : le chemin de succès depuis `start`."""
        flow = workflow.load(workflow.discover(None)["strict-quick"], ROLES | {"diagnoser"}, ACTIONS)
        self.assertEqual("strict-quick", flow.name)
        path, node = [], flow.start
        while node != "done":
            path.append(node)
            results = flow.nodes[node].on
            node = next(results[r].next for r in ("ok", "done", "approved", "approve") if r in results)
        self.assertEqual(["worktree", "code", "proof", "validate", "publish", "report_validation", "wait_ci",
                          "merge_gate", "merge", "cleanup"], path)

    def test_le_quick_reste_nu(self):
        """E2 (#20) : ni validation ni rapport, la preuve verte publie."""
        nodes = workflow.load(workflow.discover(None)["quick"]).nodes
        self.assertFalse({"validate", "report_validation"} & set(nodes))
        self.assertEqual("publish", nodes["proof"].on["ok"].next)

    def test_build_renvoie_au_code_avec_les_bons_plafonds(self):
        """Review rejetée et proof rouge : 2 retours au code ; CI rouge : 1."""
        nodes = workflow.load(workflow.discover(None)["build"]).nodes
        self.assertEqual(nodes["review"].on["rejected"], workflow.Transition("code", 2))
        self.assertEqual(nodes["proof"].on["red"], workflow.Transition("code", 2))
        self.assertEqual(nodes["wait_ci"].on["red"], workflow.Transition("code", 1))

    def test_un_home_cleanup_refuse_va_au_proprietaire(self):
        """#110 : tout workflow qui ouvre le worktree du home escalade quand son nettoyage le refuse."""
        flows = {name: workflow.load(path) for name, path in workflow.discover(None).items()}
        avec_home = {name: flow for name, flow in flows.items() if "home_worktree" in flow.nodes}
        self.assertEqual({"build"}, set(avec_home))
        for name, flow in avec_home.items():
            with self.subTest(workflow=name):
                self.assertEqual(workflow.Transition("escalate"), flow.nodes["home_cleanup"].on["red"])

    def test_les_shapings_finissent_par_publish_issues(self):
        for name in ("shape", "frame"):
            with self.subTest(workflow=name):
                flow = workflow.load(workflow.discover(None)[name])
                self.assertEqual(flow.family, "shaping")
                self.assertEqual(flow.nodes["publish"].target, ["publish_issues"])

    def test_refuse_une_cle_inconnue_avec_sa_ligne(self):
        error = self._refuse(MINIMAL.replace("    role: developer\n", "    role: developer\n    colour: red\n"))
        self.assertIn("unknown key 'colour'", error.message)
        self.assertEqual(error.line, 8)

    def test_refuse_une_cle_inconnue_dans_l_entete(self):
        self.assertIn("unknown key 'foo'", self._refuse("foo: 1\n" + MINIMAL).message)

    def test_refuse_un_noeud_cible_inconnu(self):
        error = self._refuse(MINIMAL.replace("done: proof", "done: nowhere"))
        self.assertIn("unknown target node 'nowhere'", error.message)
        self.assertEqual(error.line, 9)

    def test_refuse_un_noeud_inatteignable(self):
        error = self._refuse(MINIMAL + "  orphan:\n    action: merge\n")
        self.assertIn("unreachable", error.message)
        self.assertEqual(error.line, 18)

    def test_refuse_un_start_absent(self):
        self.assertIn("start", self._refuse(MINIMAL.replace("start: code\n", "")).message)

    def test_refuse_un_start_inexistant(self):
        self.assertIn("start node 'ghost'", self._refuse(MINIMAL.replace("start: code", "start: ghost")).message)

    def test_refuse_un_role_inconnu(self):
        self.assertIn("unknown role 'wizard'", self._refuse(MINIMAL.replace("developer", "wizard")).message)

    def test_refuse_une_action_inconnue(self):
        self.assertIn("unknown action 'fly'", self._refuse(MINIMAL.replace("action: proof", "action: fly")).message)

    def test_refuse_un_noeud_sans_cle_de_genre(self):
        error = self._refuse(MINIMAL.replace("    role: developer\n", "    prompt: hi\n"))
        self.assertIn("exactly one", error.message)

    def test_refuse_un_noeud_avec_deux_cles_de_genre(self):
        error = self._refuse(MINIMAL.replace("    role: developer\n", "    role: developer\n    gate: plan\n"))
        self.assertIn("exactly one", error.message)

    def test_refuse_une_branche_de_parallel_avec_on(self):
        text = MINIMAL.replace("done: proof", "done: both") + (
            "  both:\n    parallel:\n      - left\n    on:\n      ok: done\n"
            "  left:\n    action: merge\n    on:\n      ok: done\n"
        )
        error = self._refuse(text)
        self.assertIn("cannot have 'on'", error.message)

    def test_accepte_un_parallel_dont_les_branches_n_ont_pas_de_on(self):
        text = MINIMAL.replace("done: proof", "done: both") + (
            "  both:\n    parallel:\n      - left\n      - right\n    on:\n      ok: proof\n"
            "  left:\n    action: merge\n  right:\n    role: reviewer\n"
        )
        flow = _validate(text)
        self.assertEqual(flow.nodes["both"].target, ["left", "right"])

    def test_refuse_un_max_non_entier(self):
        self.assertIn("max", self._refuse(MINIMAL.replace("max: 2", "max: many")).message)

    def test_refuse_un_yaml_mal_forme_avec_sa_ligne(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.yaml"
            path.write_text("name: x\nnodes: {a: 1}\n", encoding="utf-8")
            with self.assertRaises(WorkflowError) as caught:
                workflow.load(path)
        self.assertEqual(caught.exception.line, 2)

    def test_un_workflow_du_projet_remplace_l_integre_du_meme_nom(self):
        with tempfile.TemporaryDirectory() as folder:
            custom = Path(folder) / ".runwright" / "workflows"
            custom.mkdir(parents=True)
            (custom / "quick.yaml").write_text(MINIMAL, encoding="utf-8")
            (custom / "mine.yaml").write_text(MINIMAL, encoding="utf-8")
            found = workflow.discover(folder)
            self.assertEqual(found["quick"], custom / "quick.yaml")
            self.assertEqual(found["build"], workflow.BUILTIN_DIR / "build.yaml")
            self.assertIn("mine", found)

    def _refuse(self, text) -> WorkflowError:
        with self.assertRaises(WorkflowError) as caught:
            _validate(text)
        return caught.exception




class TestCouches(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.home, self.project, self.other = root / "home", root / "p1", root / "p2"
        for folder in (self.home / "workflows", self.project / ".runwright" / "workflows", self.other):
            folder.mkdir(parents=True)
        patch = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)

    def _put(self, folder, name="build"):
        (folder / f"{name}.yaml").write_text(MINIMAL, encoding="utf-8")
        return folder / f"{name}.yaml"

    def test_la_machine_remplace_le_plugin(self):
        """Un `build.yaml` de la machine gagne sur celui du plugin."""
        mine = self._put(self.home / "workflows")
        self.assertEqual(workflow.discover(str(self.other))["build"], mine)

    def test_le_projet_gagne_sur_les_deux_et_la_machine_reste_pour_les_autres(self):
        """Le projet remplace la machine pour lui seul."""
        mine = self._put(self.home / "workflows")
        theirs = self._put(self.project / ".runwright" / "workflows")
        self.assertEqual(workflow.discover(str(self.project))["build"], theirs)
        self.assertEqual(workflow.discover(str(self.other))["build"], mine)

    def test_layered_dit_qui_remplace_qui(self):
        """`overrides` et `overridden_by` suivent l'ordre plugin < machine < projet."""
        self._put(self.home / "workflows")
        self._put(self.project / ".runwright" / "workflows")
        builds = [f for f in workflow.layered(str(self.project)) if f.name == "build"]
        self.assertEqual([(f.layer, f.overrides, f.overridden_by) for f in builds], [
            ("plugin", [], "project"), ("machine", ["plugin"], "project"),
            ("project", ["plugin", "machine"], None)])

    def test_le_home_comme_dossier_courant_n_est_pas_un_projet(self):
        """Un dossier dont `.runwright/workflows` est celui de la machine n'ajoute pas de couche projet."""
        self._put(self.home / "workflows")
        link = Path(self._tmp.name) / "fake"
        link.mkdir()
        (link / ".runwright").symlink_to(self.home)
        self.assertEqual({f.layer for f in workflow.layered(str(link)) if f.name == "build"}, {"plugin", "machine"})

    def test_c5_sans_dossier_de_la_machine_discover_rend_le_plugin_et_le_projet(self):
        """Pas de `<home>/workflows/` : le même résultat qu'avant la couche, et aucun dossier créé."""
        (self.home / "workflows").rmdir()
        mine = self._put(self.project / ".runwright" / "workflows", "mine")
        found = workflow.discover(str(self.project))
        self.assertEqual(found, {**workflow._yaml_files(workflow.BUILTIN_DIR), "mine": mine})
        self.assertFalse((self.home / "workflows").exists())


if __name__ == "__main__":
    unittest.main()
