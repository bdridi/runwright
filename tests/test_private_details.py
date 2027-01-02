"""Tests of what a public text must not hold: a registered project, a folder, an email (docs/architecture.md §8.2.1)."""

import unittest

from runwright import defects, private_details

PROJECTS = {"projects": {"grove": {"project": "acme/orchard", "path": "/work/orchard"},
                         "rw": {"project": "bdridi/runwright", "path": "/work/runwright"}}}
HOME = "bdridi/runwright"


def found(text: str, signature: str = "", extra: str | None = None) -> list[str]:
    names = private_details.project_names(PROJECTS, HOME, extra)
    return private_details.find({"Seen": text}, names, signature)


class TestProjectNames(unittest.TestCase):
    def test_the_alias_the_repo_and_its_name_are_refused_in_any_case(self):
        """@feedback-C3"""
        for name in ("grove", "GROVE", "acme/orchard", "Orchard"):
            with self.subTest(name=name):
                lines = found(f"first line\nin {name}, it failed")
                self.assertTrue(lines)
                self.assertTrue(all(line.startswith("Seen, line 2: the project name ") for line in lines), lines)

    def test_the_line_says_the_name(self):
        """@feedback-C3"""
        self.assertEqual(found("in orchard"), ["Seen, line 1: the project name 'orchard'"])

    def test_a_name_inside_a_longer_word_is_accepted(self):
        self.assertEqual(found("the groves and orchards"), [])

    def test_a_name_in_markdown_emphasis_is_refused(self):
        """@feedback-C3"""
        for text in ("_orchard_", "__orchard__", "*orchard*"):
            with self.subTest(text=text):
                self.assertEqual(found(f"in {text}, it failed"), ["Seen, line 1: the project name 'orchard'"])

    def test_the_names_of_the_home_are_accepted(self):
        self.assertEqual(found("Runwright, rw and bdridi/runwright"), [])

    def test_the_project_of_the_run_is_refused_even_unregistered(self):
        """@feedback-C3"""
        self.assertTrue(found("the pears project", extra="someone/pears"))


class TestFolders(unittest.TestCase):
    def test_the_path_of_a_folder_is_refused(self):
        """@feedback-C3"""
        for path in ("/Users/ann/work", "/a/b", "~/notes", "~ann/notes", "file:///tmp/x", r"C:\Users\ann"):
            with self.subTest(path=path):
                self.assertEqual(found(f"see {path} there"), [f"Seen, line 1: the folder path '{path}'"])

    def test_what_only_looks_like_a_path_is_accepted(self):
        for text in ("/runwright:feedback", "https://github.com/o/r/issues/3", "runwright/engine.py", "and/or",
                     "../../x/y", "</details>"):
            with self.subTest(text=text):
                self.assertEqual(found(f"see {text} there"), [])


class TestEmails(unittest.TestCase):
    def test_an_email_address_is_refused(self):
        """@feedback-C3"""
        self.assertEqual(found("write to ann.lee+ci@example.co.uk."),
                         ["Seen, line 1: the email address 'ann.lee+ci@example.co.uk'"])

    def test_the_feedback_s_own_signature_is_not_taken_for_an_email(self):
        self.assertEqual(found("repos.unknown@build.code again", signature="repos.unknown@build.code"), [])

    def test_a_project_name_in_the_signature_is_refused(self):
        """@feedback-C3"""
        signature = "question:is-orchard-ready@build.code"
        self.assertEqual(found(signature, signature=signature), ["Seen, line 1: the project name 'orchard'"])

    def test_a_name_the_signature_writes_its_own_way_is_refused(self):
        """@feedback-C3"""
        for name in ("web_app", "app2"):
            with self.subTest(name=name):
                asked = f"developer asks product: is {name} ready?"
                signature = defects.signature_of("question", "build", "code", asked)
                self.assertIn(f"Seen, line 1: the project name '{name}'",
                              found(signature, signature=signature, extra=f"acme/{name}"))


if __name__ == "__main__":
    unittest.main()
