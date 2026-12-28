"""Shape light (#180): the second plugin of the marketplace, which frames in a Claude cloud session (ADR 0005)."""

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from runwright import commands, drafts
from tests import PLUGIN

ROOT = Path(__file__).resolve().parent.parent
SHAPE = ROOT / "plugins" / "runwright-shape"
MANIFEST = SHAPE / ".claude-plugin" / "plugin.json"
SKILL = SHAPE / "skills" / "shape-light" / "SKILL.md"
# each link of the plugin and what it points to in the main plugin; `bin` is `cli` there: claude.ai refuses a plugin with
# `bin/`
LINKS = {"cli": "bin", **{name: name for name in ("runwright", "config", "skills/product",
                                                  "skills/architect")}}
CLOUD_PYTHON = (3, 11)
CLOUD_INTERPRETER = "python3.11"


def _real_files(folder: Path) -> set[Path]:
    """The files of the folder that go through no symbolic link."""
    return {Path(parent) / name for parent, _, names in os.walk(folder) for name in names
            if not (Path(parent) / name).is_symlink()}


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def _shipped_method(role: str) -> Path:
    return PLUGIN / "skills" / role / "method.md"


def _step(name: str) -> str:
    """The text of a step of the skill, from its heading to the next."""
    steps = SKILL.read_text(encoding="utf-8").split("## Steps", 1)[1]
    [step] = [step for step in re.split(r"(?m)^(?=\d\. \*\*)", steps) if re.match(rf"\d\. \*\*{name}\*\*", step)]
    return step


def _skill_command() -> str:
    """The line of the skill that runs the resolver."""
    [command] = [line for line in SKILL.read_text(encoding="utf-8").splitlines() if " instructions --role " in line]
    return command


class PluginTest(unittest.TestCase):
    def test_the_marketplace_lists_the_plugin_in_its_own_folder(self):
        marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
        sources = {plugin["name"]: plugin["source"] for plugin in marketplace["plugins"]}
        self.assertEqual("./plugins/runwright-shape", sources.get("runwright-shape"))

    def test_the_manifest_has_no_version_each_commit_is_one(self):
        manifest = json.loads(MANIFEST.read_text())
        self.assertEqual("runwright-shape", manifest["name"])
        self.assertNotIn("version", manifest)

    def test_each_shared_file_is_a_relative_link_to_the_main_plugin_one(self):
        for link, target in LINKS.items():
            with self.subTest(link=link):
                self.assertTrue((SHAPE / link).is_symlink())
                self.assertFalse(os.path.isabs(os.readlink(SHAPE / link)))
                self.assertEqual(PLUGIN / target, (SHAPE / link).resolve())

    def test_the_plugin_has_no_bin_folder_which_claude_ai_refuses(self):
        self.assertFalse((SHAPE / "bin").exists())

    def test_the_only_files_of_the_plugin_are_its_manifest_and_skill(self):
        self.assertEqual({MANIFEST, SKILL}, _real_files(SHAPE))

    def test_the_skill_is_the_command_runwright_shape_shape_light(self):
        [command] = commands.slash_commands(SHAPE / "skills")
        self.assertEqual("shape-light", command["name"])
        self.assertTrue(command["usage"].startswith("/runwright-shape:shape-light"), command["usage"])
        self.assertEqual(1, len(command["examples"]))


class ResolverTestCase(unittest.TestCase):
    """The resolver run by the `cli` of the plugin, from a project, with a new and empty `RUNWRIGHT_HOME`."""

    def setUp(self):
        self.project, self.home = self.folder(), self.folder()

    def folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).resolve()

    def instructions(self, role: str) -> str:
        done = self.runwright("instructions", "--role", role)
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        return done.stdout

    def runwright(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SHAPE / "cli" / "runwright"), *arguments], cwd=self.project,
                              env={**os.environ, "RUNWRIGHT_HOME": str(self.home)}, capture_output=True, text=True)


class ProjectLayersTest(ResolverTestCase):
    def setUp(self):
        super().setUp()
        self.override = _write(self.project, ".runwright/roles/product.override.md", "project way of framing")
        self.extend = _write(self.project, ".runwright/roles/architect.extend.md", "project way of advising")

    def test_the_project_override_replaces_the_plugin_method(self):
        _write(self.project, ".runwright/config.toml", "")
        output = self.instructions("product")
        self.assertIn(f"- method (project override): {self.override}", output)
        self.assertNotIn(str(_shipped_method("product")), output)

    def test_the_project_extend_is_read_after_the_plugin_method_with_precedence(self):
        _write(self.project, ".runwright/config.toml", "")
        self.assertIn(f"- method (plugin): {_shipped_method('architect')}\n"
                      f"- extend (project): {self.extend}\n"
                      "Precedence: ", self.instructions("architect"))

    def test_without_a_project_config_the_plugin_alone_applies_and_nothing_is_missing(self):
        for role in ("product", "architect"):
            with self.subTest(role=role):
                output = self.instructions(role)
                self.assertIn(f"Read your method before you start: {_shipped_method(role)}", output)
                self.assertNotIn("philosophy", output)
                self.assertNotIn("### Rule ", output)
                self.assertNotIn(str(self.project), output)
                self.assertNotIn("missing", output.lower())


