"""`runwright config --attach-example` makes the example's rules and skills of the five roles active in the machine's
file (`specs/features/setup-offers-the-harness.md`, bdridi/runwright#329)."""

import contextlib
import io
import unittest

from runwright import cli, config_file, named
from runwright.config import load_config
from tests import no_real_window  # noqa: F401  no test reaches the director's applications
from tests.test_rules_and_skills_from_a_plugin import PluginCase

ROLES = "product, architect, developer, diagnoser, reviewer"


class AttachCase(PluginCase):
    def setUp(self):
        super().setUp()
        self.config = self.machine / "config.toml"

    def install_mainstay(self) -> None:
        """A plugin that holds everything the example names."""
        rules = {f"{cluster}/R-of-{cluster}.md": f"The rule of {cluster}.\n"
                 for cluster in ("bdd", "ux", "ddd", "tdd", "clean-code")}
        folder = self.plugin_folder("mainstay@bdridi", rules=rules, skills=("ux", "ddd", "tdd", "clean-code"))
        self.installed({"mainstay@bdridi": folder})

    def call(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*argv, "--project-dir", str(self.project)])
        return code, out.getvalue(), err.getvalue()

    def attach(self, *options: str) -> tuple[int, str, str]:
        return self.call("config", "--attach-example", *options)

    def assert_refused(self, message: str, *options: str) -> None:
        before = self.config.read_bytes()
        self.assertEqual((1, "", f"error: {message}\n"), self.attach(*options))
        self.assertEqual(before, self.config.read_bytes())


class AttachExampleCommandTest(AttachCase):
    def setUp(self):
        super().setUp()
        self.install_mainstay()
        config_file.complete(self.config, "machine")

    def test_c1_it_attaches_the_five_roles_and_the_developer_reads_the_harness(self):
        """@setup-offers-the-harness-C1"""
        self.assertEqual((0, f"{self.config}: example attached to {ROLES}\n", ""), self.attach())
        code, read, _ = self.call("instructions", "--role", "developer")
        self.assertEqual(0, code)
        for text in ("- mainstay:tdd (", "- mainstay:clean-code (", "### Rule R-of-tdd\n",
                     "### Rule R-of-clean-code\n", "### Rule R-of-ddd\n"):
            self.assertIn(text, read)
        self.assertEqual([], named.problems(load_config(str(self.project))))

    def test_c1_a_second_call_is_refused(self):
        """@setup-offers-the-harness-C1"""
        self.attach()
        self.assert_refused(f"nothing attached: product already names a rule or a skill in {self.config}")

    def test_c1_it_writes_the_machine_s_file_only(self):
        """@setup-offers-the-harness-C1"""
        only = "--attach-example writes the machine's file: it takes neither --project nor --issue"
        self.assert_refused(only, "--project", "acme/app")
        self.assert_refused(only, "--issue", "12")
        self.assert_refused("--machine goes with --complete", "--machine")

    def test_c1_an_unreadable_file_is_named(self):
        """@setup-offers-the-harness-C1"""
        for content in (b"roles = [\n", b"# \xff\n"):
            with self.subTest(content=content):
                self.config.write_bytes(content)
                code, _, error = self.attach()
                self.assertEqual(1, code)
                self.assertTrue(error.startswith(f"error: unreadable {self.config}: "), error)
                self.assertEqual(content, self.config.read_bytes())

    def test_c1_a_form_with_no_place_for_a_line_is_refused(self):
        """@setup-offers-the-harness-C1"""
        self.config.write_text('roles = { product = { model = "x" } }\n', encoding="utf-8")
        self.assert_refused(
            f"nothing attached: [roles.product] rules has no place in the present form of {self.config}")

    def test_c1_a_read_only_file_is_refused(self):
        """@setup-offers-the-harness-C1"""
        self.config.chmod(0o444)
        self.assert_refused(f"nothing attached: {self.config} is read-only")


class UnreadableExampleTest(AttachCase):
    def setUp(self):
        super().setUp()
        config_file.complete(self.config, "machine")

    def test_c3_with_no_plugin_installed_nothing_is_attached(self):
        """@setup-offers-the-harness-C3"""
        before = self.config.read_bytes()
        code, _, error = self.attach()
        self.assertEqual(1, code)
        self.assertTrue(error.startswith("error: nothing attached: the example names what cannot be read: "), error)
        self.assertIn("product: skill 'mainstay:ux': the plugin 'mainstay' is not installed; ", error)
        self.assertEqual(before, self.config.read_bytes())

    def test_c3_what_the_first_mate_cannot_read_does_not_refuse_the_example(self):
        """@setup-offers-the-harness-C3"""
        self.install_mainstay()
        with self.config.open("a", encoding="utf-8") as file:
            file.write('\n[agents.first-mate]\nrules = ["/nowhere/R-gone.md"]\n')
        self.assertEqual(0, self.attach()[0])


if __name__ == "__main__":
    unittest.main()
