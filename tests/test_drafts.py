"""Le format des issues publiées par le shaping (`runwright/drafts.py`, ADR 0005)."""

import unittest

from runwright import drafts


class OrderTest(unittest.TestCase):
    def test_un_draft_passe_apres_ceux_dont_il_depend(self):
        pile = [{"key": "c", "blocked_by": ["b", 5]}, {"key": "b", "blocked_by": ["a"]}, {"key": "a"}]
        self.assertEqual(["a", "b", "c"], [draft["key"] for draft in drafts.in_dependency_order(pile)])

    def test_une_dependance_circulaire_est_refusee(self):
        pile = [{"key": "a", "blocked_by": ["b"]}, {"key": "b", "blocked_by": ["a"]}]
        with self.assertRaisesRegex(ValueError, "circular dependency between drafts: a, b"):
            drafts.in_dependency_order(pile)


if __name__ == "__main__":
    unittest.main()
