import unittest
from pathlib import Path

from runwright import commands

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
        self.assertEqual("Launches a Runwright workflow (shape, frame, build, quick, strict-quick, heal, qualify, or one of "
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


if __name__ == "__main__":
    unittest.main()
