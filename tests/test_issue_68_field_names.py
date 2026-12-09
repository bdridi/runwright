"""Reproduction of #68: the default names of the issue fields contain a colon, which GitHub refuses."""

import re
import unittest

from runwright import config as cfg
from runwright.adapters.fake_code_host import FakeCodeHost

# What `createIssueField` refuses: "Quotes, colons, and @ are not allowed."
REFUSES_PAR_GITHUB = re.compile(r"[:\"'@]")

# Director's decision (2026-12-03) on #68: the default names, already created on both owners.
NOMS_DECIDES = {"status": "Runwright Status", "size": "Runwright Size", "trust": "Runwright Trust"}


class TestFieldNamesAcceptedByGitHub(unittest.TestCase):
    def test_the_default_names_have_no_colon_quotes_or_at_sign(self):
        for cle, nom in cfg.FIELD_DEFAULTS.items():
            with self.subTest(champ=cle):
                self.assertIsNone(REFUSES_PAR_GITHUB.search(nom), f"GitHub refuses the field name {nom!r}")

    def test_the_plugin_config_gives_the_names_decided_by_the_director(self):
        self.assertEqual(cfg.field_names(cfg.load_config(None)), NOMS_DECIDES)

    def test_the_code_defaults_are_the_names_decided_by_the_director(self):
        self.assertEqual(cfg.FIELD_DEFAULTS, NOMS_DECIDES)

    def test_the_fake_refuses_like_github_a_forbidden_field_name(self):
        host = FakeCodeHost()
        host.add_issue("acme/app", 1)
        for nom in ("A: B", 'A "B"', "A 'B'", "A @B"):
            with self.subTest(nom=nom), self.assertRaises(RuntimeError):
                host.set_field("acme/app", 1, nom, "ready")
        self.assertEqual(host.get_issue("acme/app", 1).fields, {})


if __name__ == "__main__":
    unittest.main()
