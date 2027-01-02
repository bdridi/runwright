"""Tests of `runwright feedback`: what an outside machine sends about Runwright (docs/architecture.md §8.2.1)."""

import io
import re
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from runwright import cli, defects, feedback
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports
from tests import PLUGIN
from tests import no_real_window  # noqa: F401  no real window opens

HOME = "bdridi/runwright"
WRITES = ("create_issue", "comment", "add_label", "set_field", "edit_body")


class FeedbackCase(unittest.TestCase):
    def setUp(self):
        self.config = tomllib.loads((PLUGIN / "config" / "default.toml").read_text())
        self.host, self.store = FakeCodeHost(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.ports = Ports(self.host, mail := FakeMail(), FakeWorktrees(), FakeSessions(mail), self.store, self.config)
        version = mock.patch("runwright.defects.plugin_version", return_value="0.99.0")
        version.start()
        self.addCleanup(version.stop)

    def written(self, **changes):
        fields = {"kind": "defect", "title": "the proof passes without running",
                  "seen": "The proof returned ok in 2 ms.\n", "expected": "The proof runs the tests.\n"}
        return feedback.Feedback(**{**fields, **changes})

    def send(self, **changes):
        return feedback.send_feedback(self.ports, self.config, self.written(**changes))

    def escalated_run(self):
        self.store.save_run({"id": "build-44-ab12", "workflow": "build", "family": "building",
                             "project": "acme/orchard", "issue": 44, "trust": "full", "node": "code",
                             "status": "escalated"})
        self.store.append("build-44-ab12", "run_started", None, {"workflow": "build", "version": "0.98.0"})
        self.store.append("build-44-ab12", "escalation", "code",
                          {"cause": "repos.unknown", "context": "no repo for the pears"})

    def writes(self):
        return [call for call in self.host.calls if call[0] in WRITES]


class TestPreview(FeedbackCase):
    def test_the_exact_public_text_is_shown(self):
        """@feedback-C2"""
        shown = self.send(reproduce="1. Launch a build.\n")
        self.assertIn(f"a new issue on {HOME}", shown)
        self.assertIn("[feedback] the proof passes without running\n\n"
                      "## Kind\n\ndefect\n\n"
                      "## Seen\n\nThe proof returned ok in 2 ms.\n\n"
                      "## Expected\n\nThe proof runs the tests.\n\n"
                      "## To reproduce\n\n1. Launch a build.\n\n"
                      "## Context\n\n- Runwright: 0.99.0\n", shown)

    def test_nothing_is_created_on_github(self):
        """@feedback-C2"""
        self.send()
        self.assertEqual(self.writes(), [])

    def test_a_run_gives_its_workflow_node_cause_and_signature_and_nothing_else(self):
        """@feedback-C2"""
        self.escalated_run()
        shown = self.send(run="build-44-ab12")
        self.assertIn("## Context\n\n- Runwright: 0.98.0\n- Workflow: build\n- Node: code\n"
                      "- Escalation cause: repos.unknown\n\n"
                      '```toml # runwright\nsignature = "repos.unknown@build.code"\n```', shown)
        for private in ("build-44-ab12", "orchard", "#44", "pears", "run_started"):
            with self.subTest(private=private):
                self.assertNotIn(private, shown)

    def test_a_feedback_without_what_it_needs_is_refused(self):
        """@feedback-C2"""
        for changes, reason in (({"seen": " \n"}, "Seen"), ({"expected": ""}, "Expected"), ({"title": " "}, "title"),
                                ({"title": "one\ntwo"}, "title"), ({"run": "build-1-ffff"}, "unknown run")):
            with self.subTest(changes=changes), self.assertRaisesRegex(defects.DefectRefused, reason):
                self.send(**changes)

    def test_without_a_home_for_runwright_s_defects_it_is_refused(self):
        """@feedback-C2"""
        self.config["defects"].pop("home")
        with self.assertRaisesRegex(defects.DefectRefused, r"\[defects\] home"):
            self.send()


class TestPrivateDetails(FeedbackCase):
    def setUp(self):
        super().setUp()
        self.config["projects"] = {"grove": {"project": "acme/orchard", "path": "/work/orchard"}}

    def refusal(self, **changes) -> str:
        with self.assertRaises(defects.DefectRefused) as refused:
            self.send(**changes)
        return str(refused.exception)

    def test_every_private_detail_is_said_with_its_place_in_one_refusal(self):
        """@feedback-C3"""
        reason = self.refusal(title="grove breaks", seen="Fine.\nSee /Users/ann/x", expected="ann@example.com",
                              reproduce="In orchard.")
        for line in ("Title, line 1: the project name 'grove'", "Seen, line 2: the folder path '/Users/ann/x'",
                     "Expected, line 1: the email address 'ann@example.com'",
                     "To reproduce, line 1: the project name 'orchard'"):
            with self.subTest(line=line):
                self.assertIn(line, reason)
        self.assertNotIn("without --run", reason)

    def test_a_name_in_what_the_run_gives_says_to_run_again_without_it(self):
        """@feedback-C3"""
        self.escalated_run()
        self.store.append("build-44-ab12", "escalation", "code",
                          {"cause": "question", "context": "developer asks product: is orchard ready?"})
        reason = self.refusal(run="build-44-ab12")
        self.assertIn("Signature, line 1: the project name 'orchard'", reason)
        self.assertIn("run again without --run", reason)

    def test_the_project_of_the_run_is_private_even_unregistered(self):
        """@feedback-C3"""
        self.config["projects"] = {}
        self.escalated_run()
        self.assertIn("the project name 'orchard'", self.refusal(seen="In orchard.", run="build-44-ab12"))


class TestDuplicate(FeedbackCase):
    def known(self, number: int, **fields):
        body = '```toml # runwright\nsignature = "repos.unknown@build.code"\n```\n'
        return self.host.add_issue(HOME, number, "seen before", body=body,
                                   url=f"https://fake/{HOME}/issues/{number}", **fields)

    def send_from_the_run(self):
        self.escalated_run()
        return self.send(run="build-44-ab12")

    def test_an_open_issue_with_the_signature_gets_a_proposed_comment(self):
        """@feedback-C4"""
        self.known(12)
        self.known(9)
        shown = self.send_from_the_run()
        self.assertIn(f"as a comment on #9 of {HOME} (https://fake/{HOME}/issues/9)", shown)
        self.assertIn("[feedback] the proof passes without running\n\n## Kind", shown)
        self.assertNotIn("a new issue", shown)
        self.assertEqual(self.writes(), [])

    def test_a_closed_issue_does_not_count(self):
        """@feedback-C4"""
        self.known(9, state="closed")
        self.assertIn("a new issue", self.send_from_the_run())

    def test_when_the_open_issues_cannot_be_read_nothing_is_sent(self):
        with mock.patch.object(self.host, "open_issues", side_effect=RuntimeError("HTTP 502")):
            with self.assertRaisesRegex(defects.DefectRefused, "nothing was sent, try again later"):
                self.send_from_the_run()


class TestSending(FeedbackCase):
    def code(self, shown: str) -> str:
        return re.search(r"--confirm (\w+)", shown).group(1)

    def confirmed(self, **changes) -> str:
        return self.send(confirm=self.code(self.send(**changes)), **changes)

    def known(self):
        body = '```toml # runwright\nsignature = "repos.unknown@build.code"\n```\n'
        return self.host.add_issue(HOME, 9, "seen before", body=body)

    def test_one_issue_is_created_without_label_type_nor_field_and_its_link_is_given(self):
        """@feedback-C1"""
        said = self.confirmed()
        [issue] = self.host.issues.values()
        self.assertEqual(issue.title, "[feedback] the proof passes without running")
        self.assertIn("## Seen\n\nThe proof returned ok in 2 ms.", issue.body)
        self.assertEqual((issue.labels, issue.type, issue.fields), ([], None, {}))
        self.assertEqual([call[0] for call in self.writes()], ["create_issue"])
        self.assertIn(f"https://fake/{HOME}/issues/{issue.number}", said)

    def test_the_same_code_run_twice_creates_one_issue_and_gives_its_link(self):
        """@feedback-C1"""
        code = self.code(self.send())
        self.send(confirm=code)
        said = self.send(confirm=code)
        [issue] = self.host.issues.values()
        self.assertEqual(said, f"Already filed, as #{issue.number}: {issue.url}")
        self.assertEqual([call[0] for call in self.writes()], ["create_issue"])

    def test_an_issue_read_back_with_other_line_endings_is_the_same_one(self):
        """@feedback-C1"""
        code = self.code(self.send())
        self.send(confirm=code)
        [issue] = self.host.issues.values()
        issue.body = issue.body.rstrip("\n").replace("\n", "\r\n")
        self.assertIn("Already filed", self.send(confirm=code))
        self.assertEqual(len(self.host.issues), 1)

    def test_a_closed_issue_of_the_same_text_does_not_count(self):
        """@feedback-C1"""
        code = self.code(self.send())
        self.send(confirm=code)
        [issue] = self.host.issues.values()
        issue.state = "closed"
        self.assertIn("Sent, as #", self.send(confirm=code))

    def test_without_a_signature_nothing_is_sent_when_the_open_issues_cannot_be_read(self):
        """@feedback-C1"""
        code = self.code(self.send())
        with mock.patch.object(self.host, "open_issues", side_effect=RuntimeError("HTTP 502")):
            with self.assertRaisesRegex(defects.DefectRefused, "nothing was sent, try again later"):
                self.send(confirm=code)
        self.assertEqual(self.writes(), [])

    def test_a_known_defect_gets_the_comment_shown(self):
        """@feedback-C4"""
        self.known()
        self.escalated_run()
        said = self.confirmed(run="build-44-ab12")
        [(project, number, comment)] = self.host.comments
        self.assertEqual((project, number), (HOME, 9))
        self.assertTrue(comment.startswith("[feedback] the proof passes without running\n\n## Kind"), comment)
        self.assertEqual([call[0] for call in self.writes()], ["comment"])
        self.assertIn(f"https://fake/{HOME}/issues/9#issuecomment-1", said)

    def test_a_text_changed_after_the_preview_is_not_sent_and_is_shown_again(self):
        """@feedback-C2"""
        code = self.code(self.send())
        with self.assertRaises(defects.DefectRefused) as refused:
            self.send(confirm=code, seen="Something else.")
        self.assertIn("Something else.", str(refused.exception))
        self.assertNotEqual(self.code(str(refused.exception)), code)
        self.assertEqual(self.writes(), [])

    def test_a_duplicate_filed_after_the_preview_is_not_sent(self):
        """@feedback-C4"""
        self.escalated_run()
        code = self.code(self.send(run="build-44-ab12"))
        self.known()
        with self.assertRaisesRegex(defects.DefectRefused, "as a comment on #9"):
            self.send(run="build-44-ab12", confirm=code)
        self.assertEqual(self.writes(), [])

    def test_an_error_while_sending_says_it_may_have_been_sent(self):
        code = self.code(self.send())
        with mock.patch.object(self.host, "create_issue", side_effect=RuntimeError("HTTP 502")):
            with self.assertRaises(defects.DefectRefused) as refused:
                self.send(confirm=code)
        self.assertIn("may have been sent", str(refused.exception))
        self.assertNotIn("nothing was sent", str(refused.exception).lower())


class CommandCase(FeedbackCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "seen.md").write_text("The proof returned ok in 2 ms.\n")
        (self.folder / "expected.md").write_text("The proof runs the tests.\n")

    def command(self, *more):
        arguments = ["feedback", "--kind", "defect", "--title", "the proof passes without running",
                     "--seen-file", str(self.folder / "seen.md"),
                     "--expected-file", str(self.folder / "expected.md"), *more]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(arguments, wiring=lambda _: (self.ports, self.config))
        return code, out.getvalue(), err.getvalue()


class TestFileIssue(CommandCase):
    """`runwright file-issue` on the repo of Runwright's defects asks what the machine's account may do there."""

    def file_issue(self, *target, defect: bool = True, project: str = ""):
        what = (["--observation-file", str(self.folder / "seen.md"),
                 "--recommendation-file", str(self.folder / "expected.md")] if defect else [])
        target = target or (["--project", project] if project else ["--runwright"])
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["file-issue", *target, "--type", "Bug", "--title", "it breaks", *what],
                            wiring=lambda _: (self.ports, self.config))
        return code, out.getvalue(), err.getvalue()

    def test_an_account_that_cannot_write_creates_nothing_and_is_pointed_to_the_feedback(self):
        """@feedback-C5"""
        for level in ("read", "triage", ""):
            self.host.set_permission(HOME, level)
            for defect in (True, False):
                for project in ("", HOME, HOME.upper()):
                    with self.subTest(level=level, defect=defect, project=project):
                        code, _, err = self.file_issue(defect=defect, project=project)
                        self.assertEqual(code, 1)
                        self.assertIn("runwright feedback", err)
                        self.assertEqual(self.writes(), [])

    def test_an_account_that_can_write_files_as_today(self):
        """@feedback-C6"""
        for level in ("write", "maintain", "admin"):
            self.host.set_permission(HOME, level)
            with self.subTest(level=level):
                code, out, _ = self.file_issue(defect=False)
                self.assertEqual(code, 0)
                self.assertIn("Filed #", out)

    def test_when_the_permission_cannot_be_read_nothing_is_filed(self):
        """@feedback-C5"""
        with mock.patch.object(self.host, "permission", side_effect=RuntimeError("HTTP 502")):
            code, _, err = self.file_issue()
        self.assertEqual(code, 1)
        self.assertIn("try again later", err)
        self.assertEqual(self.writes(), [])

    def test_another_project_is_never_asked(self):
        """@feedback-C6"""
        self.host.set_permission("acme/app", "read")
        code, _, _ = self.file_issue(project="acme/app")
        self.assertEqual(code, 0)
        self.assertNotIn("permission", [call[0] for call in self.host.calls])


class TestCommand(CommandCase):
    def test_the_command_sends_the_text_of_its_preview(self):
        """@feedback-C1"""
        _, shown, _ = self.command()
        code, out, _ = self.command("--confirm", re.search(r"--confirm (\w+)", shown).group(1))
        self.assertEqual(code, 0)
        self.assertIn(f"https://fake/{HOME}/issues/", out)

    def test_a_file_edited_after_the_preview_sends_nothing(self):
        """@feedback-C2"""
        _, shown, _ = self.command()
        (self.folder / "seen.md").write_text("Edited.\n")
        code, _, err = self.command("--confirm", re.search(r"--confirm (\w+)", shown).group(1))
        self.assertEqual(code, 1)
        self.assertIn("Edited.", err)
        self.assertEqual(self.writes(), [])

    def test_the_command_shows_the_preview_of_its_files(self):
        """@feedback-C2"""
        (self.folder / "steps.md").write_text("1. Launch a build.\n")
        code, out, _ = self.command("--reproduce-file", str(self.folder / "steps.md"))
        self.assertEqual(code, 0)
        self.assertIn("## To reproduce\n\n1. Launch a build.", out)
        self.assertEqual(self.writes(), [])


if __name__ == "__main__":
    unittest.main()
