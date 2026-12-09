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
    def test_validates_a_minimal_workflow(self):
        """The graph is built: kinds, targets, transitions and caps."""
        flow = _validate(MINIMAL)
        self.assertEqual((flow.name, flow.family, flow.input, flow.start), ("mini", "building", "issue", "code"))
        self.assertEqual(flow.nodes["code"].kind, "role")
        self.assertEqual(flow.nodes["code"].target, "developer")
        self.assertEqual(flow.nodes["proof"].target, ["proof"])
        self.assertEqual(flow.nodes["proof"].on["red"], workflow.Transition(next="code", max=2))
        self.assertEqual(flow.nodes["proof"].on["ok"], workflow.Transition(next="done", max=None))

    def test_a_workflow_name_valid_or_refused(self):
        for name in ("review-only", "build-copy-2", "9a", "a" * 64):
            self.assertTrue(workflow.valid_name(name), name)
        for name in ("Build", "-x", "a_b", "a/b", "..", "a.b", "a" * 65, "last", ""):
            self.assertFalse(workflow.valid_name(name), name)

    def test_last_is_reserved_and_does_not_name_a_workflow(self):
        with self.assertRaises(WorkflowError) as raised:
            _validate(MINIMAL.replace("name: mini", "name: last"))
        self.assertEqual("line 1: 'last' is reserved: it is the trigger value that replays the last workflow, "
                         "it cannot name a workflow", str(raised.exception))

    def test_c5_improve_is_no_longer_built_in_and_the_note_names_its_replacement(self):
        self.assertNotIn("improve", workflow.discover(None))
        self.assertEqual({"improve": "build"}, workflow.REMOVED)
        self.assertEqual("; improve was removed, use build", workflow.removed_note("improve"))
        self.assertEqual("", workflow.removed_note("nope"))

    def test_the_builtins_load_with_the_default_config(self):
        """The eight built-in workflows are valid with the roles of config/default.toml and the 13 actions."""
        found = workflow.discover(None)
        self.assertEqual(set(found), {"shape", "frame", "build", "quick", "strict-quick", "heal", "qualify", "spike"})
        for name, path in found.items():
            with self.subTest(workflow=name):
                flow = workflow.load(path)
                self.assertEqual(flow.name, name)

    def test_strict_quick_validates_before_publishing(self):
        """E1 (#20): the success path from `start`."""
        flow = workflow.load(workflow.discover(None)["strict-quick"], ROLES | {"diagnoser"}, ACTIONS)
        self.assertEqual("strict-quick", flow.name)
        path, node = [], flow.start
        while node != "done":
            path.append(node)
            results = flow.nodes[node].on
            node = next(results[r].next for r in ("ok", "done", "approved", "approve") if r in results)
        self.assertEqual(["worktree", "code", "proof", "validate", "publish", "report_validation", "wait_ci",
                          "merge_gate", "merge", "cleanup"], path)

    def test_quick_stays_bare(self):
        """E2 (#20): neither validation nor report, the green proof publishes."""
        nodes = workflow.load(workflow.discover(None)["quick"]).nodes
        self.assertFalse({"validate", "report_validation"} & set(nodes))
        self.assertEqual("publish", nodes["proof"].on["ok"].next)

    def test_build_sends_back_to_code_with_the_right_caps(self):
        """Rejected review and red proof: 2 returns to code; red CI: 1."""
        nodes = workflow.load(workflow.discover(None)["build"]).nodes
        self.assertEqual(nodes["review"].on["rejected"], workflow.Transition("code", 2))
        self.assertEqual(nodes["proof"].on["red"], workflow.Transition("code", 2))
        self.assertEqual(nodes["wait_ci"].on["red"], workflow.Transition("code", 1))

    def test_a_refused_home_cleanup_goes_to_the_owner(self):
        """#110: every workflow opening the home worktree escalates when its cleanup refuses it."""
        flows = {name: workflow.load(path) for name, path in workflow.discover(None).items()}
        with_home = {name: flow for name, flow in flows.items() if "home_worktree" in flow.nodes}
        self.assertEqual({"build"}, set(with_home))
        for name, flow in with_home.items():
            with self.subTest(workflow=name):
                self.assertEqual(workflow.Transition("escalate"), flow.nodes["home_cleanup"].on["red"])

    def test_the_shapings_end_with_publish_issues(self):
        for name in ("shape", "frame"):
            with self.subTest(workflow=name):
                flow = workflow.load(workflow.discover(None)[name])
                self.assertEqual(flow.family, "shaping")
                self.assertEqual(flow.nodes["publish"].target, ["publish_issues"])

    def test_refuses_an_unknown_key_with_its_line(self):
        error = self._refuse(MINIMAL.replace("    role: developer\n", "    role: developer\n    colour: red\n"))
        self.assertIn("unknown key 'colour'", error.message)
        self.assertEqual(error.line, 8)

    def test_refuses_an_unknown_key_in_the_header(self):
        self.assertIn("unknown key 'foo'", self._refuse("foo: 1\n" + MINIMAL).message)

    def test_refuses_an_unknown_target_node(self):
        error = self._refuse(MINIMAL.replace("done: proof", "done: nowhere"))
        self.assertIn("unknown target node 'nowhere'", error.message)
        self.assertEqual(error.line, 9)

    def test_refuses_an_unreachable_node(self):
        error = self._refuse(MINIMAL + "  orphan:\n    action: merge\n")
        self.assertIn("unreachable", error.message)
        self.assertEqual(error.line, 18)

    def test_refuses_a_missing_start(self):
        self.assertIn("start", self._refuse(MINIMAL.replace("start: code\n", "")).message)

    def test_refuses_a_nonexistent_start(self):
        self.assertIn("start node 'ghost'", self._refuse(MINIMAL.replace("start: code", "start: ghost")).message)

    def test_refuses_an_unknown_role(self):
        self.assertIn("unknown role 'wizard'", self._refuse(MINIMAL.replace("developer", "wizard")).message)

    def test_refuses_an_unknown_action(self):
        self.assertIn("unknown action 'fly'", self._refuse(MINIMAL.replace("action: proof", "action: fly")).message)

    def test_refuses_a_node_without_a_kind_key(self):
        error = self._refuse(MINIMAL.replace("    role: developer\n", "    prompt: hi\n"))
        self.assertIn("exactly one", error.message)

    def test_refuses_a_node_with_two_kind_keys(self):
        error = self._refuse(MINIMAL.replace("    role: developer\n", "    role: developer\n    gate: plan\n"))
        self.assertIn("exactly one", error.message)

    def test_refuses_a_parallel_branch_with_on(self):
        text = MINIMAL.replace("done: proof", "done: both") + (
            "  both:\n    parallel:\n      - left\n    on:\n      ok: done\n"
            "  left:\n    action: merge\n    on:\n      ok: done\n"
        )
        error = self._refuse(text)
        self.assertIn("cannot have 'on'", error.message)

    def test_accepts_a_parallel_whose_branches_have_no_on(self):
        text = MINIMAL.replace("done: proof", "done: both") + (
            "  both:\n    parallel:\n      - left\n      - right\n    on:\n      ok: proof\n"
            "  left:\n    action: merge\n  right:\n    role: reviewer\n"
        )
        flow = _validate(text)
        self.assertEqual(flow.nodes["both"].target, ["left", "right"])

    def test_refuses_a_non_integer_max(self):
        self.assertIn("max", self._refuse(MINIMAL.replace("max: 2", "max: many")).message)

    def test_refuses_a_malformed_yaml_with_its_line(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.yaml"
            path.write_text("name: x\nnodes: {a: 1}\n", encoding="utf-8")
            with self.assertRaises(WorkflowError) as caught:
                workflow.load(path)
        self.assertEqual(caught.exception.line, 2)

    def test_a_project_workflow_replaces_the_built_in_one_of_same_name(self):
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




class TestLayers(unittest.TestCase):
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

    def test_the_machine_replaces_the_plugin(self):
        """A `build.yaml` of the machine wins over the plugin one."""
        mine = self._put(self.home / "workflows")
        self.assertEqual(workflow.discover(str(self.other))["build"], mine)

    def test_the_project_wins_over_both_and_the_machine_stays_for_the_others(self):
        """The project replaces the machine for itself only."""
        mine = self._put(self.home / "workflows")
        theirs = self._put(self.project / ".runwright" / "workflows")
        self.assertEqual(workflow.discover(str(self.project))["build"], theirs)
        self.assertEqual(workflow.discover(str(self.other))["build"], mine)

    def test_layered_says_who_replaces_whom(self):
        """`overrides` and `overridden_by` follow the order plugin < machine < project."""
        self._put(self.home / "workflows")
        self._put(self.project / ".runwright" / "workflows")
        builds = [f for f in workflow.layered(str(self.project)) if f.name == "build"]
        self.assertEqual([(f.layer, f.overrides, f.overridden_by) for f in builds], [
            ("plugin", [], "project"), ("machine", ["plugin"], "project"),
            ("project", ["plugin", "machine"], None)])

    def test_home_as_the_current_folder_is_not_a_project(self):
        """A folder whose `.runwright/workflows` is the machine one adds no project layer."""
        self._put(self.home / "workflows")
        link = Path(self._tmp.name) / "fake"
        link.mkdir()
        (link / ".runwright").symlink_to(self.home)
        self.assertEqual({f.layer for f in workflow.layered(str(link)) if f.name == "build"}, {"plugin", "machine"})

    def test_c5_without_a_machine_folder_discover_returns_plugin_and_project(self):
        """No `<home>/workflows/`: the same result as before the layer, and no folder created."""
        (self.home / "workflows").rmdir()
        mine = self._put(self.project / ".runwright" / "workflows", "mine")
        found = workflow.discover(str(self.project))
        self.assertEqual(found, {**workflow._yaml_files(workflow.BUILTIN_DIR), "mine": mine})
        self.assertFalse((self.home / "workflows").exists())


if __name__ == "__main__":
    unittest.main()
