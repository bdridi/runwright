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
from runwright.config import load_config, merge, plugin_root
from tests.test_launch import make_ports

DEFAULTS = (plugin_root() / "config" / "default.toml").read_text(encoding="utf-8")
EXAMPLE = tomllib.loads((plugin_root() / "config" / "example.toml").read_text(encoding="utf-8"))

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
        active = 'project = "acme/app"\n\n[proof]\ncommand = "make test"\n\n[ci]\nrequired = false\n'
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


class ExampleHarnessTest(_TemporaryFolders):
    """The machine's and a project's file carry, commented, the example harness attached to each role (#281)."""

    DEVELOPER = ('# rules = ["mainstay:rules/tdd", "mainstay:rules/clean-code", "mainstay:rules/ddd"]\n'
                 "#                                # the rules this role always reads")

    def test_a_project_file_and_the_machine_file_show_the_example_commented(self):
        """@setup-offers-the-harness-C4"""
        for level in ("project", "machine"):
            with self.subTest(level=level):
                text, _ = config_file.completed('project = "acme/app"\n' if level == "project" else "", level)
                self.assertIn(self.DEVELOPER, text)
                self.assertIn('# skills = ["mainstay:tdd", "mainstay:clean-code"]\n', text)
                self.assertNotIn("~/harness", text)

    def test_nothing_is_read_while_it_stays_commented(self):
        self.write_project_config('project = "acme/app"\n')
        config_file.complete(self.project / ".runwright" / "config.toml", "project")
        config_file.complete(self.home / "config.toml", "machine")
        for role in load_config(str(self.project))["roles"].values():
            self.assertEqual(([], []), (role["rules"], role["skills"]))

    def test_uncommenting_the_header_and_the_two_lines_of_a_role_attaches_the_example(self):
        text, _ = config_file.completed('project = "acme/app"\n', "project")
        before, header, after = text.partition("# [roles.developer]\n")
        block, following, rest = after.partition("# [roles.diagnoser]\n")
        for line in (EXAMPLE_LINE_RULES, 'skills = ["mainstay:tdd", "mainstay:clean-code"]'):
            self.assertEqual(1, block.count(f"# {line}\n"), line)
            block = block.replace(f"# {line}\n", f"{line}\n")
        attached = tomllib.loads(before + header.removeprefix("# ") + block + following + rest)
        self.assertEqual(EXAMPLE["roles"]["developer"], attached["roles"]["developer"])

    def test_an_existing_file_gains_the_example_once(self):
        path = self.write_project_config(ORCHARD)
        config_file.complete(path, "project")
        first = path.read_text(encoding="utf-8")
        self.assertIn('[roles.reviewer]\nmodel = "opus"\n', first)
        self.assertIn(f"# {EXAMPLE_LINE_RULES}\n", first)
        config_file.complete(path, "project")
        self.assertEqual(first, path.read_text(encoding="utf-8"))


EXAMPLE_LINE_RULES = 'rules = ["mainstay:rules/tdd", "mainstay:rules/clean-code", "mainstay:rules/ddd"]'


class AttachedRolesTest(_TemporaryFolders):
    """Which roles of a file itself name a rule or a skill (#329): none, and the roles are bare."""

    def attached(self, text: str) -> list[str]:
        path = self.home / "config.toml"
        path.write_text(text, encoding="utf-8")
        return config_file.attached_roles(path)

    def test_c2_a_file_that_names_nothing_leaves_the_roles_bare(self):
        """@setup-offers-the-harness-C2"""
        self.assertEqual([], config_file.attached_roles(self.home / "config.toml"))
        for text in ("", '# [roles.reviewer]\n# rules = ["r"]\n', "[roles.reviewer]\nrules = []\n",
                     '[roles.reviewer]\nskills = ""\nmodel = "opus"\n', '[agents.first-mate]\nrules = ["r"]\n'):
            with self.subTest(text=text):
                self.assertEqual([], self.attached(text))

    def test_c2_one_rule_or_one_skill_attaches_its_role(self):
        """@setup-offers-the-harness-C2"""
        for line in ('rules = ["r"]', 'rules = "r"', 'skills = ["s"]', 'skills = "s"'):
            with self.subTest(line=line):
                self.assertEqual(["reviewer"], self.attached(f"[roles.reviewer]\n{line}\n"))

    def test_c2_the_roles_come_in_the_order_of_the_file(self):
        """@setup-offers-the-harness-C2"""
        text = '[roles.reviewer]\nrules = ["r"]\n\n[roles.developer]\nskills = ["s"]\n'
        self.assertEqual(["reviewer", "developer"], self.attached(text))


