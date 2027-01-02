"""Tests of the GitHub adapter: a fake runner records the commands and returns prepared answers."""

import json
import unittest

from runwright.adapters.github import KNOWN_FIELDS, GitHub, GitHubError
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.ports.code_host import IssueComment, ReviewComment

ISSUE_NODE = {
    "number": 7, "title": "FEAT-001", "body": "body", "state": "OPEN", "url": "https://github.com/o/r/issues/7",
    "labels": {"nodes": [{"name": "bug"}]}, "milestone": {"title": "M1"}, "issueType": {"name": "Feature"},
    "blockedBy": {"nodes": [{"number": 3}]}, "parent": {"number": 2},
    "issueFieldValues": {"nodes": [{"name": "medium", "field": {"name": "Runwright Size"}}, {}]},
}


def _review(id, state, body, submitted_at="2026-12-01T10:00:00Z", login="boss"):
    return {"id": id, "state": state, "body": body, "submitted_at": submitted_at, "user": {"login": login}}


def _comment(review_id, path, line, original_line, body):
    return {"pull_request_review_id": review_id, "path": path, "line": line, "original_line": original_line,
            "body": body}


def graphql(data):
    return json.dumps({"data": data})


class FakeRunner:
    """Returns the first answer whose pattern appears in the command; records everything."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, args, input=None):
        self.calls.append((args, input))
        text = " ".join(args)
        for pattern, answer in self.responses:
            if pattern in text:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        return ""

    def commands(self):
        return [" ".join(args) for args, _ in self.calls]


class SequenceRunner(FakeRunner):
    """Returns the answers in the order of the calls."""

    def __init__(self, *answers):
        super().__init__()
        self.answers = list(answers)

    def __call__(self, args, input=None):
        self.calls.append((args, input))
        return self.answers.pop(0)


class GitHubTest(unittest.TestCase):
    def test_get_issue_reads_type_fields_labels_and_blockers(self):
        runner = FakeRunner(("graphql", graphql({"repository": {"issue": ISSUE_NODE}})))
        issue = GitHub(runner).get_issue("o/r", 7)
        self.assertEqual((issue.title, issue.state, issue.type, issue.milestone), ("FEAT-001", "open", "Feature", "M1"))
        self.assertEqual(issue.labels, ["bug"])
        self.assertEqual(issue.fields, {"Runwright Size": "medium"})
        self.assertEqual(issue.blocked_by, [3])
        args = runner.calls[0][0]
        self.assertIn("owner=o", args)
        self.assertIn("name=r", args)
        self.assertIn("number=7", args)

    def test_issue_types_reads_the_names_of_the_repo_types(self):
        nodes = [{"name": "Bug"}, {"name": "Idea"}]
        runner = FakeRunner(("graphql", graphql({"repository": {"issueTypes": {"nodes": nodes}}})))
        self.assertEqual(GitHub(runner).issue_types("o/r"), ["Bug", "Idea"])
        self.assertIn("issueTypes", " ".join(runner.calls[0][0]))

    def test_permission_is_the_viewer_s_one_on_the_repo_in_lower_case(self):
        runner = FakeRunner(("graphql", graphql({"repository": {"viewerPermission": "MAINTAIN"}})))
        self.assertEqual(GitHub(runner).permission("o/r"), "maintain")
        args = runner.calls[0][0]
        self.assertIn("viewerPermission", " ".join(args))
        self.assertIn("owner=o", args)
        self.assertIn("name=r", args)

    def test_issue_field_options_reads_the_owner_fields_without_an_issue(self):
        nodes = [{"id": "F1", "name": "Runwright Status"}, {}, {"id": "F2", "name": "Runwright Size"}]
        runner = FakeRunner(("graphql", graphql({"repositoryOwner": {"id": "O", "issueFields": {"nodes": nodes}}})))
        self.assertEqual(GitHub(runner).issue_field_options("o/r"),
                         {"Runwright Status": [], "Runwright Size": []})
        args = runner.calls[0][0]
        self.assertIn("owner=o", args)
        self.assertNotIn("name=r", args)
        self.assertNotIn("issue(", " ".join(args))

    def test_secret_names_lists_the_actions_secrets_of_the_repo(self):
        runner = FakeRunner(("secret list", json.dumps([{"name": "A"}, {"name": "B"}])))
        self.assertEqual(GitHub(runner).secret_names("o/r"), ["A", "B"])
        self.assertEqual(runner.commands(), ["secret list -R o/r --json name"])

    def test_labels_lists_every_label_of_the_repo(self):
        runner = FakeRunner(("label list", json.dumps([{"name": "journey:a"}, {"name": "bug"}])))
        self.assertEqual(GitHub(runner).labels("o/r"), ["journey:a", "bug"])
        self.assertEqual(runner.commands(), ["label list --repo o/r --limit 1000 --json name"])

    def test_create_label_forces_so_that_a_concurrent_creation_is_harmless(self):
        runner = FakeRunner(("label create", ""))
        GitHub(runner).create_label("o/r", "capability:sharing")
        self.assertEqual(runner.commands(), ["label create capability:sharing --repo o/r --force"])

    def test_get_issue_missing_raises_an_error_in_english(self):
        runner = FakeRunner(("graphql", graphql({"repository": {"issue": None}})))
        with self.assertRaisesRegex(GitHubError, "not found"):
            GitHub(runner).get_issue("o/r", 9)

    def test_a_graphql_error_is_raised(self):
        runner = FakeRunner(("graphql", json.dumps({"errors": [{"message": "boom"}]})))
        with self.assertRaisesRegex(GitHubError, "boom"):
            GitHub(runner).get_issue("o/r", 1)

    def test_create_issue_builds_the_command_and_sets_the_blockers(self):
        runner = FakeRunner(
            ("issue create", "https://github.com/o/r/issues/7\n"),
            ("blocker: issue", graphql({"repository": {"issue": {"id": "I7"}, "blocker": {"id": "I3"}}})),
            ("addBlockedBy", graphql({"addBlockedBy": {}})),
            ("issueType", graphql({"repository": {"issue": ISSUE_NODE}})))
        issue = GitHub(runner).create_issue("o/r", "FEAT-001", "body", "Feature", "M1", [3])
        self.assertEqual(issue.number, 7)
        create, create_input = runner.calls[0]
        self.assertEqual(create, ["issue", "create", "--repo", "o/r", "--title", "FEAT-001", "--body-file", "-",
                                  "--type", "Feature", "--milestone", "M1"])
        self.assertEqual(create_input, "body")
        link = [args for args, _ in runner.calls if "addBlockedBy" in " ".join(args)][0]
        self.assertIn("issue=I7", link)
        self.assertIn("blocker=I3", link)

    def test_add_sub_issue_links_the_child_without_replacing_its_parent(self):
        runner = FakeRunner(
            ("child: issue", graphql({"repository": {"parent": {"id": "I2"}, "child": {"id": "I7"}}})),
            ("addSubIssue", graphql({"addSubIssue": {}})))
        GitHub(runner).add_sub_issue("o/r", 2, 7)
        link = [args for args, _ in runner.calls if "addSubIssue" in " ".join(args)][0]
        self.assertIn("parent=I2", link)
        self.assertIn("child=I7", link)
        self.assertNotIn("replaceParent", " ".join(link))

    def test_add_sub_issue_refuses_a_missing_issue_or_itself(self):
        runner = FakeRunner(("child: issue", graphql({"repository": {"parent": {"id": "I2"}, "child": None}})))
        with self.assertRaisesRegex(GitHubError, "issue not found"):
            GitHub(runner).add_sub_issue("o/r", 2, 7)
        with self.assertRaisesRegex(GitHubError, "its own sub-issue"):
            GitHub(runner).add_sub_issue("o/r", 2, 2)

    def test_create_issue_without_type_or_milestone_omits_them(self):
        runner = FakeRunner(("issue create", "https://github.com/o/r/issues/7"),
                            ("issueType", graphql({"repository": {"issue": ISSUE_NODE}})))
        GitHub(runner).create_issue("o/r", "t", "b")
        self.assertNotIn("--type", runner.calls[0][0])
        self.assertNotIn("--milestone", runner.calls[0][0])

    def test_create_issue_passes_one_label_flag_per_label(self):
        runner = FakeRunner(("issue create", "https://github.com/o/r/issues/7"),
                            ("issueType", graphql({"repository": {"issue": ISSUE_NODE}})))
        GitHub(runner).create_issue("o/r", "t", "b", labels=["a", "b"])
        self.assertEqual(runner.calls[0][0][-4:], ["--label", "a", "--label", "b"])

    def test_create_issue_refuses_to_block_itself(self):
        runner = FakeRunner(("issue create", "https://github.com/o/r/issues/7"))
        with self.assertRaisesRegex(GitHubError, "itself"):
            GitHub(runner).create_issue("o/r", "t", "b", blocked_by=[7])

    def test_find_issue_by_title_searches_open_and_closed_with_the_exact_title(self):
        runner = FakeRunner(
            ("issue list", json.dumps([{"number": 9, "title": "FEAT-001 bis"}, {"number": 7, "title": "FEAT-001"}])),
            ("issueType", graphql({"repository": {"issue": ISSUE_NODE}})))
        issue = GitHub(runner).find_issue_by_title("o/r", "FEAT-001")
        self.assertEqual(issue.number, 7)
        self.assertIn("--state all", runner.commands()[0])

    def test_find_issue_by_title_without_a_match_returns_none(self):
        runner = FakeRunner(("issue list", json.dumps([{"number": 9, "title": "other"}])))
        self.assertIsNone(GitHub(runner).find_issue_by_title("o/r", "FEAT-001"))

    def test_issues_with_label_reads_open_and_closed_with_their_body(self):
        listed = [{"number": 3, "title": "Defect", "body": "b", "state": "CLOSED", "labels": [{"name": "x"}], "url": "u"}]
        runner = FakeRunner(("issue list", json.dumps(listed)))
        [issue] = GitHub(runner).issues_with_label("o/r", "runwright:defect")
        self.assertEqual((issue.number, issue.state, issue.body, issue.labels), (3, "closed", "b", ["x"]))
        self.assertIn("--label runwright:defect --state all", runner.commands()[0])

    def test_reopen_issue(self):
        runner = FakeRunner()
        GitHub(runner).reopen_issue("o/r", 3)
        self.assertEqual(runner.commands(), ["issue reopen 3 --repo o/r"])

    def test_close_issue(self):
        runner = FakeRunner(("issue close", ""))
        GitHub(runner).close_issue("o/r", 3)
        self.assertEqual(runner.commands(), ["issue close 3 --repo o/r"])

    def test_comment_sends_the_body_on_standard_input(self):
        runner = FakeRunner()
        GitHub(runner).comment("o/r", 7, "hello")
        self.assertEqual(runner.calls[0], (["issue", "comment", "7", "--repo", "o/r", "--body-file", "-"], "hello"))

    def test_comment_returns_the_link_of_the_comment(self):
        runner = FakeRunner(("issue comment", "https://github.com/o/r/issues/7#issuecomment-12\n"))
        self.assertEqual("https://github.com/o/r/issues/7#issuecomment-12", GitHub(runner).comment("o/r", 7, "hello"))

    def test_edit_comment_patches_the_comment_with_the_body_on_standard_input(self):
        runner = FakeRunner()
        GitHub(runner).edit_comment("o/r", 12, "hello again")
        self.assertEqual(runner.calls[0], (["api", "--method", "PATCH", "repos/o/r/issues/comments/12", "-F", "body=@-"],
                                           "hello again"))

    def test_issue_comments_carry_their_id_and_link(self):
        pages = json.dumps([{"id": 12, "html_url": "https://u/12", "body": "first",
                             "created_at": "2026-12-01T10:00:00Z", "user": {"login": "boss"}}])
        [found] = GitHub(FakeRunner(("issues/7/comments", pages))).issue_comments("o/r", 7)
        self.assertEqual((12, "https://u/12"), (found.id, found.url))

    def test_the_fake_edits_the_comment_it_gave_the_link_of(self):
        host = FakeCodeHost()
        url = host.comment("o/r", 7, "hello")
        [posted] = host.issue_comments("o/r", 7)
        host.edit_comment("o/r", posted.id, "hello again")
        self.assertEqual([("hello again", url)], [(each.body, each.url) for each in host.issue_comments("o/r", 7)])

    def test_set_field_sets_the_issue_field(self):
        fields = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"issueFields": {"nodes": [
            {}, {"id": "F1", "name": "Runwright Size", "options": [{"id": "O1", "name": "small"}, {"id": "O2", "name": "medium"}]}]}}}
        runner = FakeRunner(("issueFields", graphql(fields)), ("setIssueFieldValue", graphql({})))
        GitHub(runner).set_field("o/r", 7, "Runwright Size", "medium")
        mutation = runner.calls[1][0]
        self.assertIn("issue=I7", mutation)
        self.assertIn("field=F1", mutation)
        self.assertIn("option=O2", mutation)

    def test_set_field_unknown_to_runwright_falls_back_on_a_label(self):
        fields = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"issueFields": {"nodes": []}}}
        runner = FakeRunner(("issueFields", graphql(fields)))
        GitHub(runner).set_field("o/r", 7, "Priority", "high")
        self.assertEqual(runner.commands()[1], "label create Priority:high --repo o/r --force")
        self.assertEqual(runner.commands()[2], "issue edit 7 --repo o/r --add-label Priority:high")

    def test_a_missing_runwright_field_is_created_on_first_use_then_set(self):
        missing = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": []}}}
        created = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": [
            {"id": "F9", "name": "Runwright Trust", "options": [{"id": "O1", "name": "full"}, {"id": "O2", "name": "review"}]}]}}}
        runner = SequenceRunner(graphql(missing), graphql(missing), graphql({}), graphql(created), graphql({}))
        GitHub(runner).set_field("o/r", 7, "Runwright Trust", "review")
        create = " ".join(runner.calls[2][0])
        self.assertIn("createIssueField", create)
        self.assertIn('name: "supervised"', create)
        self.assertIn("owner=U1", create)
        self.assertIn("option=O2", " ".join(runner.calls[4][0]))

    def test_c4_the_status_field_created_by_the_adapter_offers_rework(self):
        missing = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": []}}}
        created = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"id": "U1", "issueFields": {"nodes": [
            {"id": "F9", "name": "Runwright Status", "options": [{"id": "O1", "name": "rework"}]}]}}}
        runner = SequenceRunner(graphql(missing), graphql(missing), graphql({}), graphql(created), graphql({}))
        GitHub(runner).set_field("o/r", 7, "Runwright Status", "rework")
        self.assertIn('name: "rework"', " ".join(runner.calls[2][0]))

    def test_the_runwright_fields_offer_qualified_and_size_l(self):
        self.assertEqual(KNOWN_FIELDS["Runwright Status"], ["proposed", "qualified", "ready", "rework", "running", "to-approve", "approved", "blocked"])
        self.assertEqual(KNOWN_FIELDS["Runwright Size"], ["tiny", "small", "medium", "large"])

    def test_set_field_with_an_unknown_option_is_refused(self):
        fields = {"repository": {"issue": {"id": "I7"}}, "repositoryOwner": {"issueFields": {"nodes": [
            {"id": "F1", "name": "Runwright Size", "options": [{"id": "O1", "name": "small"}]}]}}}
        runner = FakeRunner(("issueFields", graphql(fields)))
        with self.assertRaisesRegex(GitHubError, "no option 'XL'"):
            GitHub(runner).set_field("o/r", 7, "Runwright Size", "XL")

    def test_add_label_creates_then_sets(self):
        runner = FakeRunner()
        GitHub(runner).add_label("o/r", 7, "ready")
        self.assertEqual(runner.commands(), ["label create ready --repo o/r --force",
                                             "issue edit 7 --repo o/r --add-label ready"])

    def test_remove_label_removes_it_from_the_issue(self):
        runner = FakeRunner()
        GitHub(runner).remove_label("o/r", 7, "verdict:reshape")
        self.assertEqual(runner.commands(), ["issue edit 7 --repo o/r --remove-label verdict:reshape"])

    def test_set_issue_type_edits_the_type_of_the_issue(self):
        runner = FakeRunner()
        GitHub(runner).set_issue_type("o/r", 7, "Idea")
        self.assertEqual(runner.commands(), ["issue edit 7 --repo o/r --type Idea"])

    def test_an_issue_carries_its_parent_or_none(self):
        runner = FakeRunner(("graphql", graphql({"repository": {"issue": ISSUE_NODE}})))
        self.assertEqual(GitHub(runner).get_issue("o/r", 7).parent, 2)
        orphan = {**ISSUE_NODE, "parent": None}
        runner = FakeRunner(("graphql", graphql({"repository": {"issue": orphan}})))
        self.assertIsNone(GitHub(runner).get_issue("o/r", 7).parent)

    def test_sub_issues_reads_the_direct_sub_issues_in_order(self):
        data = {"repository": {"issue": {"subIssues": {"nodes": [ISSUE_NODE, {**ISSUE_NODE, "number": 9}]}}}}
        runner = FakeRunner(("subIssues(", graphql(data)))
        self.assertEqual([issue.number for issue in GitHub(runner).sub_issues("o/r", 2)], [7, 9])
        runner = FakeRunner(("subIssues(", graphql({"repository": {"issue": None}})))
        self.assertEqual(GitHub(runner).sub_issues("o/r", 2), [])

    def test_milestone_issues_reads_the_issues_of_the_milestone(self):
        data = {"repository": {"milestones": {"nodes": [
            {"title": "M10", "issues": {"nodes": []}}, {"title": "M1", "issues": {"nodes": [ISSUE_NODE]}}]}}}
        runner = FakeRunner(("milestones(", graphql(data)))
        issues = GitHub(runner).milestone_issues("o/r", "M1")
        self.assertEqual([issue.number for issue in issues], [7])
        self.assertEqual(GitHub(FakeRunner(("milestones(", graphql(data)))).milestone_issues("o/r", "M2"), [])

    def test_issues_with_field_returns_the_open_issues_of_the_value_over_all_pages(self):
        other = {**ISSUE_NODE, "number": 8, "issueFieldValues": {"nodes": [
            {"name": "ready", "field": {"name": "Status"}}]}}
        labelled = {**ISSUE_NODE, "number": 9, "labels": {"nodes": [{"name": "Status:ready"}]}}
        first = {"repository": {"issues": {"pageInfo": {"hasNextPage": True, "endCursor": "C1"},
                                           "nodes": [ISSUE_NODE, other]}}}
        second = {"repository": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                            "nodes": [labelled]}}}
        runner = FakeRunner(("after=C1", graphql(second)), ("states: OPEN", graphql(first)))
        found = GitHub(runner).issues_with_field("o/r", "Status", "ready")
        self.assertEqual([issue.number for issue in found], [8, 9])
        self.assertEqual(len(runner.calls), 2)

    def test_find_pull_request_filters_by_branch(self):
        listed = json.dumps([{"number": 4, "headRefName": "runwright/7", "state": "MERGED", "url": "u"}])
        runner = FakeRunner(("pr list", listed))
        pr = GitHub(runner).find_pull_request("o/r", "runwright/7")
        self.assertEqual((pr.number, pr.branch, pr.state), (4, "runwright/7", "merged"))
        self.assertIn("--head runwright/7", runner.commands()[0])
        self.assertIsNone(GitHub(FakeRunner(("pr list", "[]"))).find_pull_request("o/r", "x"))

    def test_open_pull_request_creates_then_reads_back(self):
        listed = json.dumps([{"number": 4, "headRefName": "runwright/7", "state": "OPEN", "url": "u"}])
        runner = FakeRunner(("pr list", listed))
        pr = GitHub(runner).open_pull_request("o/r", "runwright/7", "title", "body")
        self.assertEqual(pr.number, 4)
        self.assertEqual(runner.calls[0], (["pr", "create", "--repo", "o/r", "--head", "runwright/7", "--title", "title",
                                            "--body-file", "-"], "body"))

    def _ci(self, checks):
        runner = FakeRunner(("statusCheckRollup", json.dumps({"statusCheckRollup": checks})))
        return GitHub(runner).ci_status("o/r", 4)

    def test_ci_status_none_without_a_check(self):
        self.assertEqual(self._ci([]), "none")

    def test_ci_status_green(self):
        self.assertEqual(self._ci([{"status": "COMPLETED", "conclusion": "SUCCESS"},
                                   {"__typename": "StatusContext", "state": "SUCCESS"}]), "green")

    def test_ci_status_red_wins_over_pending(self):
        self.assertEqual(self._ci([{"status": "IN_PROGRESS"}, {"status": "COMPLETED", "conclusion": "FAILURE"}]), "red")

    def test_ci_status_pending(self):
        self.assertEqual(self._ci([{"status": "COMPLETED", "conclusion": "SUCCESS"}, {"status": "QUEUED"}]), "pending")

    def test_failed_checks_reads_the_red_checks_and_the_end_of_their_log(self):
        rollup = [{"name": "unit", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": "https://gh/o/r/actions/runs/9/job/1"},
                  {"name": "lint", "status": "COMPLETED", "conclusion": "FAILURE", "detailsUrl": "https://gh/o/r/actions/runs/9/job/2"}]
        runner = FakeRunner(("statusCheckRollup", json.dumps({"statusCheckRollup": rollup})),
                            ("run view", "x" * 5000 + "E501 too long"))
        [check] = GitHub(runner).failed_checks("o/r", 4)
        self.assertEqual(("lint", "https://gh/o/r/actions/runs/9/job/2"), (check["name"], check["link"]))
        self.assertTrue(check["log"].endswith("E501 too long"))
        self.assertEqual(4000, len(check["log"]))
        self.assertIn("run view --job 2 --repo o/r --log-failed", runner.commands()[1])

    def test_failed_checks_without_a_readable_log_keeps_the_check(self):
        rollup = [{"name": "ext", "state": "FAILURE", "__typename": "StatusContext", "targetUrl": "https://ext/1"}]
        runner = FakeRunner(("statusCheckRollup", json.dumps({"statusCheckRollup": rollup})))
        self.assertEqual([{"name": "ext", "link": "https://ext/1", "log": ""}], GitHub(runner).failed_checks("o/r", 4))

    def test_mergeable_is_read_in_lowercase(self):
        runner = FakeRunner(("mergeable", json.dumps({"mergeable": "CONFLICTING"})))
        self.assertEqual("conflicting", GitHub(runner).mergeable("o/r", 4))

    def test_rerun_ci_reruns_the_failed_runs_of_the_branch(self):
        runner = FakeRunner(
            ("pr view", json.dumps({"number": 4, "headRefName": "runwright/7", "state": "OPEN", "url": ""})),
            ("run list", json.dumps([{"databaseId": 11, "conclusion": "failure"},
                                     {"databaseId": 12, "conclusion": "success"}])))
        GitHub(runner).rerun_ci("o/r", 4)
        self.assertEqual(runner.commands()[-1], "run rerun 11 --repo o/r --failed")
        self.assertEqual(len([c for c in runner.commands() if c.startswith("run rerun")]), 1)

    def test_merge_as_squash_with_branch_deletion(self):
        runner = FakeRunner()
        GitHub(runner).merge("o/r", 4)
        self.assertEqual(runner.calls[0][0], ["pr", "merge", "4", "--repo", "o/r", "--squash", "--delete-branch"])

    def test_pull_request_reads_a_pr(self):
        runner = FakeRunner(("pr view", json.dumps({"number": 4, "headRefName": "b", "state": "CLOSED", "url": "u"})))
        pr = GitHub(runner).pull_request("o/r", 4)
        self.assertEqual((pr.number, pr.branch, pr.state, pr.url), (4, "b", "closed", "u"))

    def test_pull_request_names_the_commit_it_is_on(self):
        answer = {"number": 4, "headRefName": "b", "state": "OPEN", "url": "u", "headRefOid": "abc123"}
        runner = FakeRunner(("pr view", json.dumps(answer)))
        self.assertEqual("abc123", GitHub(runner).pull_request("o/r", 4).head)
        self.assertIn("headRefOid", runner.commands()[0])

    def test_change_requests_reads_the_reviews_and_their_comments_over_all_pages(self):
        reviews = (json.dumps([_review(2, "CHANGES_REQUESTED", "Rename x", "2026-12-02T10:00:00Z")])
                   + json.dumps([_review(1, "CHANGES_REQUESTED", "Older", "2026-12-01T10:00:00Z")]))
        comments = (json.dumps([_comment(2, "a.py", 12, None, "too long"), _comment(9, "z.py", 1, 1, "other review")])
                    + json.dumps([_comment(2, "b.py", None, 7, "outdated"), _comment(2, "c.py", None, None, "file")]))
        runner = FakeRunner(("pulls/5/reviews", reviews), ("pulls/5/comments", comments),
                            ("pr view", json.dumps({"author": {"login": "boss"}})))
        found = GitHub(runner).change_requests("o/r", 5)
        self.assertEqual([(r.id, r.body, r.submitted_at) for r in found],
                         [(1, "Older", "2026-12-01T10:00:00Z"), (2, "Rename x", "2026-12-02T10:00:00Z")])
        self.assertEqual(found[0].comments, [])
        self.assertEqual(found[1].comments, [ReviewComment("a.py", 12, "too long"), ReviewComment("b.py", 7, "outdated"),
                                             ReviewComment("c.py", None, "file")])
        self.assertEqual(runner.commands(), ["api --paginate repos/o/r/pulls/5/reviews",
                                             "pr view 5 --repo o/r --json author",
                                             "api --paginate repos/o/r/pulls/5/comments"])

    def test_issue_comments_reads_all_pages_without_a_date_filter(self):
        pages = (json.dumps([{"body": "first", "created_at": "2026-12-01T10:00:00Z", "user": {"login": "boss"}}])
                 + json.dumps([{"body": "second", "created_at": "2026-12-02T10:00:00Z", "user": None}]))
        runner = FakeRunner(("issues/7/comments", pages))
        found = GitHub(runner).issue_comments("o/r", 7)
        self.assertEqual([IssueComment("first", "2026-12-01T10:00:00Z", "boss"), IssueComment("second", "2026-12-02T10:00:00Z", "")], found)
        self.assertEqual(["api --paginate repos/o/r/issues/7/comments"], runner.commands())

    def test_change_requests_without_a_counting_review_does_not_read_the_comments(self):
        runner = FakeRunner(("pulls/5/reviews", "[]"), ("pr view", json.dumps({"author": {"login": "boss"}})))
        self.assertEqual(GitHub(runner).change_requests("o/r", 5), [])
        self.assertNotIn("api --paginate repos/o/r/pulls/5/comments", runner.commands())

    def test_change_requests_counts_the_revise_commented_by_the_pr_author_without_its_prefix(self):
        reviews = [_review(1, "COMMENTED", "/revise use the store")]
        runner = FakeRunner(("pulls/5/reviews", json.dumps(reviews)), ("pulls/5/comments", "[]"),
                            ("pr view", json.dumps({"author": {"login": "boss"}})))
        self.assertEqual([r.body for r in GitHub(runner).change_requests("o/r", 5)], ["use the store"])
        self.assertIn("pr view 5 --repo o/r --json author", runner.commands())

    def test_change_requests_ignores_the_other_reviews(self):
        reviews = [_review(1, "APPROVED", "/revise ok"), _review(2, "COMMENTED", "a thought"),
                   _review(3, "COMMENTED", "/revise no", login="someone"), _review(4, "DISMISSED", "old")]
        runner = FakeRunner(("pulls/5/reviews", json.dumps(reviews)),
                            ("pr view", json.dumps({"author": {"login": "boss"}})))
        self.assertEqual(GitHub(runner).change_requests("o/r", 5), [])

    def test_can_write_asks_github_for_the_permission_of_the_login(self):
        for permission, expected in (("admin", True), ("write", True), ("read", False), ("none", False)):
            with self.subTest(permission):
                runner = FakeRunner(("collaborators/ana/permission", json.dumps({"permission": permission})))
                self.assertIs(expected, GitHub(runner).can_write("o/r", "ana"))
                self.assertEqual(["api repos/o/r/collaborators/ana/permission"], runner.commands())

    def test_change_requests_carry_the_author_and_link_of_each_review(self):
        review = {**_review(1, "CHANGES_REQUESTED", "x", login="ana"), "html_url": "https://github.com/o/r/pull/5#r1"}
        runner = FakeRunner(("pulls/5/reviews", json.dumps([review])), ("pulls/5/comments", "[]"),
                            ("pr view", json.dumps({"author": {"login": "boss"}})))
        [found] = GitHub(runner).change_requests("o/r", 5)
        self.assertEqual(("ana", "https://github.com/o/r/pull/5#r1"), (found.author, found.url))

    def test_the_runner_error_propagates(self):
        runner = FakeRunner(("pr merge", GitHubError("merge refused")))
        with self.assertRaisesRegex(GitHubError, "merge refused"):
            GitHub(runner).merge("o/r", 4)


if __name__ == "__main__":
    unittest.main()
