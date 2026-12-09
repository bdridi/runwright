import unittest
from pathlib import Path

from runwright import cli, commands

SKILLS = Path(__file__).resolve().parent.parent / "skills"
DIRECTOR_SLASH = ["init-project", "launch", "setup", "shape", "upgrade"]


class SlashCommandsTest(unittest.TestCase):
    def setUp(self):
        self.slash = {c["name"]: c for c in commands.slash_commands(SKILLS)}

    def test_c1_les_cinq_slash_commands_du_director_et_aucun_role_ni_aucune_regle(self):
        self.assertEqual(DIRECTOR_SLASH, sorted(self.slash))

    def test_c1_chacune_dit_son_usage_sa_ligne_et_au_moins_un_exemple(self):
        for name, command in self.slash.items():
            self.assertTrue(command["usage"].startswith(f"/runwright:{name}"), name)
            self.assertTrue(command["what"].endswith("."), name)
            self.assertNotIn("\n", command["what"])
            self.assertTrue(command["examples"], f"{name} has no example")

    def test_c1_launch_donne_l_usage_et_les_exemples_du_skill(self):
        launch = self.slash["launch"]
        self.assertEqual('/runwright:launch <workflow> #<issue> | "<request>" [full|review|supervised]', launch["usage"])
        self.assertEqual(['/runwright:launch quick #42', '/runwright:launch shape "let a user export their data"'],
                         launch["examples"])
        self.assertEqual("Launches a Runwright workflow (shape, frame, build, quick, strict-quick, heal, qualify, spike, or one of "
                         "the project's own) on an issue or a request, from the project's home folder.", launch["what"])

    def test_c1_un_nouveau_skill_avec_un_usage_apparait_de_lui_meme(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            skill = Path(folder) / "tidy"
            skill.mkdir()
            (skill / "SKILL.md").write_text("---\nname: tidy\ndescription: Tidies up. Then more.\nusage: '/runwright:tidy'\n"
                                            "examples:\n  - '/runwright:tidy #1'\n---\n# tidy\n")
            self.assertEqual([{"name": "tidy", "usage": "/runwright:tidy", "what": "Tidies up.",
                               "examples": ["/runwright:tidy #1"]}], commands.slash_commands(Path(folder)))


TERMINAL = ["doctor", "workflows", "status", "journal", "config", "dock", "sail", "resume", "remedy", "abandon", "tell",
            "dashboard", "setup", "upgrade", "migrate-fields", "rework"]
RUN_AND_AGENT = ["report", "ask", "progress", "run", "monitor", "statusline", "check", "launch", "next", "file-issue",
                 "mission", "workspace", "publish", "instructions"]


class TerminalCommandsTest(unittest.TestCase):
    def setUp(self):
        self.terminal = {c["name"]: c for c in commands.terminal_commands(cli._parser())}

    def test_c2_exactement_les_commandes_du_director(self):
        self.assertEqual(sorted(TERMINAL), sorted(self.terminal))

    def test_c2_aucune_commande_d_un_run_ou_d_un_agent(self):
        self.assertEqual([], [name for name in RUN_AND_AGENT if name in self.terminal])

    def test_c2_chacune_a_sa_syntaxe_sa_ligne_et_au_moins_un_exemple_qui_commence_par_son_nom(self):
        for name, command in self.terminal.items():
            self.assertTrue(command["usage"].startswith(f"runwright {name}"), name)
            self.assertNotIn("-h]", command["usage"])
            self.assertTrue(command["what"], name)
            self.assertTrue(command["examples"], f"{name} has no example")
            for example in command["examples"]:
                self.assertTrue(example.startswith(f"runwright {name}"), example)

    def test_c2_les_exemples_de_la_spec(self):
        self.assertIn('runwright resume build-212-913a --instruction "the CI token is fixed, retry"',
                      self.terminal["resume"]["examples"])
        self.assertIn("runwright config --effective --project flownest --issue 12", self.terminal["config"]["examples"])
        self.assertIn("runwright doctor --project flownest", self.terminal["doctor"]["examples"])

    def test_c2_les_exemples_sont_des_lignes_que_la_cli_accepte(self):
        import shlex
        parser = cli._parser()
        for command in self.terminal.values():
            for example in command["examples"]:
                args = shlex.split(example)[1:]
                parser.parse_args(args)  # une ligne que la CLI refuserait fait quitter le test


if __name__ == "__main__":
    unittest.main()