class AttachExampleTest(_TemporaryFolders):
    """`attach_example` makes the example's lines of the five roles active (#329)."""

    ROLES = ["product", "architect", "developer", "diagnoser", "reviewer"]

    def test_c1_a_new_machine_file_has_its_14_lines_uncommented_and_no_other_changed(self):
        """@setup-offers-the-harness-C1"""
        path = self.home / "config.toml"
        config_file.complete(path, "machine")
        before = path.read_text(encoding="utf-8")
        self.assertEqual(self.ROLES, config_file.attach_example(path))
        after = path.read_text(encoding="utf-8")
        changed = [(old, new) for old, new in zip(before.split("\n"), after.split("\n"), strict=True) if old != new]
        self.assertEqual(14, len(changed), changed)
        for old, new in changed:
            self.assertEqual(old, f"# {new}")
        self.assertEqual(merge(tomllib.loads(before), config_file.example()), tomllib.loads(after))
        self.assertEqual([], config_file.add_missing(path, "machine"))

    def attach(self, text: str) -> str:
        """The text of a machine file once the example is attached to it, checked to hold the example's values."""
        path = self.home / "config.toml"
        path.write_bytes(text.encode("utf-8"))
        config_file.attach_example(path)
        result = path.read_bytes().decode("utf-8")
        self.assertEqual(merge(tomllib.loads(text), config_file.example()), tomllib.loads(result))
        return result

    def assert_refused(self, text: str, place: str) -> None:
        path = self.home / "config.toml"
        path.write_bytes(text.encode("utf-8"))
        with self.assertRaises(ValueError) as refusal:
            config_file.attach_example(path)
        self.assertEqual(f"{place} has no place in the present form of {path}", str(refusal.exception))
        self.assertEqual(text.encode("utf-8"), path.read_bytes())

    def test_c4_an_older_file_gets_the_plugin_s_lines_and_keeps_its_old_ones(self):
        """@setup-offers-the-harness-C4"""
        older = config_file.completed("", "machine")[0].replace("mainstay:rules/", "~/harness/kit/rules/")
        result = self.attach(older).split("\n")
        old_lines = [line for line in older.split("\n") if "~/harness/kit" in line]
        self.assertEqual(old_lines, [line for line in result if "~/harness/kit" in line])
        self.assertTrue(all(line.startswith("# ") for line in old_lines))
        self.assertIn("[roles.developer]", result)

    def test_c4_a_line_goes_under_the_active_header_of_its_role(self):
        """@setup-offers-the-harness-C4"""
        result = self.attach('[roles.reviewer]\nmodel = "opus"\n')
        self.assertEqual(1, result.count("[roles.reviewer]\n"))
        self.assertIn('[roles.reviewer]\nrules = ["mainstay:rules/tdd", ', result)

    def test_c4_an_empty_active_line_is_replaced_and_keeps_its_comment(self):
        """@setup-offers-the-harness-C4"""
        result = self.attach("[roles.reviewer]\nrules = []  # mine\n")
        self.assertIn('rules = ["mainstay:rules/tdd", "mainstay:rules/clean-code", "mainstay:rules/ddd"]  # mine\n',
                      result)
        self.assertEqual(1, result.count("# mine"))

    def test_c4_a_file_with_no_role_table_gets_them_at_its_end(self):
        """@setup-offers-the-harness-C4"""
        text = '[projects.app]\nproject = "acme/app"\npath = "/work/app"\n'
        result = self.attach(text)
        self.assertTrue(result.startswith(text + "\n[roles.product]\n"), result)

    def test_c4_crlf_ends_are_kept(self):
        """@setup-offers-the-harness-C4"""
        older = config_file.completed("", "machine")[0].replace("\n", "\r\n")
        for text in (older, '[roles.reviewer]\r\nmodel = "opus"\r\n'):
            with self.subTest(text=text[:20]):
                result = self.attach(text)
                self.assertEqual(result.count("\n"), result.count("\r\n"))

    def test_c4_a_u_2028_inside_a_comment_cuts_no_line(self):
        """@setup-offers-the-harness-C4"""
        comment = "# a note\u2028# [roles.developer]\n"
        self.assertTrue(self.attach(comment).startswith(comment))

    def test_c4_a_form_with_no_place_for_a_line_is_refused_and_left_as_it_is(self):
        """@setup-offers-the-harness-C4"""
        self.assert_refused('roles = { product = { model = "x" } }\n', "[roles.product] rules")
        self.assert_refused('roles.developer.model = "x"\n', "[roles.developer] rules")
        self.assert_refused('# [roles.product]\nmodel = "x"\n', "[roles.product] rules")

    def test_c4_a_read_only_file_is_left_as_it_is(self):
        """@setup-offers-the-harness-C4"""
        path = self.home / "config.toml"
        path.write_text("", encoding="utf-8")
        path.chmod(0o444)
        with self.assertRaisesRegex(OSError, "is read-only"):
            config_file.attach_example(path)
        self.assertEqual(b"", path.read_bytes())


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

    def test_a_commented_table_receives_its_missing_settings_under_its_own_header(self):
        text = ('project = "acme/app"\n\n'
                '# [roles.product]\n# skill = "product"\n# cli = "claude"\n# model = "opus"\n'
                '# results = ["done", "revise", "blocked"]\n# writes = "specs and issue drafts, never code"\n\n'
                '# [branches]\n# "*" = "feat"\n')
        result, _ = config_file.completed(text, "project")
        self.assertEqual(1, result.count("# [roles.product]\n"), result)
        expected = merge(tomllib.loads(DEFAULTS), EXAMPLE)["roles"]["product"]
        self.assertEqual(expected, tomllib.loads(_uncommented(result))["roles"]["product"])

    def test_a_second_run_leaves_the_commented_table_under_one_header(self):
        once, _ = config_file.completed('# [roles.product]\n# model = "opus"\n', "project")
        twice, added = config_file.completed(once, "project")
        self.assertEqual((once, 0, 1), (twice, added, twice.count("# [roles.product]\n")))

    def test_a_commented_table_without_settings_receives_them_under_its_header(self):
        text = '# [roles.product]\n\n# [branches]\n# "*" = "feat"\n'
        result, _ = config_file.completed(text, "project")
        self.assertEqual(1, result.count("# [roles.product]\n"), result)
        self.assertIn("# [roles.product]\n# skill = ", result)

    def test_a_commented_table_receives_its_settings_after_its_last_one_and_what_explains_it(self):
        block = ('# [roles.product]\n# skill = "product"\n# model = "opus"\n'
                 '#                                # why this model\n')
        result, _ = config_file.completed(block + '\n# a note of mine\n', "project")
        self.assertTrue(result.startswith("# max_exchange_rounds"), result)
        self.assertRegex(result.partition(block)[2], r"\A# \w+ = ")

    def test_a_commented_table_ends_at_an_active_line(self):
        text = '# [roles.product]\n# skill = "product"\n[ci]\nrequired = false\n# timeout = 3\n'
        result, _ = config_file.completed(text, "project")
        self.assertRegex(result, r'# skill = "product"\n# cli = ')

    def test_a_value_wrapped_over_several_commented_lines_is_not_cut(self):
        wrapped = '# [roles.product]\n# results = [\n# "done",\n# "blocked",\n# ]\n'
        result, _ = config_file.completed(wrapped, "project")
        self.assertRegex(result.partition(wrapped)[2], r"\A# \w+ = ")
        self.assertEqual(["done", "blocked"], tomllib.loads(_uncommented(result))["roles"]["product"]["results"])

    def test_a_table_both_commented_and_active_receives_its_settings_in_the_active_one(self):
        commented = '# [roles.reviewer]\n# model = "haiku"\n\n'
        result, _ = config_file.completed(commented + '[roles.reviewer]\nmodel = "opus"\n', "project")
        self.assertTrue(result.partition(commented)[2].startswith('[roles.reviewer]\nmodel = "opus"\n# '), result)
        self.assertEqual(1, result.count("\n[roles.reviewer]\n"), result)

    def test_a_commented_header_inside_a_multiline_value_receives_nothing(self):
        text = 'note = """\n# [roles.product]\n"""\n'
        result, _ = config_file.completed(text, "project")
        self.assertEqual(tomllib.loads(text), tomllib.loads(result))


