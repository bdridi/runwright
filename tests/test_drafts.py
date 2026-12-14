"""The format of the issues published by shaping (`runwright/drafts.py`, ADR 0005)."""

import json
import unittest
from types import SimpleNamespace

from runwright import actions, drafts
from runwright.adapters.fake_code_host import FakeCodeHost

DRAFTS = [{"key": "b", "title": "Export", "body": "Do it", "spec": "features/export.md", "repos": ["api", "web"],
           "type": "Feature", "size": "medium", "milestone": "v1", "blocked_by": ["a", 5]},
          {"key": "a", "title": "Prepare the café"}]
CONFIG = {"fields": {"status": "Legacy status", "size": "Legacy size"},
          "queue": {"proposed": "to validate", "publish_as": "ready"}}


def _published_bodies(pile: list[dict], config: dict) -> dict:
    """The bodies `publish_issues` writes, by title, through the fake code host."""
    host = FakeCodeHost()
    ctx = SimpleNamespace(state=SimpleNamespace(project="acme/app", issue=None, mission=None, context={"drafts": pile}),
                          ports=SimpleNamespace(code_host=host), config=config, repo={"name": "app"})
    actions.publish_issues(ctx)
    return {issue.title: issue.body for issue in host.issues.values()}


def _description(pile: list[dict]) -> str:
    """The description of a specs pull request: prose around the drafts block, with CRLF line endings."""
    block = json.dumps({"drafts": pile}, ensure_ascii=False, indent=2)
    return f"Specs of the export.\n\n```json # runwright-drafts\n{block}\n```\n\nMerge me.\n".replace("\n", "\r\n")


class AnsweredTest(unittest.TestCase):
    def test_c3_the_given_answers(self):
        self.assertEqual([120, 123], drafts.answered({"key": "a", "answers": [120, 123]}, 5))

    def test_c3_without_the_key_the_run_issue_answers(self):
        self.assertEqual([5], drafts.answered({"key": "a"}, 5))

    def test_c3_without_the_key_and_without_an_issue_nothing_is_answered(self):
        self.assertEqual([], drafts.answered({"key": "a"}, None))

    def test_c3_an_empty_list_answers_nothing(self):
        self.assertEqual([], drafts.answered({"key": "a", "answers": []}, 5))

    def test_c3_a_non_integer_is_refused_with_the_draft_key(self):
        for bad in (["120"], "120", [0], [True], [1.5]):
            with self.assertRaisesRegex(ValueError, "draft a: answers must list issue numbers"):
                drafts.answered({"key": "a", "answers": bad}, None)


class OrderTest(unittest.TestCase):
    def test_a_draft_goes_after_those_it_depends_on(self):
        pile = [{"key": "c", "blocked_by": ["b", 5]}, {"key": "b", "blocked_by": ["a"]}, {"key": "a"}]
        self.assertEqual(["a", "b", "c"], [draft["key"] for draft in drafts.in_dependency_order(pile)])

    def test_a_circular_dependency_is_refused(self):
        pile = [{"key": "a", "blocked_by": ["b"]}, {"key": "b", "blocked_by": ["a"]}]
        with self.assertRaisesRegex(ValueError, "circular dependency between drafts: a, b"):
            drafts.in_dependency_order(pile)


class SpecLinkTest(unittest.TestCase):
    def test_the_issue_links_the_spec_under_the_project_specs_root(self):
        bodies = _published_bodies([{"key": "a", "title": "Export", "spec": "docs/specs/features/export.md"}], CONFIG)
        self.assertIn("Spec: https://github.com/acme/app/blob/main/docs/specs/features/export.md", bodies["Export"])


class ReadTest(unittest.TestCase):
    def test_a_drafts_json_or_a_list_are_read(self):
        self.assertEqual(DRAFTS, drafts.read(json.dumps({"drafts": DRAFTS})))
        self.assertEqual(DRAFTS, drafts.read(json.dumps(DRAFTS)))

    def test_the_block_of_a_description_is_read_like_the_json(self):
        pile = [{**DRAFTS[1], "body": "Run it:\n```sh\nmake\n```"}]
        self.assertEqual(pile, drafts.read(_description(pile)))

    def test_a_text_without_drafts_is_refused(self):
        for text in ("Specs only.", "42", '{"other": []}'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "no runwright-drafts block"):
                drafts.read(text)

    def test_an_unreadable_block_is_said(self):
        with self.assertRaisesRegex(ValueError, "unreadable runwright-drafts block"):
            drafts.read("```json # runwright-drafts\n[{\n```\n")


class IssuesTest(unittest.TestCase):
    def test_the_body_is_the_one_publish_issues_writes(self):
        given = {issue["title"]: issue["body"] for issue in drafts.issues(DRAFTS, CONFIG, "acme/app")}
        self.assertEqual(_published_bodies(DRAFTS, CONFIG), given)

    def test_the_issues_come_out_in_order_with_the_config_fields_as_proposed(self):
        first, second = drafts.issues(DRAFTS, CONFIG, "acme/app")
        self.assertEqual({"key": "a", "title": "Prepare the café", "body": "", "type": None, "milestone": None, "blocked_by": [],
                          "status": {"field": "Legacy status", "value": "to validate"}, "size": None}, first)
        self.assertEqual(("b", "Feature", "v1", ["a", 5], {"field": "Legacy size", "value": "medium"}),
                         tuple(second[name] for name in ("key", "type", "milestone", "blocked_by", "size")))

    def test_without_a_project_config_they_are_ordinary_issues(self):
        plain = drafts.issues(DRAFTS, None, "acme/app")[1]
        self.assertEqual([None] * 4, [plain[name] for name in ("type", "milestone", "status", "size")])
        self.assertEqual(("Export", ["a", 5]), (plain["title"], plain["blocked_by"]))
        self.assertIn("Spec: https://github.com/acme/app/blob/main/features/export.md", plain["body"])
        self.assertIn("```toml # runwright", plain["body"])


if __name__ == "__main__":
    unittest.main()
