import unittest

from runwright import issue_block


class TestIssueBlock(unittest.TestCase):
    def test_un_corps_sans_bloc_rend_un_dict_vide(self):
        self.assertEqual(issue_block.read("Just text."), {})

    def test_ecrire_puis_lire_rend_les_memes_descripteurs(self):
        body = issue_block.write("Spec.", {"repos": ["api", "web"], "size": "medium", "draft": False})
        self.assertTrue(body.startswith("Spec.\n\n```toml # runwright\n"))
        self.assertEqual(issue_block.read(body), {"repos": ["api", "web"], "size": "medium", "draft": False})

    def test_reecrire_remplace_le_bloc_sans_toucher_au_reste(self):
        body = issue_block.write("Spec.", {"repos": ["api"]}) + "\nEnd."
        body = issue_block.write(body, {"repos": ["web"]})
        self.assertEqual(issue_block.read(body), {"repos": ["web"]})
        self.assertEqual(body.count("```toml # runwright"), 1)
        self.assertTrue(body.endswith("End."))

    def test_un_bloc_adze_d_avant_le_renommage_est_relu_puis_reecrit_en_runwright(self):
        body = 'Spec.\n\n```toml # adze\nsize = "S"\n```\n'
        self.assertEqual(issue_block.read(body), {"size": "S"})
        rewritten = issue_block.write(body, {"size": "medium"})
        self.assertNotIn("# adze", rewritten)
        self.assertEqual(issue_block.read(rewritten), {"size": "medium"})

    def test_un_bloc_illisible_est_refuse_en_anglais(self):
        with self.assertRaisesRegex(ValueError, "unreadable"):
            issue_block.read("```toml # runwright\nrepos = [\n```")
