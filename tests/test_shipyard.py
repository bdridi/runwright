import os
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
        self.assertEqual(7, len([row for row in rows if row["layer"] == "plugin"]))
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


if __name__ == "__main__":
    unittest.main()
