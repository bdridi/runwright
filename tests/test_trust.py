"""Tests of the rules of `runwright.trust` that need no run."""

import unittest

from runwright import trust

CONFIG = {"trust": {"default": "review", "full": {"*": "skip"}, "review": {"*": "park"}, "supervised": {"*": "ask"}}}


class TestNotLooserThanDefault(unittest.TestCase):
    def test_accepts_the_default_and_a_stricter_level(self):
        self.assertEqual(["review", "supervised"],
                         [trust.not_looser_than_default(CONFIG, name) for name in ("review", "supervised")])

    def test_translates_an_old_name(self):
        self.assertEqual("supervised", trust.not_looser_than_default(CONFIG, "assisted"))

    def test_refuses_a_looser_level_and_names_both(self):
        with self.assertRaisesRegex(trust.TrustError, "'full' is looser than the project's default 'review'"):
            trust.not_looser_than_default(CONFIG, "full")

    def test_refuses_an_unknown_level(self):
        with self.assertRaisesRegex(trust.TrustError, "unknown trust level 'blind'"):
            trust.not_looser_than_default(CONFIG, "blind")


if __name__ == "__main__":
    unittest.main()
