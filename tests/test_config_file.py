"""Tests of the commented config file (#196): all the settings of the defaults, active only if given, for a project and
for the machine. Never the real `~/.runwright`: `RUNWRIGHT_HOME` is a temporary folder."""

import contextlib
import io
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from runwright import cli, config_file, effective, machine
from runwright.config import plugin_root
from tests.test_launch import make_ports

DEFAULTS = (plugin_root() / "config" / "default.toml").read_text(encoding="utf-8")

ORCHARD = """\
# The config of Orchard.
project = "acme/orchard-specs"

[[repos]]
name = "specs"
path = "/work/orchard-specs"
role = "home"

[[repos]]
name = "api"
path = "/work/orchard-api"

[proof]
command = "make test"

[roles.reviewer]
model = "opus"
"""


class _TemporaryFolders(unittest.TestCase):
    """A machine and a project in temporary folders."""

    def setUp(self):
        self.home = self._folder()
        self.project = self._folder()
        patcher = mock.patch.dict(os.environ, {"RUNWRIGHT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def write_project_config(self, text: str) -> Path:
        path = self.project / ".runwright" / "config.toml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class ScenarioTest(_TemporaryFolders):
    def test_c1_a_new_project_keeps_its_active_lines_and_receives_each_project_setting_commented(self):
        active = 'project = "acme/app"\n\n[proof]\ncommand = "make test"\n\n[philosophy]\nsets = ["tdd"]\n'
        path = self.write_project_config(active)
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["config", "--complete", "--project-dir", str(self.project)])
        text = path.read_text(encoding="utf-8")
        self.assertEqual(0, code)
        self.assertEqual(tomllib.loads(active), tomllib.loads(text))
        self.assertIn("# lanes = 2                      # live runs of the family per project\n", text)
        self.assertIn("# [roles.developer]\n", text)
        self.assertIn('# [workers]\n# permission_mode = "bypassPermissions"   # ', text)
        self.assertNotIn("machine_lanes = 10", text)
        self.assertNotIn("[dashboard]", text)
        self.assertNotIn("[bridge]", text)

    def test_c2_setup_writes_the_machine_file_when_missing(self):
        report = self.setup_machine()
        path = self.home / "config.toml"
        text = path.read_text(encoding="utf-8")
        self.assertIn(f"{path}: created, every setting commented", report)
        self.assertTrue(text.startswith(config_file.MACHINE_PREAMBLE), text)
        self.assertEqual({}, tomllib.loads(text))
        self.assertIn("# machine_lanes = 10", text)
        self.assertIn("# [dashboard]\n", text)
        self.assertRegex(text, r'\n# \[bridge\]\n# terminal = "" +# the terminal application .*\n# +# bridge in: .*\n# +# \(Terminal')

    def test_c2_setup_leaves_an_existing_file_intact(self):
        path = self.home / "config.toml"
        path.write_bytes(b'[projects.app]\r\nproject = "acme/app"')
        os.utime(path, ns=(0, 0))
        report = self.setup_machine()
        self.assertEqual((b'[projects.app]\r\nproject = "acme/app"', 0), (path.read_bytes(), path.stat().st_mtime_ns))
        self.assertIn(f"{path}: already there (left untouched; `runwright config --complete --machine` adds what it "
                      "lacks)", report)

    def setup_machine(self) -> list[str]:
        ports, config = make_ports()
        self.addCleanup(ports.store.close)
        return machine.setup(ports, config, launcher=self.project / "bin" / "runwright", path_env="")

    def test_c3_the_effective_config_does_not_change(self):
        path = self.write_project_config(ORCHARD)
        before = effective.layered(str(self.project), None)
        config_file.complete(path, "project")
        self.assertEqual(before, effective.layered(str(self.project), None))

    def test_c4_the_orchard_file_is_completed_only_once(self):
        path = self.write_project_config(ORCHARD)
        config_file.complete(path, "project")
        completed = path.read_text(encoding="utf-8")
        self.assertEqual(f"{path}: already complete", config_file.complete(path, "project"))
        self.assertEqual(completed, path.read_text(encoding="utf-8"))
        self.assertEqual(tomllib.loads(ORCHARD), tomllib.loads(completed))


class CompletedTest(_TemporaryFolders):
    def test_c3_the_read_values_do_not_change(self):
        for text in ("", ORCHARD):
            result, added = config_file.completed(text, "project")
            self.assertGreater(added, 0)
            self.assertEqual(tomllib.loads(text), tomllib.loads(result))

    def test_c3_nothing_is_inserted_inside_a_multiline_value(self):
        text = 'note = """\n[ci]\n# end"""\n\n[charters.captain]\nnever = [\n"a",\n]'
        result, _ = config_file.completed(text, "project")
        self.assertEqual(tomllib.loads(text), tomllib.loads(result))

    def test_c3_an_active_table_receives_its_settings_in_their_place(self):
        result, _ = config_file.completed('[trust]\ndefault = "full"\n\n[proof]\ncommand = "make test"\n', "project")
        self.assertTrue(result.startswith("# max_exchange_rounds = 3"), result)
        self.assertIn('[trust]\ndefault = "full"\n\n[proof]\n', result)
        self.assertIn("\n# [trust.full] ", result)
        self.assertNotIn("# [trust] ", result)


class ExistingFileTest(unittest.TestCase):
    def setUp(self):
        self.completed = config_file.completed

    def test_c4_each_original_line_stays_in_order(self):
        result, _ = self.completed(ORCHARD, "project")
        remaining = iter(result.splitlines())
        self.assertTrue(all(line in remaining for line in ORCHARD.splitlines()), result)

    def test_c4_each_project_setting_is_present_commented(self):
        result, _ = self.completed(ORCHARD, "project")
        project, _ = self.completed("", "project")
        for line in project.splitlines():
            if line and not line.startswith(("# [", '# model = "sonnet"', '# command = ""')):
                self.assertIn(f"{line}\n", result)
        reviewer = result.split("\n[roles.reviewer]\n")[1].split("\n\n")[0]
        for key in ("skill", "cli", "results", "writes"):
            self.assertIn(f"\n# {key} = ", f"\n{reviewer}")
        self.assertNotIn("# [roles.reviewer]", result)
        self.assertIn("\n# [roles.product]\n", result)

    def test_c4_running_again_adds_nothing(self):
        for level in ("project", "machine"):
            for text in ("", ORCHARD, '# [runs]\nproject = "acme/app"\n', 'note = """\n[ci]\n# end"""\n'):
                once, _ = self.completed(text, level)
                self.assertEqual((once, 0), self.completed(once, level), f"{level}: {text!r}")

    def test_a_key_commented_under_another_value_or_comment_is_not_missing(self):
        complete, _ = self.completed("", "machine")
        for before, after in (("# lanes = 2                      # live runs of the family per project", "# lanes = 7 # mine"),
                              ('# "ready.Bug"            = "heal"', '#"ready.Bug" = "build"'),
                              ('# default = "review"  ', '# default = "full"  ')):
            self.assertIn(before, complete)
            text = complete.replace(before, after, 1)
            self.assertEqual((text, 0), self.completed(text, "machine"), after)

    def test_the_same_key_commented_in_another_table_or_indented_does_not_count(self):
        for text in ('# [dashboard]\n# default = "full"\n', '[trust]\n#   default = "full"\n'):
            result, _ = self.completed(text, "project")
            self.assertIn('# default = "review"', result, text)

    def test_c4_an_old_flat_capacity_counts_as_given(self):
        result, _ = self.completed("[capacity]\nlanes = 3\n", "project")
        self.assertNotIn("# [capacity.building]", result)
        self.assertIn("# [capacity.shaping]", result)


class CompleteCommandTest(_TemporaryFolders):
    def call(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["config", *argv, "--project-dir", str(self.project)], wiring=self.fail)
        return code, out.getvalue(), err.getvalue()

    def test_c1_says_what_it_added_then_that_the_file_is_complete(self):
        path = self.write_project_config('project = "acme/app"\n').resolve()
        code, out, _ = self.call("--complete")
        self.assertEqual(0, code)
        self.assertRegex(out, rf"{path.name}: \d+ settings added, commented\n$")
        self.assertRegex(self.call("--complete")[1], r"config\.toml: already complete\n$")

    def test_c4_completes_the_machine_file_even_when_absent(self):
        code, out, _ = self.call("--complete", "--machine")
        self.assertEqual(0, code)
        self.assertIn(f"{self.home / 'config.toml'}: ", out)
        self.assertIn("# machine_lanes = 10", (self.home / "config.toml").read_text(encoding="utf-8"))

    def test_refuses_a_project_without_config(self):
        code, _, err = self.call("--complete")
        self.assertEqual((1, f"error: no .runwright/config.toml in {self.project}: run /runwright:init-project first\n"),
                         (code, err))

    def test_refuses_an_unreadable_config_without_touching_it(self):
        path = self.write_project_config("project =\n")
        code, _, err = self.call("--complete")
        self.assertEqual(1, code)
        self.assertIn("error: unreadable ", err)
        self.assertEqual("project =\n", path.read_text(encoding="utf-8"))

    def test_refuses_issue_with_complete_and_machine_with_effective(self):
        self.assertEqual("error: --issue goes with --effective\n", self.call("--complete", "--issue", "5")[2])
        self.assertEqual("error: --machine goes with --complete\n", self.call("--effective", "--machine")[2])


class DefaultsDriftTest(unittest.TestCase):
    """The template comes from the defaults themselves: uncommented in full, it gives them back."""

    def test_the_uncommented_machine_rendering_gives_all_the_defaults_back(self):
        text, _ = config_file.completed("", "machine")
        self.assertEqual(tomllib.loads(DEFAULTS), tomllib.loads(_uncommented(text.removeprefix(config_file.MACHINE_PREAMBLE))))

    def test_each_machine_only_setting_exists_in_the_defaults(self):
        for dotted in config_file.MACHINE_ONLY:
            table = tomllib.loads(DEFAULTS)
            for key in dotted.split("."):
                self.assertIn(key, table, dotted)
                table = table[key]


def _uncommented(text: str) -> str:
    return "\n".join(line.removeprefix("# ") for line in text.splitlines())


if __name__ == "__main__":
    unittest.main()
