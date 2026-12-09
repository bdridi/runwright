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
BROKEN_YAML = ("name: broken\nfamily: building\ninput: issue\ndescription: A broken workflow.\nstart: review\nnodes:\n"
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
            f'[projects.orchard]\nproject = "acme/orchard"\npath = "{self.folder}"\n')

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

    def test_c1_the_workflows_of_a_registered_project_are_returned_by_layer(self):
        self._register()
        self._machine("review-only", (PLUGIN / "quick.yaml").read_text().replace("name: quick", "name: review-only"))
        self._project("build", (PLUGIN / "build.yaml").read_text())
        answer = shipyard.workflows("acme/orchard")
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

    def test_c1_without_a_project_no_project_layer(self):
        self._register()
        self._project("build", (PLUGIN / "build.yaml").read_text())
        answer = shipyard.workflows(None)
        self.assertFalse(answer["project_layer"])
        self.assertIsNone(answer["project"])
        self.assertEqual({"plugin"}, {row["layer"] for row in answer["workflows"]})

    def test_c1_an_unregistered_project_is_answered_like_all_projects(self):
        answer = shipyard.workflows("bdridi/inconnu")
        self.assertFalse(answer["project_layer"])
        self.assertEqual({"plugin"}, {row["layer"] for row in answer["workflows"]})

    def test_c2_an_invalid_workflow_says_its_reason_and_line(self):
        self._register()
        self._project("broken", BROKEN_YAML)
        row = self._by(self._rows("acme/orchard"), "project", "broken")
        self.assertFalse(row["valid"])
        self.assertEqual("line 10: node 'review': unknown target node 'ship'", row["error"])
        self.assertEqual(10, row["line"])
        self.assertEqual(("building", "issue", "A broken workflow."),
                         (row["family"], row["input"], row["description"]))

    def test_c2_the_verdict_is_the_one_of_runwright_workflows(self):
        self._register()
        file = self._project("broken", BROKEN_YAML)
        row = self._by(self._rows("acme/orchard"), "project", "broken")
        loaded = next(f for f in workflow.layered(str(self.folder)) if f.path == file)
        with self.assertRaises(workflow.WorkflowError) as raised:
            shipyard.load_file(loaded, {}, {})
        self.assertEqual(str(raised.exception), row["error"])

    def test_c2_a_valid_workflow_has_neither_error_nor_line(self):
        row = self._by(self._rows(None), "plugin", "build")
        self.assertEqual((True, None, None), (row["valid"], row["error"], row["line"]))

    def test_c2_a_machine_workflow_does_not_use_a_project_action(self):
        self._register()
        (self.folder / ".runwright").mkdir()
        (self.folder / ".runwright" / "config.toml").write_text('[actions.reindex]\ncommand = "true"\n')
        self._machine("shared", "name: shared\nfamily: building\ninput: issue\nstart: index\nnodes:\n  index:\n"
                                "    action: reindex\n    on:\n      ok: done\n")
        for project in ("acme/orchard", None):
            row = self._by(self._rows(project), "machine", "shared")
            self.assertFalse(row["valid"], project)
            self.assertIn("unknown action 'reindex'", row["error"])

    def test_c2_an_unreadable_file_gives_a_row_without_a_header(self):
        self._machine("unreadable", "name: [\n")
        row = self._by(self._rows(None), "machine", "unreadable")
        self.assertFalse(row["valid"])
        self.assertEqual((None, None, None), (row["family"], row["input"], row["description"]))

    def test_c3_the_yaml_is_returned_as_written_with_its_drawing(self):
        found = shipyard.workflow(None, "plugin", "build")
        text = (PLUGIN / "build.yaml").read_bytes().decode()
        self.assertEqual(text, found["text"])
        self.assertIn("#", found["text"])
        self.assertEqual(flow.shape(workflow.load(PLUGIN / "build.yaml")), found["flow"])
        self.assertTrue(found["valid"])

    def test_c3_an_invalid_workflow_returns_its_yaml_without_drawing_and_its_line(self):
        self._register()
        self._project("broken", BROKEN_YAML)
        found = shipyard.workflow("acme/orchard", "project", "broken")
        self.assertIsNone(found["flow"])
        self.assertEqual(BROKEN_YAML, found["text"])
        self.assertEqual(10, found["line"])

    def test_c3_an_unknown_workflow_returns_nothing(self):
        self.assertIsNone(shipyard.workflow(None, "plugin", "nope"))
        self.assertIsNone(shipyard.workflow(None, "machine", "build"))
        self.assertIsNone(shipyard.workflow(None, "project", "build"))

    def test_c2_the_text_of_build_is_valid_with_its_drawing_and_name(self):
        text = (PLUGIN / "build.yaml").read_text()
        answer = shipyard.check({"project": None, "layer": "project", "text": text})
        self.assertEqual((True, None, None, "build"), (answer["valid"], answer["error"], answer["line"], answer["name"]))
        self.assertEqual(flow.shape(workflow.load(PLUGIN / "build.yaml")), answer["flow"])

    def test_c2_an_unknown_target_is_invalid_with_its_line(self):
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

    def test_c2_an_unreadable_text_is_invalid_without_a_name(self):
        answer = shipyard.check({"project": None, "layer": "machine", "text": "name: [\n"})
        self.assertFalse(answer["valid"])
        self.assertIsNone(answer["name"])

    def test_c2_a_project_action_is_valid_in_the_project_layer_only(self):
        self._register()
        (self.folder / ".runwright").mkdir()
        (self.folder / ".runwright" / "config.toml").write_text('[actions.reindex]\ncommand = "true"\n')
        text = ("name: shared\nfamily: building\ninput: issue\nstart: index\nnodes:\n  index:\n"
                "    action: reindex\n    on:\n      ok: done\n")
        project = shipyard.check({"project": "acme/orchard", "layer": "project", "text": text})
        machine = shipyard.check({"project": "acme/orchard", "layer": "machine", "text": text})
        self.assertTrue(project["valid"])
        self.assertFalse(machine["valid"])
        self.assertIn("unknown action 'reindex'", machine["error"])

    def _copy(self, name="build-copy"):
        return (PLUGIN / "build.yaml").read_text().replace("name: build", f"name: {name}", 1)

    def _save(self, **over):
        body = {"project": "acme/orchard", "layer": "project", "name": "build-copy", "text": self._copy(),
                "mode": "new", "base": None, "confirm": False}
        return shipyard.save(FakeStore(), {**body, **over})

    def test_c3_a_project_workflow_is_written_as_is_without_git(self):
        self._register()
        text = self._copy()
        with mock.patch("subprocess.run") as run:
            saved = self._save(text=text)
        path = self.folder / ".runwright" / "workflows" / "build-copy.yaml"
        self.assertEqual(text.encode(), path.read_bytes())
        self.assertEqual([], list(path.parent.glob("*.tmp")))
        self.assertEqual(path, workflow.discover(str(self.folder))["build-copy"])
        self.assertEqual([], [call for call in run.call_args_list if call.args[0][3] != "status"])  # read only
        self.assertEqual(("project", "build-copy", text), (saved["layer"], saved["name"], saved["text"]))
        self.assertEqual(shipyard._digest(path), saved["digest"])

    def test_c3_a_machine_workflow_is_written_under_home(self):
        self._save(layer="machine")
        self.assertTrue((self.home / "workflows" / "build-copy.yaml").is_file())

    def test_c3_workflow_returns_the_file_digest(self):
        self.assertEqual(shipyard._digest(PLUGIN / "build.yaml"), shipyard.workflow(None, "plugin", "build")["digest"])

    def _refused(self, message, **over):
        with self.assertRaises(shipyard.Refused) as raised:
            self._save(**over)
        self.assertEqual(message, str(raised.exception))
        for folder in (self.home / "workflows", self.folder / ".runwright" / "workflows"):
            self.assertEqual([], list(folder.glob("*")) if folder.exists() else [])

    def test_c1_the_save_refusals_write_nothing(self):
        self._register()
        bad = "a workflow name is lowercase letters, digits and hyphens (e.g. review-only)"
        self._refused(bad, name="Build")
        self._refused(bad, name="last", text=self._copy("last"))
        self._refused("only a machine or project workflow can be written", layer="plugin")
        self._refused("choose a registered project to save a project workflow", project="bdridi/inconnu")
        self._refused("a workflow is at most 256 KiB", text=self._copy() + "# " + "x" * 256 * 1024 + "\n")
        self._refused("a workflow needs its text", text=None)
        self._refused("the YAML's name: is build, it must be build-copy", text=self._copy("build"))

    def test_c3_an_invalid_yaml_is_refused_with_its_verdict(self):
        self._register()
        broken = self._copy().replace("      approved: wait_ci", "      approved: nowhere")
        with self.assertRaises(shipyard.Refused) as raised:
            self._save(text=broken)
        self.assertIn("unknown target node 'nowhere'", str(raised.exception))

    def test_c3_a_name_already_taken_in_the_layer_is_refused(self):
        self._register()
        self._project("build-copy", self._copy())
        with self.assertRaises(shipyard.Refused) as raised:
            self._save()
        self.assertEqual("a project workflow named build-copy already exists", str(raised.exception))

    def test_c3_a_symlink_is_never_followed(self):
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

    def test_c3_home_as_a_project_has_no_project_layer(self):
        user = self.folder / "user"  # the machine home is `<folder>/.runwright`: that folder is not a project
        home = user / ".runwright"
        home.mkdir(parents=True)
        (home / "config.toml").write_text(f'[projects.home]\nproject = "bdridi/home"\npath = "{user}"\n')
        with mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(home)}), self.assertRaises(shipyard.Refused) as raised:
            self._save(project="bdridi/home")
        self.assertEqual("this project has no project layer", str(raised.exception))

    def test_c4_an_edit_with_the_opened_digest_writes_else_the_file_has_changed(self):
        self._register()
        path = self._project("build-copy", self._copy())
        opened = shipyard.workflow("acme/orchard", "project", "build-copy")
        edited = self._copy() + "# edited\n"
        path.write_text(self._copy() + "# in an IDE\n")
        with self.assertRaises(shipyard.Refused) as raised:
            self._save(mode="edit", base=opened["digest"], text=edited)
        self.assertEqual("build-copy changed on disk since you opened it: reload it", str(raised.exception))
        self.assertEqual(self._copy() + "# in an IDE\n", path.read_text())
        self._save(mode="edit", base=shipyard._digest(path), text=edited)
        self.assertEqual(edited, path.read_text())

    def _run(self, id, status="running", project="acme/orchard", workflow="review-only", **over):
        return {"id": id, "project": project, "issue": 7, "status": status, "workflow": workflow, **over}

    def _review_only(self):
        return (PLUGIN / "quick.yaml").read_text().replace("name: quick", "name: review-only")

    def test_c4_runs_using_only_keeps_the_live_runs_playing_this_file(self):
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

    def test_c4_a_write_over_live_runs_asks_confirmation(self):
        self._register()
        store = FakeStore([self._run("r1"), self._run("r2", "parked")])
        text = self._review_only()
        body = {"project": "acme/orchard", "layer": "machine", "name": "review-only", "text": text, "mode": "new"}
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.save(store, body)
        self.assertEqual("2 live runs use review-only: they take the new version when they resume",
                         str(raised.exception))
        self.assertEqual(["r1", "r2"], [run["id"] for run in raised.exception.runs])
        self.assertFalse((self.home / "workflows" / "review-only.yaml").exists())
        shipyard.save(store, {**body, "confirm": True})
        self.assertTrue((self.home / "workflows" / "review-only.yaml").exists())

    def test_c1_deleting_a_machine_workflow_only_touches_its_file(self):
        self._register()
        keep = self._machine("other", self._review_only().replace("review-only", "other"))
        path = self._machine("review-only", self._review_only())
        body = {"project": "acme/orchard", "layer": "machine", "name": "review-only"}
        self.assertEqual({"deleted": False}, shipyard.delete(FakeStore(), body))
        self.assertTrue(path.exists())
        self.assertEqual({"deleted": True}, shipyard.delete(FakeStore(), {**body, "confirm": True}))
        self.assertFalse(path.exists())
        self.assertTrue(keep.exists())

    def test_c1_delete_refuses_the_plugin_an_invalid_name_and_a_missing_file(self):
        self._register()
        for layer, name in (("plugin", "build"), ("machine", "../config"), ("machine", "absent")):
            with self.assertRaises(shipyard.Refused):
                shipyard.delete(FakeStore(), {"project": "acme/orchard", "layer": layer, "name": name,
                                              "confirm": True})
        self.assertTrue((PLUGIN / "build.yaml").exists())

    def test_c1_deleting_a_project_workflow_removes_its_file(self):
        self._register()
        path = self._project("build", (PLUGIN / "build.yaml").read_text())
        shipyard.delete(FakeStore(), {"project": "acme/orchard", "layer": "project", "name": "build",
                                      "confirm": True})
        self.assertFalse(path.exists())

    def test_c3_a_live_run_refuses_the_deletion_and_the_file_stays(self):
        self._register()
        path = self._machine("review-only", self._review_only())
        body = {"project": "acme/orchard", "layer": "machine", "name": "review-only", "confirm": True}
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.delete(FakeStore([self._run("r1", "escalated")]), body)
        self.assertEqual("1 live run uses review-only: finish or abandon it first", str(raised.exception))
        self.assertEqual(["r1"], [run["id"] for run in raised.exception.runs])
        self.assertTrue(path.exists())
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.delete(FakeStore([self._run("r1"), self._run("r2", "parked")]), body)
        self.assertEqual("2 live runs use review-only: finish or abandon them first", str(raised.exception))

    def test_c4_a_single_live_run_is_said_in_the_singular_and_none_asks_nothing(self):
        self._register()
        body = {"project": "acme/orchard", "layer": "machine", "name": "review-only", "text": self._review_only(),
                "mode": "new"}
        with self.assertRaises(shipyard.Refused) as raised:
            shipyard.save(FakeStore([self._run("r1")]), body)
        self.assertEqual("1 live run uses review-only: it takes the new version when it resumes", str(raised.exception))
        shipyard.save(FakeStore(), body)

    def _git(self, *args):
        subprocess.run(["git", "-C", str(self.folder), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                       check=True, capture_output=True)

    @unittest.skipUnless(shutil.which("git"), "git is needed")
    def test_c3_an_uncommitted_project_workflow_is_marked(self):
        self._register()
        self._git("init", "-q")
        self._project("build", self._copy("build"))
        self._git("add", ".")
        self._git("commit", "-qm", "build")
        self._project("build-copy", self._copy())
        self._machine("review-only", self._review_only())
        rows = self._rows("acme/orchard")
        self.assertTrue(self._by(rows, "project", "build-copy")["uncommitted"])
        self.assertFalse(self._by(rows, "project", "build")["uncommitted"])
        self.assertFalse(self._by(rows, "machine", "review-only")["uncommitted"])
        self.assertFalse(self._by(rows, "plugin", "build")["uncommitted"])
        self.assertTrue(shipyard.workflow("acme/orchard", "project", "build-copy")["uncommitted"])
        self._project("build", self._copy("build") + "# edited\n")
        self.assertTrue(self._by(self._rows("acme/orchard"), "project", "build")["uncommitted"])

    def test_c3_outside_a_git_repository_nothing_is_marked(self):
        self._register()
        self._project("build-copy", self._copy())
        self.assertFalse(any(row["uncommitted"] for row in self._rows("acme/orchard")))


class FakeStore:
    def __init__(self, runs=()):
        self._runs = list(runs)

    def runs(self, project=None, live_only=False):
        return list(self._runs)


if __name__ == "__main__":
    unittest.main()