class MachineLayerTest(ResolverTestCase):
    """The command as the skill writes it, run where a machine layer exists."""

    def setUp(self):
        super().setUp()
        _write(self.project, ".runwright/config.toml", "")
        self.machine = _write(self.home, "roles/product.extend.md", "machine way of framing")

    def test_the_skill_command_reads_no_machine_file(self):
        self.assertIn(str(self.machine), self.instructions("product"), "the machine layer is there to be hidden")
        command = _skill_command().replace("<root>", str(SHAPE)).replace("<role>", "product")
        done = subprocess.run(command, shell=True, cwd=self.project, capture_output=True, text=True,
                              env={**os.environ, "RUNWRIGHT_HOME": str(self.home), "TMPDIR": str(self.folder())})
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        self.assertIn(str(_shipped_method("product")), done.stdout)
        self.assertNotIn(str(self.machine), done.stdout)

    def test_the_skill_first_says_that_only_the_project_layers_apply(self):
        body = SKILL.read_text(encoding="utf-8")
        self.assertIn('Say this first, once: "Only the project\'s layers apply in the cloud."', body)
        self.assertTrue(_skill_command().startswith('RUNWRIGHT_HOME="$(mktemp -d)" '), _skill_command())


class DraftsCommandTest(ResolverTestCase):
    def drafts(self, content: str) -> subprocess.CompletedProcess:
        file = _write(self.folder(), "drafts.json", content)
        return self.runwright("drafts", "--repo", "acme/app", "--drafts", str(file))

    def test_the_command_returns_the_issues_as_json_without_database_or_github(self):
        _write(self.project, ".runwright/config.toml", "")
        done = self.drafts(json.dumps([{"key": "a", "title": "Prepare the café", "size": "small"}]))
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        self.assertIn("Prepare the café", done.stdout)
        printed = json.loads(done.stdout)
        self.assertTrue(printed["runwright"])
        self.assertEqual([{"field": "Runwright Size", "value": "small"}], [issue["size"] for issue in printed["issues"]])
        self.assertEqual([], list(self.home.iterdir()))

    def test_the_capability_labels_to_create_are_printed_when_the_project_declares_the_prefix(self):
        _write(self.project, ".runwright/config.toml", '[backlog]\nlabel_prefixes = ["capability:"]\n')
        _write(self.project, "specs/capabilities/sharing.md", "x")
        done = self.drafts(json.dumps([{"key": "a", "title": "A"}]))
        self.assertEqual(["capability:sharing"], json.loads(done.stdout)["labels"])

    def test_no_labels_are_printed_without_a_project_config(self):
        done = self.drafts(json.dumps([{"key": "a", "title": "A"}]))
        self.assertEqual([], json.loads(done.stdout)["labels"])

    def test_without_a_project_config_the_command_says_so(self):
        done = self.drafts(json.dumps([{"key": "a", "title": "A"}]))
        self.assertFalse(json.loads(done.stdout)["runwright"])

    def test_a_file_without_drafts_and_a_cycle_are_refused(self):
        none = self.drafts("Specs only.")
        self.assertEqual(1, none.returncode)
        self.assertRegex(none.stderr, "error: no runwright-drafts block in .*drafts.json")
        loop = self.drafts(json.dumps([{"key": "a", "title": "A", "blocked_by": ["a"]}]))
        self.assertEqual((1, "error: circular dependency between drafts: a\n"), (loop.returncode, loop.stderr))


class FrameTest(unittest.TestCase):
    def test_specs_left_at_the_root_stop_the_shaping_before_anything_is_written(self):
        step = _step("Frame")
        stop = step.index("When the Specs line says shaping stops here, stop")
        self.assertLess(stop, step.index("Write each feature"))
        self.assertIn("write nothing", step)


