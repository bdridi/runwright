import unittest

from runwright import issue_block


class TestIssueBlock(unittest.TestCase):
    def test_a_body_without_a_block_returns_an_empty_dict(self):
        self.assertEqual(issue_block.read("Just text."), {})

    def test_writing_then_reading_returns_the_same_descriptors(self):
        body = issue_block.write("Spec.", {"repos": ["api", "web"], "size": "medium", "draft": False})
        self.assertTrue(body.startswith("Spec.\n\n```toml # runwright\n"))
        self.assertEqual(issue_block.read(body), {"repos": ["api", "web"], "size": "medium", "draft": False})

    def test_rewriting_replaces_the_block_without_touching_the_rest(self):
        body = issue_block.write("Spec.", {"repos": ["api"]}) + "\nEnd."
        body = issue_block.write(body, {"repos": ["web"]})
        self.assertEqual(issue_block.read(body), {"repos": ["web"]})
        self.assertEqual(body.count("```toml # runwright"), 1)
        self.assertTrue(body.endswith("End."))

    def test_an_adze_block_is_read_then_rewritten_as_runwright(self):
        body = 'Spec.\n\n```toml # adze\nsize = "S"\n```\n'
        self.assertEqual(issue_block.read(body), {"size": "S"})
        rewritten = issue_block.write(body, {"size": "medium"})
        self.assertNotIn("# adze", rewritten)
        self.assertEqual(issue_block.read(rewritten), {"size": "medium"})

    def test_an_unreadable_block_is_refused_in_english(self):
        with self.assertRaisesRegex(ValueError, "unreadable"):
            issue_block.read("```toml # runwright\nrepos = [\n```")