class WriteValueTest(_TemporaryFolders):
    """`write_value` on what a director really keeps: the line changes, every other byte stays."""

    def setUp(self):
        super().setUp()
        self.path = self.home / "config.toml"

    def written(self, before: str, value: str = "iTerm2") -> str:
        self.path.write_bytes(before.encode("utf-8"))
        config_file.write_value(self.path, "bridge", "terminal", value)
        after = self.path.read_bytes().decode("utf-8")
        self.assertEqual(tomllib.loads(after)["bridge"]["terminal"], value)
        return after

    def refused(self, before: str) -> None:
        self.path.write_bytes(before.encode("utf-8"))
        with self.assertRaises(ValueError):
            config_file.write_value(self.path, "bridge", "terminal", "iTerm2")
        self.assertEqual((self.path.read_bytes().decode("utf-8"), os.listdir(self.home)), (before, ["config.toml"]))

    def test_c4_a_file_without_the_table_gains_it_at_the_end(self):
        for before in ("[monitor]\n# mine\nslow = 3\n", '[projects.app]\npath = """\n[bridge]\n"""\n', "# only a comment\n"):
            self.assertEqual(self.written(before), f'{before}\n[bridge]\nterminal = "iTerm2"\n')
        self.assertEqual(self.written(""), '[bridge]\nterminal = "iTerm2"\n')
        self.assertEqual(self.written("a = 1"), 'a = 1\n\n[bridge]\nterminal = "iTerm2"\n')

    def test_c4_an_active_table_without_the_key_gains_the_line_under_its_header(self):
        self.assertEqual(self.written("[bridge]  # mine\n\n[monitor]\nslow = 3\n"),
                         '[bridge]  # mine\nterminal = "iTerm2"\n\n[monitor]\nslow = 3\n')
        self.assertEqual(self.written("  [ bridge ]"), '  [ bridge ]\nterminal = "iTerm2"\n')

    def test_c4_an_active_key_is_replaced_its_comment_kept(self):
        for line, expected in (('terminal = "Terminal"', 'terminal = "iTerm2"'),
                               ("  terminal='a # \"b\"'\t# mine = \"x\"", '  terminal="iTerm2"\t# mine = "x"'),
                               ('"terminal" = "Wez\\"Term"# mine', '"terminal" = "iTerm2"# mine'),
                               ('terminal = """\nTerminal"""  # x', 'terminal = "iTerm2"  # x')):
            with self.subTest(line=line):
                around = "[bridge]\n# terminal = \"\"\n{}\nother = 1\n[monitor]\nterminal = 2\n"
                self.assertEqual(self.written(around.format(line)), around.format(expected))
        self.assertEqual(self.written('[bridge]\nterminal = "Terminal"'), '[bridge]\nterminal = "iTerm2"')

    def test_c4_a_dotted_key_is_replaced_where_it_is(self):
        self.assertEqual(self.written('bridge.terminal = "Terminal"  # mine\n[monitor]\nslow = 3\n'),
                         'bridge.terminal = "iTerm2"  # mine\n[monitor]\nslow = 3\n')

    def test_c4_a_commented_table_stays_a_comment(self):
        self.path.write_text(config_file.completed("", "machine")[0], encoding="utf-8")
        before = self.path.read_text(encoding="utf-8")
        self.assertEqual(self.written(before), f'{before}\n[bridge]\nterminal = "iTerm2"\n')
        self.assertTrue(config_file.complete(self.path, "machine").endswith("already complete"))

    def test_c4_the_line_ends_of_the_file_are_kept(self):
        self.assertEqual(self.written("[monitor]\r\nslow = 3\r\n"),
                         '[monitor]\r\nslow = 3\r\n\r\n[bridge]\r\nterminal = "iTerm2"\r\n')
        self.assertEqual(self.written('[bridge]\r\nterminal = ""\r\n'), '[bridge]\r\nterminal = "iTerm2"\r\n')
        self.assertEqual(self.written("[bridge]\r\n[monitor]\r\n"), '[bridge]\r\nterminal = "iTerm2"\r\n[monitor]\r\n')

    def test_a_separator_in_a_comment_does_not_make_a_table(self):
        before = "# a\u2028[bridge]\u2028terminal = 1\n"
        self.assertEqual(self.written(before), f'{before}\n[bridge]\nterminal = "iTerm2"\n')

    def test_a_value_is_written_whatever_it_holds(self):
        for value in ('a"b\\c', "zoé", "# no comment", "a\nb"):
            self.written('[bridge]\nterminal = "Terminal"  # mine\n', value)

    def test_a_form_that_leaves_no_place_writes_nothing(self):
        for before in ('bridge = { terminal = "Terminal" }\n', "bridge = {}\n", "bridge.width = 3\n", 'bridge = "x"\n',
                       "[[bridge]]\nwidth = 3\n", "[bridge.terminal]\nname = 1\n"):
            with self.subTest(before=before):
                self.refused(before)

    def test_a_file_that_is_not_valid_is_left_as_it_is(self):
        for before in ("[bridge]\n[bridge]\n", "[bridge]\nterminal =\n", '[bridge]\nterminal = "a"\nterminal = "b"\n'):
            with self.subTest(before=before):
                self.refused(before)

    def test_the_permissions_and_the_link_of_the_file_stay(self):
        kept = self.project / "dotfiles.toml"
        kept.write_text("[monitor]\n")
        kept.chmod(0o600)
        self.path.symlink_to(kept)
        config_file.write_value(self.path, "bridge", "terminal", "iTerm2")
        self.assertTrue(self.path.is_symlink())
        self.assertIn('terminal = "iTerm2"', kept.read_text())
        self.assertEqual(kept.stat().st_mode & 0o777, 0o600)
        self.assertEqual((os.listdir(self.home), os.listdir(self.project)), (["config.toml"], ["dotfiles.toml"]))

    def test_a_private_file_is_never_readable_by_others_meanwhile(self):
        self.path.write_text("[monitor]\n")
        self.path.chmod(0o600)
        modes = []

        def seen(source, target):
            modes.extend(path.stat().st_mode & 0o777 for path in self.home.iterdir())

        with mock.patch("runwright.config_file.shutil.copymode", side_effect=seen):
            config_file.write_value(self.path, "bridge", "terminal", "iTerm2")
        self.assertEqual(modes, [0o600, 0o600])

    def test_a_file_the_director_made_read_only_stays_as_it_is(self):
        self.path.write_text("[monitor]\n")
        self.path.chmod(0o400)
        with mock.patch("runwright.config_file.os.access", return_value=False), self.assertRaises(PermissionError):
            config_file.write_value(self.path, "bridge", "terminal", "iTerm2")
        self.assertEqual((self.path.read_text(), os.listdir(self.home)), ("[monitor]\n", ["config.toml"]))

    def test_the_same_value_does_not_touch_the_file(self):
        self.written('[bridge]\nterminal = "iTerm2"\n')
        os.utime(self.path, ns=(0, 0))
        config_file.write_value(self.path, "bridge", "terminal", "iTerm2")
        self.assertEqual(self.path.stat().st_mtime_ns, 0)

    def test_a_file_cut_while_it_is_written_stays_whole(self):
        self.path.write_text("[monitor]\n")
        with mock.patch("runwright.config_file.os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            config_file.write_value(self.path, "bridge", "terminal", "iTerm2")
        self.assertEqual((self.path.read_text(), os.listdir(self.home)), ("[monitor]\n", ["config.toml"]))

    def test_only_the_file_itself_says_whether_the_setting_is_given(self):
        for text, given in (("", False), ('# [bridge]\n# terminal = ""\n', False), ("[bridge]\n", False),
                            ('[bridge]\nterminal = ""\n', True), ('bridge.terminal = "x"\n', True)):
            self.path.write_text(text)
            self.assertEqual(config_file.is_set(self.path, "bridge", "terminal"), given, text)
        self.path.unlink()
        self.assertFalse(config_file.is_set(self.path, "bridge", "terminal"))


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
    """The template comes from the defaults themselves: uncommented in full, it gives them back, with the rules and
    skills of the example harness in place of the empty ones."""

    def test_the_uncommented_machine_rendering_gives_the_defaults_and_the_example_back(self):
        text, _ = config_file.completed("", "machine")
        self.assertEqual(merge(tomllib.loads(DEFAULTS), EXAMPLE),
                         tomllib.loads(_uncommented(text.removeprefix(config_file.MACHINE_PREAMBLE))))

    def test_the_example_only_gives_rules_and_skills_to_roles_of_the_defaults(self):
        self.assertEqual(["roles"], list(EXAMPLE))
        for role, table in EXAMPLE["roles"].items():
            self.assertIn(role, tomllib.loads(DEFAULTS)["roles"])
            self.assertLessEqual(set(table), {"rules", "skills"}, role)
            for entry in table.get("rules", []):
                self.assertTrue(entry.startswith("mainstay:rules/"), entry)
            for entry in table.get("skills", []):
                self.assertTrue(entry.startswith("mainstay:"), entry)

    def test_by_default_no_role_and_no_agent_is_named_a_rule_or_a_skill(self):
        defaults = tomllib.loads(DEFAULTS)
        for table in (*defaults["roles"].values(), defaults["agents"]["first-mate"], defaults["agents"]["captain"]):
            self.assertEqual(([], []), (table["rules"], table["skills"]))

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