class ScreensTest(unittest.TestCase):
    def test_the_screens_are_seen_after_framing_and_before_the_technical_advice(self):
        titles = re.findall(r"(?m)^\d\. \*\*(.+?)\*\*", SKILL.read_text(encoding="utf-8").split("## Steps", 1)[1])
        self.assertEqual(["Frame", "Screens", "Technical advice", "Go", "Publish"], titles)
        self.assertIn("follow the product's core, *The preview*", _step("Screens"))
        self.assertNotIn("/runwright-shape:ux", SKILL.read_text(encoding="utf-8"))

    def test_a_new_screen_has_its_mockup_then_its_captured_preview(self):
        step = _step("Screens")
        self.assertLess(step.index("greyscale low-fidelity mockup"), step.index("once the director agrees the frame"))
        self.assertIn("390 x 664", step)
        self.assertIn("desktop", step)

    def test_an_application_that_does_not_run_is_said_and_does_not_prevent_ready(self):
        step = _step("Screens")
        self.assertIn("say why, never work around it", step)
        self.assertIn("the mockup alone or `Preview: skipped`", step)
        self.assertIn("can still become ready", step)

    def test_the_go_puts_the_preview_in_the_draft_body(self):
        self.assertIn("`## Preview` section", _step("Go"))


class GoTest(unittest.TestCase):
    def test_the_pull_request_opens_in_rest_never_by_graphql(self):
        self.assertIn("gh api repos/<repo>/pulls -X POST", _step("Go"))
        self.assertNotRegex(SKILL.read_text(encoding="utf-8"), r"\bgh (pr|issue)\b")

    def test_the_shown_description_is_read_like_drafts(self):
        [description] = re.findall(r"(?s)````markdown\n(.*?)````", _step("Go"))
        [draft] = drafts.read(textwrap.dedent(description))
        self.assertEqual("specs/features/<slug>.md", draft["spec"])


class PublishTest(unittest.TestCase):
    def test_the_merge_is_checked_before_asking_for_the_issues(self):
        step = _step("Publish")
        self.assertLess(step.index("--jq '{merged, state}'"), step.index('cli/runwright" drafts --repo'))
        self.assertIn("If `merged` is false, create nothing", step)
        self.assertIn("closed without merge", step)

    def test_the_issue_format_comes_from_the_command_not_from_the_skill(self):
        step = _step("Publish")
        self.assertIn("you have no format of your own", step)
        for written_by_the_command in ("Spec:", "toml # runwright", "blob/main"):
            self.assertNotIn(written_by_the_command, step)

    def test_the_status_is_only_set_when_empty_and_the_fields_are_added(self):
        step = _step("Publish")
        self.assertIn("Set `status` only when that field has no value there", step)
        self.assertIn("issue-field-values -X POST", step)
        self.assertNotIn("-X PUT", step)

    def test_what_could_not_be_set_is_listed_for_the_director(self):
        step = _step("Publish")
        self.assertIn("goes on the by-hand list", step)
        self.assertIn("nothing is dropped silently", step)

    def test_publishing_again_takes_up_the_issues_found_by_title(self):
        step = _step("Publish")
        self.assertLess(step.index("Look for its exact title"), step.index("repos/<repo>/issues -X POST"))
        self.assertIn("Publishing again (an interrupted session) is this same step", step)
        self.assertIn("no new *Blocked by* links, and no status when it already has one", step)
        self.assertIn("Only the missing issues are created", step)

    def test_the_drafts_are_asked_with_an_empty_runwright_home(self):
        [command] = [line.strip() for line in _step("Publish").splitlines() if "cli/runwright" in line]
        self.assertTrue(command.startswith('RUNWRIGHT_HOME="$(mktemp -d)" '), command)


class CloudPythonTest(unittest.TestCase):
    def test_the_resolver_code_reads_with_the_python_of_a_cloud_session(self):
        for path in [PLUGIN / "bin" / "runwright", *sorted((PLUGIN / "runwright").rglob("*.py"))]:
            with self.subTest(path=str(path.relative_to(PLUGIN))):
                ast.parse(path.read_text(encoding="utf-8"), feature_version=CLOUD_PYTHON)

    @unittest.skipUnless(shutil.which(CLOUD_INTERPRETER), f"{CLOUD_INTERPRETER} is not installed")
    def test_every_module_imports_with_the_python_of_a_cloud_session(self):
        """Newer Pythons evaluate annotations lazily: a name missing from one only shows there (#227)."""
        modules = [".".join(path.relative_to(PLUGIN).with_suffix("").parts)
                   for path in sorted((PLUGIN / "runwright").rglob("*.py")) if path.stem not in ("__init__", "__main__")]
        script = "import importlib, sys\nfor name in sys.argv[1:]: importlib.import_module(name)"
        done = subprocess.run([CLOUD_INTERPRETER, "-c", script, *modules], cwd=PLUGIN, capture_output=True, text=True)
        self.assertEqual(0, done.returncode, done.stderr)


if __name__ == "__main__":
    unittest.main()
