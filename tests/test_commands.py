import unittest
from pathlib import Path

from runwright import cli, commands
from tests import PLUGIN
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)

SKILLS = PLUGIN / "skills"
DIRECTOR_SLASH = ["feedback", "init-project", "launch", "need", "setup", "shape", "upgrade"]


class SlashCommandsTest(unittest.TestCase):
    def setUp(self):
        self.slash = {c["name"]: c for c in commands.slash_commands(SKILLS)}

    def test_c1_the_director_slash_commands_and_no_role_nor_rule(self):
        self.assertEqual(DIRECTOR_SLASH, sorted(self.slash))

    def test_c1_each_says_its_usage_its_line_and_at_least_one_example(self):
        for name, command in self.slash.items():
            self.assertTrue(command["usage"].startswith(f"/runwright:{name}"), name)
            self.assertTrue(command["what"].endswith("."), name)
            self.assertNotIn("\n", command["what"])
            self.assertTrue(command["examples"], f"{name} has no example")

    def test_c1_launch_gives_the_usage_and_examples_of_the_skill(self):
        launch = self.slash["launch"]
        self.assertEqual('/runwright:launch <workflow> #<issue> [#<issue>…] | "<request>" [full|review|supervised]', launch["usage"])
        self.assertEqual(['/runwright:launch quick #42', '/runwright:launch shape "let a user export their data"'],
                         launch["examples"])
        self.assertEqual("Launches a Runwright workflow (shape, build, quick, strict-quick, heal, qualify, spike, or one of "
                         "the project's own) on an issue or a request, from the project's home folder.", launch["what"])

    def test_c1_a_new_skill_with_a_usage_appears_by_itself(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            skill = Path(folder) / "tidy"
            skill.mkdir()
            (skill / "SKILL.md").write_text("---\nname: tidy\ndescription: Tidies up. Then more.\nusage: '/runwright:tidy'\n"
                                            "examples:\n  - '/runwright:tidy #1'\n---\n# tidy\n")
            self.assertEqual([{"name": "tidy", "usage": "/runwright:tidy", "what": "Tidies up.",
                               "examples": ["/runwright:tidy #1"]}], commands.slash_commands(Path(folder)))


TERMINAL = ["doctor", "workflows", "status", "journal", "config", "dock", "sail", "resume", "remedy", "abandon", "tell",
            "dashboard", "setup", "upgrade", "migrate-fields", "rework", "attach", "bridge", "trust"]
RUN_AND_AGENT = ["report", "ask", "progress", "run", "monitor", "statusline", "sidebar", "check", "launch", "next",
                 "file-issue", "feedback", "mission", "workspace", "publish", "instructions"]


class TerminalCommandsTest(unittest.TestCase):
    def setUp(self):
        self.terminal = {c["name"]: c for c in commands.terminal_commands(cli._parser())}

    def test_c2_exactly_the_director_commands(self):
        self.assertEqual(sorted(TERMINAL), sorted(self.terminal))

    def test_c2_no_command_of_a_run_or_an_agent(self):
        self.assertEqual([], [name for name in RUN_AND_AGENT if name in self.terminal])

    def test_c2_each_has_its_syntax_its_line_and_at_least_one_example_starting_with_its_name(self):
        for name, command in self.terminal.items():
            self.assertTrue(command["usage"].startswith(f"runwright {name}"), name)
            self.assertNotIn("-h]", command["usage"])
            self.assertTrue(command["what"], name)
            self.assertTrue(command["examples"], f"{name} has no example")
            for example in command["examples"]:
                self.assertTrue(example.startswith(f"runwright {name}"), example)

    def test_c2_the_examples_of_the_spec(self):
        self.assertIn('runwright resume build-212-913a --instruction "the CI token is fixed, retry"',
                      self.terminal["resume"]["examples"])
        self.assertIn("runwright config --effective --project orchard --issue 12", self.terminal["config"]["examples"])
        self.assertIn("runwright doctor --project orchard", self.terminal["doctor"]["examples"])

    def test_c2_the_examples_are_lines_the_cli_accepts(self):
        import shlex
        parser = cli._parser()
        for command in self.terminal.values():
            for example in command["examples"]:
                args = shlex.split(example)[1:]
                parser.parse_args(args)  # a line the CLI would refuse makes the test exit


if __name__ == "__main__":
    unittest.main()
