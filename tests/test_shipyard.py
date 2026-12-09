import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runwright import shipyard, workflow
from runwright.dashboard import flow

PLUGIN = Path(workflow.BUILTIN_DIR)
CASSE = ("name: casse\nfamily: building\ninput: issue\ndescription: Un workflow cassé.\nstart: review\nnodes:\n"
         "  review:\n    role: reviewer\n    on:\n      approved: ship\n      rejected: escalate\n")


class ShipyardTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": home.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        projects = tempfile.TemporaryDirectory()
        self.addCleanup(projects.cleanup)
        self.folder = Path(projects.name)

    def _register(self):
        (self.home / "config.toml").write_text(
            f'[projects.flownest]\nproject = "bdridi/flownest"\npath = "{self.folder}"\n')

    def _write(self, folder: Path, name: str, text: str) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.yaml").write_text(text)
        return folder / f"{name}.yaml"

    def _machine(self, name, text):
        return self._write(self.home / "workflows", name, text)

    def _project(self, name, text):
        return self._write(self.folder / ".runwright" / "workflows", name, text)

    def _rows(self, project):
        return shipyard.workflows(project)["workflows"]

    def _by(self, rows, layer, name):
        return next(row for row in rows if row["layer"] == layer and row["name"] == name)

    def test_c1_les_workflows_d_un_projet_inscrit_sont_rendus_par_couche(self):
        self._register()
        self._machine("review-only", (PLUGIN / "quick.yaml").read_text().replace("name: quick", "name: review-only"))
        self._project("build", (PLUGIN / "build.yaml").read_text())
        answer = shipyard.workflows("bdridi/flownest")
        rows = answer["workflows"]
        self.assertTrue(answer["project_layer"])
        self.assertEqual(8, len([row for row in rows if row["layer"] == "plugin"]))
        self.assertEqual(["review-only"], [row["name"] for row in rows if row["layer"] == "machine"])
        self.assertEqual(["build"], [row["name"] for row in rows if row["layer"] == "project"])
        self.assertEqual("project", self._by(rows, "plugin", "build")["overridden_by"])
        self.assertEqual(["plugin"], self._by(rows, "project", "build")["overrides"])
        build = self._by(rows, "project", "build")
        self.assertEqual(("building", "issue"), (build["family"], build["input"]))
        self.assertTrue(build["description"])

    def test_c1_sans_projet_ni_couche_projet(self):
        self._register()
        self._project("build", (PLUGIN / "build.yaml").read_text())
        answer = shipyard.workflows(None)
        self.assertFalse(answer["project_layer"])
        self.assertIsNone(answer["project"])
        self.assertEqual({"plugin"}, {row["layer"] for row in answer["workflows"]})

    def test_c1_un_projet_non_inscrit_est_repondu_comme_tous_les_projets(self):
        answer = shipyard.workflows("bdridi/inconnu")
        self.assertFalse(answer["project_layer"])
        self.assertEqual({"plugin"}, {row["layer"] for row in answer["workflows"]})

    def test_c2_un_workflow_invalide_dit_sa_raison_et_sa_ligne(self):
        self._register()
        self._project("casse", CASSE)
        row = self._by(self._rows("bdridi/flownest"), "project", "casse")
        self.assertFalse(row["valid"])
        self.assertEqual("line 10: node 'review': unknown target node 'ship'", row["error"])
        self.assertEqual(10, row["line"])
        self.assertEqual(("building", "issue", "Un workflow cassé."),
                         (row["family"], row["input"], row["description"]))

    def test_c2_le_verdict_est_celui_de_runwright_workflows(self):
        self._register()
        file = self._project("casse", CASSE)
        row = self._by(self._rows("bdridi/flownest"), "project", "casse")
        loaded = next(f for f in workflow.layered(str(self.folder)) if f.path == file)
        with self.assertRaises(workflow.WorkflowError) as raised:
            shipyard.load_file(loaded, {}, {})
        self.assertEqual(str(raised.exception), row["error"])

    def test_c2_un_workflow_valide_n_a_ni_erreur_ni_ligne(self):
        row = self._by(self._rows(None), "plugin", "build")
        self.assertEqual((True, None, None), (row["valid"], row["error"], row["line"]))

    def test_c2_un_workflow_de_la_machine_n_utilise_pas_une_action_de_projet(self):
        self._register()
        (self.folder / ".runwright").mkdir()
        (self.folder / ".runwright" / "config.toml").write_text('[actions.reindex]\ncommand = "true"\n')
        self._machine("shared", "name: shared\nfamily: building\ninput: issue\nstart: index\nnodes:\n  index:\n"
                                "    action: reindex\n    on:\n      ok: done\n")
        for project in ("bdridi/flownest", None):
            row = self._by(self._rows(project), "machine", "shared")
            self.assertFalse(row["valid"], project)
            self.assertIn("unknown action 'reindex'", row["error"])

    def test_c2_un_fichier_qui_ne_se_lit_pas_donne_une_ligne_sans_entete(self):
        self._machine("illisible", "name: [\n")
        row = self._by(self._rows(None), "machine", "illisible")
        self.assertFalse(row["valid"])
        self.assertEqual((None, None, None), (row["family"], row["input"], row["description"]))

    def test_c3_le_yaml_est_rendu_tel_qu_ecrit_avec_son_dessin(self):
        found = shipyard.workflow(None, "plugin", "build")
        text = (PLUGIN / "build.yaml").read_bytes().decode()
        self.assertEqual(text, found["text"])
        self.assertIn("#", found["text"])
        self.assertEqual(flow.shape(workflow.load(PLUGIN / "build.yaml")), found["flow"])
        self.assertTrue(found["valid"])

    def test_c3_un_workflow_invalide_rend_son_yaml_sans_dessin_et_sa_ligne(self):
        self._register()
        self._project("casse", CASSE)
        found = shipyard.workflow("bdridi/flownest", "project", "casse")
        self.assertIsNone(found["flow"])
        self.assertEqual(CASSE, found["text"])
        self.assertEqual(10, found["line"])

    def test_c3_un_workflow_inconnu_ne_rend_rien(self):
        self.assertIsNone(shipyard.workflow(None, "plugin", "nope"))
        self.assertIsNone(shipyard.workflow(None, "machine", "build"))
        self.assertIsNone(shipyard.workflow(None, "project", "build"))

    def test_c2_le_texte_de_build_est_valide_avec_son_dessin_et_son_nom(self):
        text = (PLUGIN / "build.yaml").read_text()
        answer = shipyard.check({"project": None, "layer": "project", "text": text})
        self.assertEqual((True, None, None, "build"), (answer["valid"], answer["error"], answer["line"], answer["name"]))
        self.assertEqual(flow.shape(workflow.load(PLUGIN / "build.yaml")), answer["flow"])

    def test_c2_une_cible_inconnue_est_invalide_avec_sa_ligne(self):
        text = (PLUGIN / "build.yaml").read_text()
        old = "      rejected:\n        next: code\n"
        self.assertIn(old, text)
        broken = text.replace(old, "      rejected:\n        next: coder\n")
        answer = shipyard.check({"project": None, "layer": "project", "text": broken})
        self.assertFalse(answer["valid"])
        self.assertIsNone(answer["flow"])
        self.assertTrue(answer["line"])
        self.assertEqual(f"line {answer['line']}: node 'review': unknown target node 'coder'", answer["error"])
        self.assertEqual("build", answer["name"])

    def test_c2_un_texte_qui_ne_se_lit_pas_est_invalide_sans_nom(self):
        answer = shipyard.check({"project": None, "layer": "machine", "text": "name: [\n"})
        self.assertFalse(answer["valid"])
        self.assertIsNone(answer["name"])

    def test_c2_une_action_de_projet_est_valide_en_couche_projet_seulement(self):
        self._register()
        (self.folder / ".runwright").mkdir()
        (self.folder / ".runwright" / "config.toml").write_text('[actions.reindex]\ncommand = "true"\n')
        text = ("name: shared\nfamily: building\ninput: issue\nstart: index\nnodes:\n  index:\n"
                "    action: reindex\n    on:\n      ok: done\n")
        project = shipyard.check({"project": "bdridi/flownest", "layer": "project", "text": text})
        machine = shipyard.check({"project": "bdridi/flownest", "layer": "machine", "text": text})
        self.assertTrue(project["valid"])
        self.assertFalse(machine["valid"])
        self.assertIn("unknown action 'reindex'", machine["error"])

    def _copy(self, name="build-copy"):
        return (PLUGIN / "build.yaml").read_text().replace("name: build", f"name: {name}", 1)

    def _save(self, **over):
        body = {"project": "bdridi/flownest", "layer": "project", "name": "build-copy", "text": self._copy(),
                "mode": "new", "base": None, "confirm": False}
        return shipyard.save(FakeStore(), {**body, **over})

    def test_c3_un_workflow_de_projet_s_ecrit_tel_quel_sans_git(self):
        self._register()
        text = self._copy()
        with mock.patch("subprocess.run") as run:
            saved = self._save(text=text)
        path = self.folder / ".runwright" / "workflows" / "build-copy.yaml"
        self.assertEqual(text.encode(), path.read_bytes())
        self.assertEqual([], list(path.parent.glob("*.tmp")))
        self.assertEqual(path, workflow.discover(str(self.folder))["build-copy"])
        self.assertEqual([], [call for call in run.call_args_list if call.args[0][3] != "status"])  # lecture seule
        self.assertEqual(("project", "build-copy", text), (saved["layer"], saved["name"], saved["text"]))
        self.assertEqual(shipyard._digest(path), saved["digest"])

    def test_c3_un_workflow_de_la_machine_s_ecrit_sous_le_home(self):
        self._save(layer="machine")
        self.assertTrue((self.home / "workflows" / "build-copy.yaml").is_file())

    def test_c3_workflow_rend_le_digest_du_fichier(self):
        self.assertEqual(shipyard._digest(PLUGIN / "build.yaml"), shipyard.workflow(None, "plugin", "build")["digest"])

    def _refused(self, message, **over):
        with self.assertRaises(shipyard.Refused) as raised:
            self._save(**over)
        self.assertEqual(message, str(raised.exception))
        for folder in (self.home / "workflows", self.folder / ".runwright" / "workflows"):
            self.assertEqual([], list(folder.glob("*")) if folder.exists() else [])

    def test_c1_les_refus_de_save_ecrivent_rien(self):
        self._register()
        bad = "a workflow name is lowercase letters, digits and hyphens (e.g. review-only)"
        self._refused(bad, name="Build")
        self._refused(bad, name="last", text=self._copy("last"))
        self._refused("only a machine or project workflow can be written", layer="plugin")
        self._refused("choose a registered project to save a project workflow", project="bdridi/inconnu")
        self._refused("a workflow is at most 256 KiB", text=self._copy() + "# " + "x" * 256 * 1024 + "\n")
        self._refused("a workflow needs its text", text=None)
        self._refused("the YAML's name: is build, it must be build-copy", text=self._copy("build"))

    def test_c3_un_yaml_invalide_est_refuse_avec_son_verdict(self):
        self._register()
        broken = self._copy().replace("      approved: wait_ci", "      approved: nowhere")
        with self.assertRaises(shipyard.Refused) as raised:
            self._save(text=broken)
        self.assertIn("unknown target node 'nowhere'", str(raised.exception))

    def test_c3_un_nom_deja_pris_dans_la_couche_est_refuse(self):
        self._register()
        self._project("build-copy", self._copy())
        with self.assertRaises(shipyard.Refused) as raised:
            self._save()
        self.assertEqual("a project workflow named build-copy already exists", str(raised.exception))

    def test_c3_un_lien_symbolique_n_est_jamais_suivi(self):
        self._register()
        target = self.folder / "elsewhere.yaml"
        target.write_text("keep")
        folder = self.folder / ".runwright" / "workflows"
        folder.mkdir(parents=True)
        (folder / "build-copy.yaml").symlink_to(target)
        with self.assertRaises(shipyard.Refused) as raised:
            self._save()
        self.assertEqual("refused: build-copy.yaml is not a plain file of the project folder", str(raised.exception))
        self.assertEqual("keep", target.read_text())

    def test_c3_le_home_comme_projet_n_a_pas_de_couche_projet(self):
        user = self.folder / "user"  # le home de la machine est `<dossier>/.runwright` : ce dossier n'est pas un projet
        home = user / ".runwright"
        home.mkdir(parents=True)
        (home / "config.toml").write_text(f'[projects.home]\nproject = "bdridi/home"\npath = "{user}"\n')
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(home)}), self.assertRaises(shipyard.Refused) as raised:
            self._save(project="bdridi/home")
        self.assertEqual("this project has no project layer", str(raised.exception))

    def test_c4_une_edition_avec_le_digest_ouvert_ecrit_sinon_le_fichier_a_change(self):
        self._register()
        path = self._project("build-copy", self._copy())
        opened = shipyard.workflow("bdridi/flownest", "project", "build-copy")
        edited = self._copy() + "# edited\n"
        path.write_text(self._copy() + "# in an IDE\n")
        with self.assertRaises(shipyard.Refused) as raised:
            self._save(mode="edit", base=opened["digest"], text=edited)
        self.assertEqual("build-copy changed on disk since you opened it: reload it", str(raised.exception))
        self.assertEqual(self._copy() + "# in an IDE\n", path.read_text())
        self._save(mode="edit", base=shipyard._digest(path), text=edited)
        self.assertEqual(edited, path.read_text())

    def _run(self, id, status="running", project="bdridi/flownest", workflow="review-only", **over):
        return {"id": id, "project": project, "issue": 7, "status": status, "workflow": workflow, **over}

    def _review_only(self):
        return (PLUGIN / "quick.yaml").read_text().replace("name: quick", "name: review-only")

    def test_c4_runs_using_ne_garde_que_les_runs_vivants_qui_jouent_ce_fichier(self):
        (self.home / "config.toml").write_text(
            f'[projects.a]\nproject = "o/a"\npath = "{self.folder}/a"\n[projects.b]\nproject = "o/b"\n'
            f'path = "{self.folder}/b"\n')
        self._write(self.folder / "b" / ".runwright" / "workflows", "review-only", self._review_only())
        store = FakeStore([
            self._run("r1", "running", "o/a"), self._run("r2", "parked", "o/a"), self._run("r3", "done", "o/a"),
            self._run("r4", "running", "o/a", trust="interactive"), self._run("r5", "running", "o/b"),
            self._run("r6", "waiting", "o/ailleurs"), self._run("r7", "running", "o/a", workflow="build")])
        found = shipyard.runs_using(store, "o/a", "machine", "review-only")
        self.assertEqual(["r1", "r2", "r6"], [run["id"] for run in found])
        self.assertEqual({"id": "r1", "project": "o/a", "issue": 7, "status": "running"}, found[0])
        self.assertEqual(["r5"], [run["id"] for run in shipyard.runs_using(store, "o/b", "project", "review-only")])

    def test_c4_une_ecriture_sur_des_runs_vivants_demande_confirmation(self):
        self._register()
        store = FakeStore([self._run("r1"), self._run("r2", "parked")])
        text = self._review_only()
        body = {"project": "bdridi/flownest", "layer": "machine", "name": "review-only", "text": text, "mode": "new"}
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.save(store, body)
        self.assertEqual("2 live runs use review-only: they take the new version when they resume",
                         str(raised.exception))
        self.assertEqual(["r1", "r2"], [run["id"] for run in raised.exception.runs])
        self.assertFalse((self.home / "workflows" / "review-only.yaml").exists())
        shipyard.save(store, {**body, "confirm": True})
        self.assertTrue((self.home / "workflows" / "review-only.yaml").exists())

    def test_c1_supprimer_un_workflow_de_la_machine_ne_touche_que_son_fichier(self):
        self._register()
        keep = self._machine("autre", self._review_only().replace("review-only", "autre"))
        path = self._machine("review-only", self._review_only())
        body = {"project": "bdridi/flownest", "layer": "machine", "name": "review-only"}
        self.assertEqual({"deleted": False}, shipyard.delete(FakeStore(), body))
        self.assertTrue(path.exists())
        self.assertEqual({"deleted": True}, shipyard.delete(FakeStore(), {**body, "confirm": True}))
        self.assertFalse(path.exists())
        self.assertTrue(keep.exists())

    def test_c1_supprimer_refuse_le_plugin_un_nom_hors_regle_et_un_fichier_absent(self):
        self._register()
        for layer, name in (("plugin", "build"), ("machine", "../config"), ("machine", "absent")):
            with self.assertRaises(shipyard.Refused):
                shipyard.delete(FakeStore(), {"project": "bdridi/flownest", "layer": layer, "name": name,
                                              "confirm": True})
        self.assertTrue((PLUGIN / "build.yaml").exists())

    def test_c1_supprimer_un_workflow_du_projet_retire_son_fichier(self):
        self._register()
        path = self._project("build", (PLUGIN / "build.yaml").read_text())
        shipyard.delete(FakeStore(), {"project": "bdridi/flownest", "layer": "project", "name": "build",
                                      "confirm": True})
        self.assertFalse(path.exists())

    def test_c3_un_run_vivant_refuse_la_suppression_et_le_fichier_reste(self):
        self._register()
        path = self._machine("review-only", self._review_only())
        body = {"project": "bdridi/flownest", "layer": "machine", "name": "review-only", "confirm": True}
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.delete(FakeStore([self._run("r1", "escalated")]), body)
        self.assertEqual("1 live run uses review-only: finish or abandon it first", str(raised.exception))
        self.assertEqual(["r1"], [run["id"] for run in raised.exception.runs])
        self.assertTrue(path.exists())
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.delete(FakeStore([self._run("r1"), self._run("r2", "parked")]), body)
        self.assertEqual("2 live runs use review-only: finish or abandon them first", str(raised.exception))

    def test_c4_un_seul_run_vivant_se_dit_au_singulier_et_aucun_ne_demande_rien(self):
        self._register()
        body = {"project": "bdridi/flownest", "layer": "machine", "name": "review-only", "text": self._review_only(),
                "mode": "new"}
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.save(FakeStore([self._run("r1")]), body)
        self.assertEqual("1 live run uses review-only: it takes the new version when it resumes", str(raised.exception))
        shipyard.save(FakeStore(), body)

    def _git(self, *args):
        subprocess.run(["git", "-C", str(self.folder), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                       check=True, capture_output=True)

    @unittest.skipUnless(shutil.which("git"), "git is needed")
    def test_c3_un_workflow_de_projet_non_commite_est_marque(self):
        self._register()
        self._git("init", "-q")
        self._project("build", self._copy("build"))
        self._git("add", ".")
        self._git("commit", "-qm", "build")
        self._project("build-copy", self._copy())
        self._machine("review-only", self._review_only())
        rows = self._rows("bdridi/flownest")
        self.assertTrue(self._by(rows, "project", "build-copy")["uncommitted"])
        self.assertFalse(self._by(rows, "project", "build")["uncommitted"])
        self.assertFalse(self._by(rows, "machine", "review-only")["uncommitted"])
        self.assertFalse(self._by(rows, "plugin", "build")["uncommitted"])
        self.assertTrue(shipyard.workflow("bdridi/flownest", "project", "build-copy")["uncommitted"])
        self._project("build", self._copy("build") + "# edited\n")
        self.assertTrue(self._by(self._rows("bdridi/flownest"), "project", "build")["uncommitted"])

    def test_c3_hors_d_un_depot_git_rien_n_est_marque(self):
        self._register()
        self._project("build-copy", self._copy())
        self.assertFalse(any(row["uncommitted"] for row in self._rows("bdridi/flownest")))


class FakeStore:
    def __init__(self, runs=()):
        self._runs = list(runs)

    def runs(self, project=None, live_only=False):
        return list(self._runs)


if __name__ == "__main__":
    unittest.main()
