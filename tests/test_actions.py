import os
import tempfile
import unittest
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from runwright import actions, choices, issue_block
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.git_worktrees import GitWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import RunState
from tests.test_git_worktrees import origin_and_clone


@dataclass
class _Issue:
    number: int
    title: str
    body: str = ""
    blocked_by: list = field(default_factory=list)
    fields: dict = field(default_factory=dict)
    type: str | None = None
    state: str = "open"
    parent: int | None = None


class _Host:
    """Minimal double of the code_host."""

    def __init__(self):
        self.issues, self.fields, self.comments, self.prs = {}, [], [], {}
        self.ci, self.merged, self.next = "green", [], 1
        self.head = ""
        self.closed, self.merge_state = [], "mergeable"
        self.created_with, self.sub_issued = [], []
        self.writes = []  # fields and sub-issue links, in the order they were written

    def get_issue(self, project, number):
        return self.issues.setdefault(number, _Issue(number, "Add the User's home page é"))

    def find_issue_by_title(self, project, title):
        return next((i for i in self.issues.values() if i.title == title), None)

    def create_issue(self, project, title, body, type=None, milestone=None, blocked_by=None):
        issue = _Issue(self.next + 100, title, body, list(blocked_by or []))
        self.created_with.append({"title": title, "milestone": milestone})
        self.next += 1
        self.issues[issue.number] = issue
        return issue

    def add_sub_issue(self, project, parent, child):
        self.sub_issued.append((parent, child))
        self.writes.append("sub-issue")
        self.issues[child].parent = parent

    def close_issue(self, project, number):
        self.closed.append(number)
        self.issues[number].state = "closed"

    def set_field(self, project, number, name, value):
        self.fields.append((number, name, value))
        self.writes.append(name)

    def comment(self, project, number, body):
        self.comments.append((number, body))

    def find_pull_request(self, project, branch):
        return self.prs.get(branch)

    def open_pull_request(self, project, branch, title, body):
        pr = SimpleNamespace(number=7, branch=branch, state="open", title=title, body=body, url="https://fake/pr/7")
        self.prs[branch] = pr
        return pr

    def ci_status(self, project, pr):
        return self.ci

    def failed_checks(self, project, pr):
        return getattr(self, "failed", [])

    def mergeable(self, project, pr):
        return self.merge_state

    def pull_request(self, project, pr):
        return SimpleNamespace(number=pr, state="merged" if pr in self.merged else "open", head=self.head)

    def merge(self, project, pr):
        self.merged.append(pr)


class _LabelHost(_Host):
    """The double, with the repo's labels."""

    def __init__(self):
        super().__init__()
        self.repo_labels, self.created_labels = [], []

    def labels(self, project):
        return list(self.repo_labels)

    def create_label(self, project, label):
        self.created_labels.append(label)
        self.repo_labels.append(label)


_TRUST = {"trust": {"default": "review", "full": {"*": "skip"}, "review": {"*": "park"},
                    "supervised": {"*": "ask"}}}


class _Worktrees:
    def __init__(self):
        self.created, self.removed, self.groups, self.foreign = [], [], [], []

    def create(self, repo_path, branch, group):
        self.created.append((repo_path, branch))
        self.groups.append(group)
        return f"{repo_path}-wt"

    def keeps(self, path):
        return path in self.foreign

    def remove(self, path):
        self.removed.append(path)


class _Store:
    def __init__(self, missions):
        self.missions, self.live = missions, []

    def runs(self, project=None, live_only=False):
        return self.live

    def mission(self, mission_id):
        return self.missions.get(mission_id)


def _ctx(config=None, issue=42, context=None, family="building", request=None, mission=None, missions=None,
         trust="review"):
    state = SimpleNamespace(id="r1", project="acme/app", issue=issue, request=request, family=family,
                            context=context or {}, mission=mission, trust=trust)
    ports = SimpleNamespace(code_host=_Host(), worktrees=_Worktrees(), store=_Store(missions or {}), config=config or {})
    return SimpleNamespace(state=state, ports=ports, config=config or {}, repo={"name": "app", "path": "/repo"})


class TestMarkQualified(unittest.TestCase):
    def test_sets_qualified_and_replays_without_changing_its_mind(self):
        ctx = _ctx()
        self.assertEqual(["ok", "ok"], [actions.mark_qualified(ctx).result for _ in range(2)])
        self.assertEqual({(42, "Runwright Status", "qualified")}, set(ctx.ports.code_host.fields))

    def test_a_field_that_refuses_the_value_returns_red_with_the_message(self):
        ctx = _ctx()
        ctx.ports.code_host.set_field = mock.Mock(side_effect=RuntimeError("has no option 'qualified'"))
        outcome = actions.mark_qualified(ctx)
        self.assertEqual(("red", {"reason": "has no option 'qualified'"}), (outcome.result, outcome.data))


class TestPublishedTrust(unittest.TestCase):
    def publish(self, drafts, trust="review", config=_TRUST):
        self.ctx = _ctx(config=config, issue=None, context={"drafts": drafts}, trust=trust)
        self.host = self.ctx.ports.code_host
        actions.publish_issues(self.ctx)

    def levels(self):
        return {self.host.issues[number].title: value for number, name, value in self.host.fields
                if name == "Runwright Trust"}

    def test_c1_the_trust_is_written_between_the_size_and_the_status(self):
        self.publish([{"key": "a", "title": "A", "size": "small", "trust": "supervised"}])
        self.assertEqual(["Runwright Size", "Runwright Trust", "Runwright Status"], self.host.writes)

    def test_c2_each_draft_takes_its_own_level(self):
        self.publish([{"key": "a", "title": "A", "trust": "full"}, {"key": "b", "title": "B", "trust": "review"},
                      {"key": "c", "title": "C", "trust": "full"}], trust="interactive")
        self.assertEqual({"A": "full", "B": "review", "C": "full"}, self.levels())

    def test_c3_a_run_without_the_director_creates_nothing_when_one_draft_loosens(self):
        with self.assertRaisesRegex(ValueError, "draft 'b': trust 'full' is looser than the project's default 'review'"):
            self.publish([{"key": "a", "title": "A"}, {"key": "b", "title": "B", "trust": "full"}])
        self.assertEqual(({}, []), (self.host.issues, self.host.writes))

    def test_c3_an_unknown_level_creates_nothing_even_with_the_director(self):
        with self.assertRaisesRegex(ValueError, "draft 'a': unknown trust level 'blind'"):
            self.publish([{"key": "a", "title": "A", "trust": "blind"}], trust="interactive")
        self.assertEqual({}, self.host.issues)

    def test_c3_a_missing_renamed_trust_field_creates_nothing(self):
        config = {**_TRUST, "fields": {"trust": "Confidence"}}
        with mock.patch.object(_Host, "issue_field_options", create=True, return_value={}):
            with self.assertRaisesRegex(ValueError, "no issue field 'Confidence'"):
                self.publish([{"key": "a", "title": "A", "trust": "supervised"}], config=config)
        self.assertEqual({}, self.host.issues)

    def test_c1_an_issue_that_has_a_status_keeps_its_trust(self):
        ctx = _ctx(config=_TRUST, issue=None, context={"drafts": [{"key": "a", "title": "A", "trust": "supervised"}]})
        ctx.ports.code_host.issues[101] = _Issue(101, "A", fields={"Runwright Status": "running"})
        actions.publish_issues(ctx)
        self.assertEqual([], ctx.ports.code_host.writes)

    def test_c1_a_trust_that_cannot_be_written_leaves_the_issue_without_a_status(self):
        def refuse_the_trust(host, project, number, name, value):
            if name == "Runwright Trust":
                raise RuntimeError("no such option")
            host.writes.append(name)

        with mock.patch.object(_Host, "set_field", refuse_the_trust):
            with self.assertRaisesRegex(RuntimeError, "no such option"):
                self.publish([{"key": "a", "title": "A", "trust": "supervised"}])
        self.assertEqual([], self.host.writes)


class TestShapedOpportunity(unittest.TestCase):
    DRAFTS = [{"key": "a", "title": "One"}, {"key": "b", "title": "Two"}]

    def publish(self, kind="Opportunity", issue=42, times=1):
        ctx = _ctx(family="shaping", issue=issue, context={"drafts": self.DRAFTS})
        host = ctx.ports.code_host
        if issue is not None:
            host.get_issue("acme/app", issue).type = kind
        for _ in range(times):
            actions.publish_issues(ctx)
        return host

    def test_the_shaped_opportunity_is_commented_and_closed_only_once(self):
        host = self.publish(times=2)
        self.assertEqual([(42, "Shaped into #101, #102")], host.comments)
        self.assertEqual([42], host.closed)

    def _answering(self, drafts, kinds=None, times=1):
        ctx = _ctx(family="shaping", issue=None, context={"drafts": drafts})
        for number, kind in (kinds or {120: "Idea", 123: "Need"}).items():
            ctx.ports.code_host.get_issue("acme/app", number).type = kind
        for _ in range(times):
            actions.publish_issues(ctx)
        return ctx.ports.code_host

    def test_c4_each_answered_idea_and_need_is_commented_with_its_own_drafts_and_closed_once(self):
        host = self._answering([{"key": "a", "title": "One", "answers": [120]},
                                {"key": "b", "title": "Two", "answers": [123]}], times=2)
        self.assertEqual([(120, "Shaped into #101"), (123, "Shaped into #102")], host.comments)
        self.assertEqual([120, 123], host.closed)

    def test_c4_one_draft_answering_two_issues_closes_both(self):
        host = self._answering([{"key": "a", "title": "One", "answers": [120, 123]}])
        self.assertEqual([(120, "Shaped into #101"), (123, "Shaped into #101")], host.comments)

    def test_c4_an_answered_feature_stays_open_without_a_comment(self):
        host = self._answering([{"key": "a", "title": "One", "answers": [120]}], kinds={120: "Feature"})
        self.assertEqual(([], []), (host.comments, host.closed))

    def test_c4_an_already_closed_answered_issue_is_left_alone(self):
        ctx = _ctx(family="shaping", issue=None, context={"drafts": [{"key": "a", "title": "One", "answers": [120]}]})
        issue = ctx.ports.code_host.get_issue("acme/app", 120)
        issue.type, issue.state = "Idea", "closed"
        actions.publish_issues(ctx)
        self.assertEqual(([], []), (ctx.ports.code_host.comments, ctx.ports.code_host.closed))

    def test_c4_a_draft_without_answers_closes_the_run_issue(self):
        ctx = _ctx(family="shaping", issue=42, context={"drafts": [{"key": "a", "title": "One"},
                                                                    {"key": "b", "title": "Two", "answers": [120]}]})
        ctx.ports.code_host.get_issue("acme/app", 42).type = "Opportunity"
        ctx.ports.code_host.get_issue("acme/app", 120).type = "Idea"
        actions.publish_issues(ctx)
        self.assertEqual([(42, "Shaped into #101"), (120, "Shaped into #102")], ctx.ports.code_host.comments)

    def test_c4_invalid_answers_fail_before_any_comment(self):
        ctx = _ctx(family="shaping", issue=None, context={"drafts": [{"key": "a", "title": "One", "answers": ["x"]}]})
        with self.assertRaisesRegex(ValueError, "draft a: answers must list issue numbers"):
            actions.publish_issues(ctx)
        self.assertEqual(([], {}), (ctx.ports.code_host.comments, ctx.ports.code_host.issues))

    def test_another_issue_or_no_issue_stays_intact(self):
        for host in (self.publish(kind="Feature"), self.publish(issue=None)):
            self.assertEqual(([], []), (host.comments, host.closed))


class TestActions(unittest.TestCase):
    def test_worktree_names_the_branch_with_the_number_and_an_ascii_slug(self):
        ctx = _ctx()
        r = actions.worktree(ctx)
        self.assertEqual(r.result, "ok")
        mine = ctx.state.context["repos"]["app"]
        self.assertEqual(mine["branch"], "chore/42-add-the-user-s-home-page")
        self.assertEqual(mine["worktree"], "/repo-wt")

    def test_replayed_worktree_recreates_nothing(self):
        ctx = _ctx()
        actions.worktree(ctx)
        actions.worktree(ctx)
        self.assertEqual(len(ctx.ports.worktrees.created), 1)

    def worktree_group(self, config) -> str:
        ctx = _ctx(config)
        actions.worktree(ctx)
        return ctx.ports.worktrees.groups[0]

    def test_the_worktree_of_a_single_repo_project_is_asked_under_the_project_name(self):
        self.assertEqual("app", self.worktree_group({"repos": [{"name": "server", "path": "/repo"}]}))

    def test_the_worktree_of_a_project_with_several_repos_is_asked_under_the_project_then_the_repo(self):
        """The repos of one project share the branch name: without the repo, they would share the folder."""
        repos = [{"name": "app", "path": "/repo"}, {"name": "web", "path": "/web"}]
        self.assertEqual("app/app", self.worktree_group({"repos": repos}))

    def test_the_worktree_of_a_registered_project_is_asked_under_its_alias(self):
        self.assertEqual("orchard", self.worktree_group({"projects": {"orchard": {"project": "acme/app"}}}))

    def test_proof_without_a_command_is_red_with_the_reason(self):
        r = actions.proof(_ctx({"proof": {"command": ""}}))
        self.assertEqual(r.result, "red")
        self.assertIn("no proof command", r.data["reason"])

    def test_proof_runs_the_command_in_the_worktree(self):
        ctx = _ctx({"proof": {"command": "make test"}}, context={"repos": {"app": {"worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "all good")) as run:
            r = actions.proof(ctx)
        self.assertEqual(r.result, "ok")
        self.assertEqual(run.call_args.args[:2], ("make test", "/wt"))

    def test_proof_takes_the_repo_command_before_the_project_one(self):
        ctx = _ctx({"proof": {"command": "make test"}}, context={"repos": {"app": {"worktree": "/wt"}}})
        ctx.repo["proof"] = "./gradlew test"
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            actions.proof(ctx)
        self.assertEqual(run.call_args.args[0], "./gradlew test")

    def test_failed_proof_keeps_the_end_of_the_output(self):
        ctx = _ctx({"proof": {"command": "make test"}}, context={"repos": {"app": {"worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(1, "x" * 10000 + "FIN")):
            r = actions.proof(ctx)
        self.assertEqual(r.result, "red")
        self.assertTrue(r.data["output"].endswith("FIN"))
        self.assertLessEqual(len(r.data["output"]), actions.OUTPUT_TAIL)

    def test_push_pushes_the_branch_from_the_worktree(self):
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt", "branch": "runwright/1-x"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            r = actions.push(ctx)
        self.assertEqual(r.result, "ok")
        self.assertEqual([mock.call(["git", "push", "-u", "origin", "HEAD:refs/heads/runwright/1-x"], "/wt"),
                          mock.call(["git", "rev-parse", "HEAD"], "/wt")], run.call_args_list)  # then the noted commit

    def test_refused_push_is_red(self):
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt", "branch": "b"}}})
        with mock.patch.object(actions, "_run", return_value=(1, "rejected")):
            self.assertEqual(actions.push(ctx).result, "red")

    def test_open_pull_request_opens_with_closes_then_reuses(self):
        ctx = _ctx(context={"repos": {"app": {"branch": "runwright/42-x"}}})
        first = actions.open_pull_request(ctx)
        again = actions.open_pull_request(ctx)
        self.assertEqual(ctx.state.context["repos"]["app"]["pr"], 7)
        self.assertEqual(ctx.state.context["repos"]["app"]["pr_url"], "https://fake/pr/7")
        self.assertIn("Closes #42", ctx.ports.code_host.prs["runwright/42-x"].body)
        self.assertTrue(again.data["reused"])
        self.assertNotIn("reused", first.data)

    def test_worktree_of_a_shaping_without_issue_names_the_branch_with_the_short_id_and_the_request(self):
        ctx = _ctx(issue=None, family="shaping", request="A wish list")
        ctx.state.id = "shape-req-ab12"
        actions.worktree(ctx)
        self.assertEqual("shape/ab12-a-wish-list", ctx.state.context["repos"]["app"]["branch"])

    def test_open_pull_request_of_a_shaping_closes_nothing(self):
        ctx = _ctx(issue=None, family="shaping", request="Wishlist", context={"repos": {"app": {"branch": "b"}}})
        actions.open_pull_request(ctx)
        pr = ctx.ports.code_host.prs["b"]
        self.assertEqual("Wishlist", pr.title)
        self.assertNotIn("Closes", pr.body)

    def test_sync_base_push_and_wait_ci_play_all_the_repos_in_play(self):
        for action in (actions.sync_base, actions.push, actions.wait_ci):
            with self.subTest(action=action.__name__):
                self.assertTrue(getattr(action, "plays_all_in_play", False))

    def test_wait_ci_translates_the_statuses(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        for status, expected in (("green", "ok"), ("none", "no_checks"), ("red", "red"), ("pending", "wait")):
            ctx.ports.code_host.ci = status
            with mock.patch("time.sleep"):
                self.assertEqual(actions.wait_ci(ctx).result, expected)

    def test_red_wait_ci_reports_the_failed_checks_to_the_developer(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.ci = "red"
        ctx.ports.code_host.failed = [{"name": "lint", "link": "https://ci/1", "log": "E501 line too long"}]
        self.assertEqual("red", actions.wait_ci(ctx).result)
        report = ctx.state.context["reports"]["wait_ci"]
        self.assertEqual("red", report["result"])
        for expected in ("CI is red on PR #7", "lint https://ci/1", "E501 line too long"):
            self.assertIn(expected, report["summary"])

    def test_wait_ci_without_a_check_passes_only_for_a_repo_declared_without_ci(self):
        for config, repo, expected in (({}, {}, "no_checks"), ({"ci": {"required": False}}, {}, "ok"),
                                      ({}, {"ci_required": False}, "ok"),
                                      ({"ci": {"required": False}}, {"ci_required": True}, "no_checks")):
            ctx = _ctx(config, context={"repos": {"app": {"pr": 7}}})
            ctx.repo.update(repo)
            ctx.ports.code_host.ci = "none"
            with mock.patch("time.sleep"):
                self.assertEqual(expected, actions.wait_ci(ctx).result)

    def test_wait_ci_returns_conflict_on_a_conflicting_pr_without_waiting(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.ci, ctx.ports.code_host.merge_state = "none", "conflicting"
        with mock.patch("time.sleep") as pause:
            self.assertEqual("conflict", actions.wait_ci(ctx).result)
        pause.assert_not_called()

    def test_wait_ci_waits_for_an_unknown_mergeability_only_if_the_ci_is_running(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.merge_state = "unknown"
        for status, expected in (("green", "unknown_mergeable"), ("pending", "wait"), ("red", "red")):
            ctx.ports.code_host.ci = status
            with mock.patch("time.sleep"):
                self.assertEqual(expected, actions.wait_ci(ctx).result)

    def test_wait_ci_concludes_without_ci_after_the_configured_grace_delay(self):
        ctx = _ctx({"ci": {"grace_seconds": 25, "required": False}}, context={"repos": {"app": {"pr": 7}}})
        ctx.ports.code_host.ci = "none"
        with mock.patch("time.sleep") as pause:
            self.assertEqual("ok", actions.wait_ci(ctx).result)
        self.assertEqual([10, 10, 5], [c.args[0] for c in pause.call_args_list])

    def test_wait_ci_does_not_open_the_merge_while_the_checks_of_a_new_pr_are_not_recorded(self):
        """#7: GitHub records the checks of a new PR a few seconds after it opens. Read too early, they are empty
        (`none`): wait_ci must not take this emptiness for "no CI" and let it merge."""
        ctx = _ctx(context={"repos": {"app": {"branch": "runwright/7-x"}}})
        host = ctx.ports.code_host
        reads = iter(["none", "pending"])  # empty at opening, then the checks appear
        host.ci_status = lambda project, pr: next(reads, "pending")
        actions.open_pull_request(ctx)
        with mock.patch("time.sleep"):
            outcome = actions.wait_ci(ctx)
        self.assertNotEqual("ok", outcome.result, "a repo whose checks register late is merged as if it had no CI")
        self.assertEqual("wait", outcome.result)

    def test_merge_does_not_remerge_an_already_merged_pr(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        actions.merge(ctx)
        actions.merge(ctx)
        self.assertEqual(ctx.ports.code_host.merged, [7])

    def test_late_merge_merges_the_base_then_pushes_before_merging(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "runwright/1-x", "worktree": "/wt"}}})
        calls = []

        def fake_run(args, cwd, **_):
            calls.append(args)
            if args[:2] == ["git", "symbolic-ref"]:
                return 0, "origin/trunk\n"
            return (1 if args[:2] == ["git", "merge-base"] else 0), ""

        with mock.patch.object(actions, "_run", fake_run):
            r = actions.merge(ctx)
        self.assertEqual("ok", r.result)
        self.assertEqual(["git", "merge", "--no-edit", "origin/trunk"], calls[3])
        self.assertEqual(["git", "push", "-u", "origin", "HEAD:refs/heads/runwright/1-x"], calls[4])
        self.assertEqual([7], ctx.ports.code_host.merged)

    def test_up_to_date_merge_does_not_merge_the_base(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "b", "worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "")) as run:
            actions.merge(ctx)
        self.assertNotIn("merge", [c.args[0][1] for c in run.call_args_list])
        self.assertEqual([7], ctx.ports.code_host.merged)

    def test_conflicting_merge_aborts_the_merge_and_returns_conflict(self):
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "b", "worktree": "/wt"}}})
        calls = []

        def fake_run(args, cwd, **_):
            calls.append(args)
            return (1, "CONFLICT") if args[:2] in (["git", "merge-base"], ["git", "merge"]) and "--abort" not in args else (0, "")

        with mock.patch.object(actions, "_run", fake_run):
            r = actions.merge(ctx)
        self.assertEqual("conflict", r.result)
        self.assertIn(["git", "merge", "--abort"], calls)
        self.assertEqual([], ctx.ports.code_host.merged)

    def test_a_repo_without_a_pr_says_how_to_get_out(self):
        """#110: a home that came into play after `publish` has no PR; the escalation says what to do."""
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt", "branch": "b"}}})
        for action in (actions.wait_ci, actions.merge):
            with self.subTest(action=action.__name__), self.assertRaises(ValueError) as refusal:
                action(ctx)
            self.assertEqual("app has no pull request: it joined the run after publish (a consulted role committed in "
                             "it); send the run back to proof", str(refusal.exception))

    def test_merge_refused_because_the_base_moved_updates_the_branch_and_returns_base_modified(self):
        """#79: pushing the base moves the head of the branch, so wait_ci waits for the CI on that one."""
        r, calls, ctx = self._merge_refused_base_modified(git_merge_code=0)
        self.assertEqual(("base_modified", {"pr": 7}), (r.result, r.data))
        self.assertIn(["git", "merge", "--no-edit", "origin/main"], calls)
        self.assertEqual([["git", "push", "-u", "origin", "HEAD:refs/heads/b"], ["git", "rev-parse", "HEAD"]], calls[-2:])
        self.assertEqual([], ctx.ports.code_host.merged)

    def test_merge_refused_because_the_base_moved_and_conflicting_returns_conflict(self):
        r, calls, _ = self._merge_refused_base_modified(git_merge_code=1)
        self.assertEqual("conflict", r.result)
        self.assertIn(["git", "merge", "--abort"], calls)

    def _merge_refused_base_modified(self, git_merge_code):
        """The branch is up to date before the merge; GitHub refuses it, and it is then behind."""
        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "b", "worktree": "/wt"}}})
        refusal = RuntimeError("GraphQL: Base branch was modified. Review and try the merge again. (mergePullRequest)")
        ctx.ports.code_host.merge = mock.Mock(side_effect=refusal)
        calls = []

        def fake_run(args, cwd, shell=False, timeout=0):
            calls.append(args)
            if args[1] == "merge-base":
                return (1 if ctx.ports.code_host.merge.called else 0), ""
            if args[1] == "symbolic-ref":
                return 0, "origin/main\n"
            return (git_merge_code if args[1:3] == ["merge", "--no-edit"] else 0), ""

        with mock.patch.object(actions, "_run", fake_run):
            return actions.merge(ctx), calls, ctx

    def _sync_base(self, behind, git_merge_code=0):
        ctx = _ctx(context={"repos": {"app": {"branch": "b", "worktree": "/wt"}}})
        calls = []

        def fake_run(args, cwd, shell=False, timeout=0):
            calls.append(args)
            if args[1] == "merge-base":
                return (1 if behind else 0), ""
            if args[1] == "symbolic-ref":
                return 0, "origin/main\n"
            return (git_merge_code if args[1:3] == ["merge", "--no-edit"] else 0), ""

        with mock.patch.object(actions, "_run", fake_run):
            return actions.sync_base(ctx), calls

    def test_sync_base_up_to_date_does_not_merge(self):
        r, calls = self._sync_base(behind=False)
        self.assertEqual("ok", r.result)
        self.assertNotIn(["git", "merge", "--no-edit", "origin/main"], calls)

    def test_sync_base_merges_a_behind_branch_without_pushing(self):
        r, calls = self._sync_base(behind=True)
        self.assertEqual("ok", r.result)
        self.assertIn(["git", "merge", "--no-edit", "origin/main"], calls)
        self.assertFalse([c for c in calls if c[1] == "push"])

    def test_sync_base_aborts_a_conflicting_merge_and_returns_conflict(self):
        r, calls = self._sync_base(behind=True, git_merge_code=1)
        self.assertEqual("conflict", r.result)
        self.assertIn(["git", "merge", "--abort"], calls)
        self.assertFalse([c for c in calls if c[1] == "push"])

    def test_merge_waits_for_github_to_compute_the_mergeability_before_merging(self):
        """#52: right after the CI's green light (or the push of a branch update), GitHub recomputes the mergeability
        and
        returns it `unknown`; `gh pr merge` then fails ("Pull Request is not mergeable") although the PR is clean.
        merge must read the mergeability again until it is known, then merge."""
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        host = ctx.ports.code_host
        reads = iter(["unknown", "unknown", "mergeable"])  # GitHub is still computing, then concludes
        host.mergeable = lambda project, pr: host.merge_state
        host.merge_state = next(reads)

        def merge_github(project, pr):
            if host.merge_state != "mergeable":
                raise RuntimeError("GraphQL: Pull Request is not mergeable (mergePullRequest)")
            host.merged.append(pr)

        def pause(_seconds):
            host.merge_state = next(reads, "mergeable")

        host.merge = merge_github
        with mock.patch("time.sleep", side_effect=pause):
            r = actions.merge(ctx)
        self.assertEqual("ok", r.result)
        self.assertEqual([7], host.merged)

    def test_merge_returns_conflict_when_github_concludes_to_a_conflict_at_merge_time(self):
        """#52: a PR GitHub declares `conflicting` at merge time follows the workflow's `conflict` route, not an
        exception (`action.error` escalation)."""
        ctx = _ctx(context={"repos": {"app": {"pr": 7}}})
        host = ctx.ports.code_host
        host.merge_state = "conflicting"

        def merge_github(project, pr):
            raise RuntimeError("GraphQL: Pull Request is not mergeable (mergePullRequest)")

        host.merge = merge_github
        with mock.patch("time.sleep"):
            r = actions.merge(ctx)
        self.assertEqual("conflict", r.result)

    def test_publish_issues_puts_the_spec_link_in_the_body(self):
        draft = {"key": "a", "title": "A", "body": "Do it", "size": "small", "spec": "features/wishlist.md"}
        ctx = _ctx(context={"drafts": [draft]})
        r = actions.publish_issues(ctx)
        body = ctx.ports.code_host.issues[r.data["published"]["a"]].body
        self.assertIn("Spec: https://github.com/acme/app/blob/main/features/wishlist.md", body)
        self.assertEqual({}, issue_block.read(body))
        self.assertEqual(ctx.state.context["published"], r.data["published"])

    def test_publish_issues_resolves_the_dependencies_and_sets_the_size(self):
        drafts = [
            {"key": "b", "title": "B", "blocked_by": ["a", 5], "size": "medium"},
            {"key": "a", "title": "A", "type": "Task", "size": "small"},
        ]
        ctx = _ctx(context={"drafts": drafts})
        r = actions.publish_issues(ctx)
        published = ctx.state.context["published"]
        self.assertEqual(r.result, "ok")
        self.assertLess(published["a"], published["b"])
        self.assertEqual(ctx.ports.code_host.issues[published["b"]].blocked_by, [published["a"], 5])
        self.assertIn((published["a"], "Runwright Size", "small"), ctx.ports.code_host.fields)

    def test_a_missions_shaping_publishes_sub_issues_of_the_mission_issue_and_a_replay_adds_nothing(self):
        drafts = [{"key": "a", "title": "A", "milestone": "v1"}, {"key": "b", "title": "B"}]
        ctx = _ctx(issue=None, context={"drafts": drafts}, mission="acme/app#9", missions={"acme/app#9": {"issue": 9}})
        host = ctx.ports.code_host
        actions.publish_issues(ctx)
        self.assertEqual([(9, 101), (9, 102)], host.sub_issued)
        self.assertEqual([("A", "v1"), ("B", None)], [(c["title"], c["milestone"]) for c in host.created_with])
        ctx.state.context["published"].clear()  # a replay: the issues are found by title, already sub-issues
        actions.publish_issues(ctx)
        self.assertEqual([(9, 101), (9, 102)], host.sub_issued)

    def test_a_replay_after_a_crash_before_the_link_still_links_the_issue(self):
        ctx = _ctx(issue=None, context={"drafts": [{"key": "a", "title": "A"}]}, mission="acme/app#9",
                   missions={"acme/app#9": {"issue": 9}})
        ctx.ports.code_host.issues[101] = _Issue(101, "A")  # created, never linked
        actions.publish_issues(ctx)
        self.assertEqual([(9, 101)], ctx.ports.code_host.sub_issued)

    def test_a_shaping_outside_a_mission_or_of_a_legacy_mission_links_nothing(self):
        for mission, missions in ((None, {}), ("acme/app:v1", {"acme/app:v1": {"milestone": "v1"}})):
            ctx = _ctx(issue=None, context={"drafts": [{"key": "a", "title": "A"}]}, mission=mission, missions=missions)
            actions.publish_issues(ctx)
            self.assertEqual([], ctx.ports.code_host.sub_issued)

    def _publish_in_a_mission(self, draft, existing=None):
        ctx = _ctx(issue=None, context={"drafts": [draft]}, mission="acme/app#9", missions={"acme/app#9": {"issue": 9}})
        if existing:
            ctx.ports.code_host.issues[existing.number] = existing
        actions.publish_issues(ctx)
        return ctx.ports.code_host

    def test_c1_the_status_is_written_after_the_size_and_the_mission_link(self):
        host = self._publish_in_a_mission({"key": "a", "title": "A", "size": "small"})
        self.assertEqual(["Runwright Size", "sub-issue", "Runwright Status"], host.writes)

    def test_c1_a_replay_on_an_issue_without_a_status_keeps_the_order(self):
        host = self._publish_in_a_mission({"key": "a", "title": "A", "size": "small"}, existing=_Issue(101, "A"))
        self.assertEqual(["Runwright Size", "sub-issue", "Runwright Status"], host.writes)

    def test_c1_an_issue_that_has_a_status_keeps_it(self):
        further = _Issue(101, "A", fields={"Runwright Status": "running"})
        host = self._publish_in_a_mission({"key": "a", "title": "A", "size": "small"}, existing=further)
        self.assertEqual(["Runwright Size", "sub-issue"], host.writes)

    def _published_state(self, config=None, context=None):
        ctx = _ctx(config=config, context={"drafts": [{"key": "a", "title": "A"}], **(context or {})})
        actions.publish_issues(ctx)
        return [value for _, name, value in ctx.ports.code_host.fields if name == "Runwright Status"]

    def test_publish_issues_sets_proposed_by_default(self):
        self.assertEqual(["proposed"], self._published_state())

    def test_publish_issues_sets_the_publish_as_value_of_the_config(self):
        self.assertEqual(["ready"], self._published_state(config={"queue": {"publish_as": "ready"}}))

    def test_publish_issues_prefers_publish_as_of_the_context_to_the_config(self):
        config = {"fields": {"status": "Legacy status"}, "queue": {"publish_as": "proposed"}}
        ctx = _ctx(config=config, context={"drafts": [{"key": "a", "title": "A"}], "publish_as": "ready"})
        actions.publish_issues(ctx)
        self.assertEqual([("Legacy status", "ready")], [(n, v) for _, n, v in ctx.ports.code_host.fields])

    def test_publish_issues_writes_the_repos_block_without_the_size(self):
        draft = {"key": "a", "title": "A", "body": "Do it", "size": "small", "repos": ["api", "web"]}
        ctx = _ctx(context={"drafts": [draft]})
        actions.publish_issues(ctx)
        body = ctx.ports.code_host.issues[ctx.state.context["published"]["a"]].body
        self.assertEqual({"repos": ["api", "web"]}, issue_block.read(body))
        self.assertTrue(body.startswith("Do it"))

    def test_open_pull_request_opens_in_the_github_repo_of_the_repo(self):
        ctx = _ctx(context={"repos": {"api": {"branch": "b"}}})
        ctx.repo = {"name": "api", "path": "/api", "project": "acme/api"}
        actions.open_pull_request(ctx)
        self.assertIn("Closes acme/app#42", ctx.ports.code_host.prs["b"].body)

    def test_replayed_publish_issues_creates_no_duplicate(self):
        ctx = _ctx(context={"drafts": [{"key": "a", "title": "A", "size": "small"}]})
        actions.publish_issues(ctx)
        ctx.state.context.pop("published")
        actions.publish_issues(ctx)
        self.assertEqual(len([i for i in ctx.ports.code_host.issues.values() if i.title == "A"]), 1)

    def test_publish_issues_refuses_a_cycle(self):
        drafts = [{"key": "a", "title": "A", "blocked_by": ["b"]}, {"key": "b", "title": "B", "blocked_by": ["a"]}]
        with self.assertRaises(ValueError):
            actions.publish_issues(_ctx(context={"drafts": drafts}))

    def test_comment_report_comments_the_last_report(self):
        reports = {"plan": {"result": "done", "summary": "old"}, "build": {"result": "done", "summary": "finished"}}
        ctx = _ctx(context={"reports": reports})
        actions.comment_report(ctx)
        self.assertEqual(len(ctx.ports.code_host.comments), 1)
        self.assertIn("finished", ctx.ports.code_host.comments[0][1])

    def test_comment_report_without_a_report_does_nothing(self):
        ctx = _ctx()
        self.assertEqual(actions.comment_report(ctx).result, "ok")
        self.assertEqual(ctx.ports.code_host.comments, [])

    def test_cleanup_removes_the_worktree_only_once(self):
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt"}}})
        actions.cleanup(ctx)
        actions.cleanup(ctx)
        self.assertEqual(ctx.ports.worktrees.removed, ["/wt"])

    def test_the_project_actions_are_added_to_the_registry(self):
        config = {"actions": {"lint": {"command": "make lint"}, "empty": {}}}
        reg = actions.registry(config)
        self.assertIn("lint", reg)
        self.assertNotIn("empty", reg)
        self.assertIn("worktree", reg)

    def test_a_project_action_translates_the_exit_code(self):
        lint = actions.project_actions({"actions": {"lint": {"command": "make lint"}}})["lint"]
        ctx = _ctx(context={"repos": {"app": {"worktree": "/wt"}}})
        with mock.patch.object(actions, "_run", return_value=(0, "")):
            self.assertEqual(lint(ctx).result, "ok")
        with mock.patch.object(actions, "_run", return_value=(2, "oops")):
            self.assertEqual(lint(ctx).result, "red")


def _choice(question: str, choice: str = "it shows 0 €", by: str = "product", **more) -> dict:
    return {"question": question, "choice": choice, "reason": "a person sees every account", "refused": "hide it",
            "spec": "issue", "by": by, **more}


class ListChoicesTest(unittest.TestCase):
    """@product-decides-by-trust-C4: one comment on the issue lists the choices, each with its true author."""

    def setUp(self):
        self.host, self.store = FakeCodeHost(), SqliteStore(":memory:")
        self.addCleanup(self.store.close)
        self.host.add_issue("acme/app", 42, "Accounts list")

    def chose(self, *listed: dict, run_id: str = "r1", kind: str = "answer") -> None:
        self.store.append(run_id, kind, "code", {"choices": list(listed)})

    def play(self, run_id: str = "r1", context: dict | None = None):
        state = SimpleNamespace(id=run_id, project="acme/app", issue=42, context={} if context is None else context)
        ctx = SimpleNamespace(state=state, ports=SimpleNamespace(code_host=self.host, store=self.store))
        self.assertEqual("ok", actions.ACTIONS["list_choices"](ctx).result)
        return state.context

    def comment(self) -> str:
        [posted] = self.host.issue_comments("acme/app", 42)
        return posted.body

    def bullets(self) -> list[str]:
        return [line for line in self.comment().splitlines() if line.startswith("- ")]

    def test_c4_two_choices_of_product_and_one_of_the_director_are_listed_in_one_comment(self):
        """@product-decides-by-trust-C4"""
        self.chose(_choice("Empty account?"), kind="worker_report")
        self.chose(_choice("Which order?", "by name"), _choice("Which word?", "account", by="director"))
        context = self.play()
        self.assertEqual(choices.MARK, self.comment().splitlines()[0])
        self.assertEqual("- **Empty account?** → it shows 0 €. Reason: a person sees every account. Refused: hide it. "
                         "Spec: issue. Decided by product. <!-- run:r1 -->", self.bullets()[0])
        self.assertEqual(3, len(self.bullets()))
        self.assertIn("Decided by the director.", self.bullets()[2])
        self.assertEqual({"product": 2, "director": 1}, context["choices"]["by"])
        self.assertEqual(self.host.issue_comments("acme/app", 42)[0].url, context["choices"]["url"])

    def test_c4_a_first_mate_and_a_captain_are_named(self):
        """@product-decides-by-trust-C4"""
        self.chose(_choice("A?", by="first-mate"), _choice("B?", by="captain"))
        self.play()
        self.assertIn("Decided by the first-mate.", self.bullets()[0])
        self.assertIn("Decided by the captain.", self.bullets()[1])

    def test_c4_a_later_run_adds_its_lines_to_the_same_comment(self):
        """@product-decides-by-trust-C4"""
        self.chose(_choice("Empty account?"))
        self.play()
        self.chose(_choice("Which order?"), run_id="r2")
        self.play("r2")
        self.assertEqual(["r1", "r2"], [line.split("run:")[1].split()[0] for line in self.bullets()])

    def test_c4_a_run_replaces_its_own_lines_in_place(self):
        """@product-decides-by-trust-C4"""
        self.chose(_choice("Empty account?"))
        self.play()
        self.chose(_choice("Other?"), run_id="r2")
        self.play("r2")
        self.chose(_choice("Which order?"))
        self.play()
        self.assertEqual(["Empty account?", "Which order?", "Other?"],
                         [line.split("**")[1] for line in self.bullets()])

    def test_c4_a_replay_writes_nothing_more_and_a_choice_journaled_twice_is_listed_once(self):
        """@product-decides-by-trust-C4"""
        self.chose(_choice("Empty account?"))
        self.chose(_choice("Empty account?"), kind="worker_report")
        self.play()
        written = len(self.host.calls)
        self.play()
        self.assertEqual(1, len(self.bullets()))
        self.assertNotIn(("edit_comment", "acme/app", 1), self.host.calls[written:])
        self.assertNotIn(("comment", "acme/app", 42), self.host.calls[written:])

    def test_c4_without_a_choice_there_is_no_comment_and_no_reason(self):
        """@product-decides-by-trust-C4"""
        context = self.play(context={"gate_reasons": {"merge": "stale"}})
        self.assertEqual([], self.host.issue_comments("acme/app", 42))
        self.assertEqual({"gate_reasons": {}}, context)

    def test_c4_a_text_on_several_lines_or_holding_a_mark_stays_one_line(self):
        """@product-decides-by-trust-C4"""
        self.chose(_choice("Empty\naccount?", "show 0\n\n- not <!-- run:r9 --> hide", by="director"))
        self.play()
        [bullet] = self.bullets()
        self.assertIn("**Empty account?** → show 0 - not &lt;!-- run:r9 --&gt; hide.", bullet)
        self.assertEqual(1, bullet.count("<!--"))

    def test_c2_the_gate_reason_names_each_irreversible_choice_the_director_did_not_make(self):
        """@product-decides-by-trust-C2, @architect-decides-by-trust-C2"""
        self.chose(_choice("Rebuild the table?", "yes", by="architect", irreversible="stored-data",
                           effect="the owner's note of every account"),
                   _choice("Empty account?"),
                   _choice("Mail them?", "yes", by="director", irreversible="sent-outside", effect="a mail"),
                   _choice("Drop the field?", "yes", irreversible="client-contract", effect="the installed app"))
        context = self.play()
        self.assertEqual(". Cannot be undone: Rebuild the table? → yes (stored user data: the owner's note of every "
                         "account); Drop the field? → yes (a program we cannot update: the installed app). "
                         f"Choices: {context['choices']['url']}", context["gate_reasons"]["merge"])
        self.assertIn("Cannot be undone: the owner's note of every account (stored user data).", self.bullets()[0])
        self.assertIn("Cannot be undone: a mail (something sent outside).", self.bullets()[2])

    def test_c2_a_choice_journaled_without_its_effect_names_the_choice_instead(self):
        """@architect-decides-by-trust-C2"""
        self.chose(_choice("Erase them?", "they are erased", irreversible="stored-data"))
        context = self.play()
        self.assertIn("Erase them? → they are erased (stored user data: they are erased)",
                      context["gate_reasons"]["merge"])
        self.assertIn("Cannot be undone: they are erased (stored user data).", self.bullets()[0])

    ERASE_NOTES = _choice("Keep the notes?", "they are erased", by="architect", irreversible="stored-data",
                          effect="the owner's note of every account")

    def test_c2_a_revised_plan_leaves_the_comment_and_the_reason_says_the_choice_was_dropped(self):
        """@architect-decides-by-trust-C2"""
        self.chose(self.ERASE_NOTES, kind="worker_report")
        self.play()
        self.chose(kind="worker_report")
        context = self.play(context={"choices": {"url": "stale"}})
        url = self.host.issue_comments("acme/app", 42)[0].url
        self.assertEqual([], self.bullets())
        self.assertNotIn("choices", context)
        self.assertEqual(f". Held for a choice since dropped: Keep the notes? → they are erased. Choices: {url}",
                         context["gate_reasons"]["merge"])

    def test_c2_a_choice_dropped_before_it_was_ever_listed_opens_no_comment(self):
        """@architect-decides-by-trust-C2"""
        self.chose(self.ERASE_NOTES, kind="worker_report")
        self.chose(kind="worker_report")
        context = self.play()
        self.assertEqual([], self.host.issue_comments("acme/app", 42))
        self.assertEqual(". Held for a choice since dropped: Keep the notes? → they are erased",
                         context["gate_reasons"]["merge"])

    FOUND = {"irreversible": "stored-data", "effect": "the owner's note of every account", "by": "reviewer"}

    def find(self, *holds: dict) -> None:
        self.store.append("r1", "worker_report", "review", {"holds": list(holds)})

    def test_c1_a_loss_found_without_any_choice_gives_the_reason_and_opens_no_comment(self):
        """@one-list-for-every-role-C1"""
        self.find(self.FOUND)
        context = self.play()
        self.assertEqual([], self.host.issue_comments("acme/app", 42))
        self.assertEqual(". Found by the reviewer: the owner's note of every account (stored user data)",
                         context["gate_reasons"]["merge"])

    def test_c1_the_comment_of_an_earlier_run_is_not_linked_for_a_found_loss(self):
        """@one-list-for-every-role-C1"""
        self.chose(_choice("Empty account?"), run_id="r0")
        self.play("r0")
        self.find(self.FOUND)
        self.assertNotIn("Choices:", self.play()["gate_reasons"]["merge"])

    def test_c3_a_dropped_hold_reads_like_a_dropped_choice(self):
        """@one-list-for-every-role-C3"""
        self.find(self.FOUND)
        self.play()
        self.find()
        self.assertIn("Held for a loss since dropped: the owner's note of every account",
                      self.play()["gate_reasons"]["merge"])

    AMEND_ADR = _choice("Amend the ADR?", "yes", by="architect")

    def test_c4_a_list_emptied_after_its_comment_leaves_the_gate_without_a_reason(self):
        """@architect-decides-by-trust-C4"""
        self.chose(self.AMEND_ADR, kind="worker_report")
        self.play()
        self.chose(kind="worker_report")
        context = self.play(context={"gate_reasons": {"merge": "stale"}, "choices": {"url": "stale"}})
        self.assertEqual([], self.bullets())
        self.assertEqual({"gate_reasons": {}}, context)

    def test_c4_a_list_emptied_before_any_comment_opens_none_and_gives_no_reason(self):
        """@architect-decides-by-trust-C4"""
        self.chose(self.AMEND_ADR, kind="worker_report")
        self.chose(kind="worker_report")
        context = self.play(context={"gate_reasons": {"merge": "stale"}})
        self.assertEqual([], self.host.issue_comments("acme/app", 42))
        self.assertEqual({"gate_reasons": {}}, context)

    def test_c2_without_one_the_gate_reason_gives_the_number_of_choices(self):
        """@product-decides-by-trust-C2"""
        self.chose(_choice("Empty account?"))
        context = self.play()
        self.assertEqual(f". 1 choice made in this run: {context['choices']['url']}", context["gate_reasons"]["merge"])
        self.chose(_choice("Which order?"))
        self.assertIn(". 2 choices made in this run: ", self.play()["gate_reasons"]["merge"])


if __name__ == "__main__":
    unittest.main()


def _git(cwd, *args):
    """Run git in `cwd` (a real local git, never a real remote) and return its output."""
    import subprocess
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class TestCapabilityLabelsAtPublish(unittest.TestCase):
    def setUp(self):
        self.worktree = tempfile.mkdtemp()
        folder = Path(self.worktree) / "specs" / "capabilities"
        folder.mkdir(parents=True)
        (folder / "sharing.md").write_text("x", encoding="utf-8")

    def publish(self, prefixes=("capability:",), worktree=True, existing=(), times=1):
        config = {"specs": {"dir": "specs"}, "backlog": {"label_prefixes": list(prefixes)}}
        ctx = _ctx(config=config, context={"drafts": [{"key": "a", "title": "A"}]})
        ctx.ports.code_host = _LabelHost()
        ctx.ports.code_host.repo_labels.extend(existing)
        if worktree:
            ctx.state.context["repos"] = {"app": {"worktree": self.worktree}}
        for _ in range(times):
            actions.publish_issues(ctx)
        return ctx.ports.code_host.created_labels

    def test_the_label_is_created_once_and_a_replay_creates_nothing(self):
        self.assertEqual(["capability:sharing"], self.publish(times=2))

    def test_an_existing_label_is_not_created_again(self):
        self.assertEqual([], self.publish(existing=["capability:sharing"]))

    def test_without_the_prefix_nothing_is_created(self):
        self.assertEqual([], self.publish(prefixes=("journey:",)))

    def test_without_a_worktree_nothing_is_created(self):
        self.assertEqual([], self.publish(worktree=False))


class TestMergeOfAConflictingPublishedBranch(unittest.TestCase):
    """#24: the PR of a run in conflict with main never recovers, the merge rebases and loses the resolution."""

    def setUp(self):
        import tempfile
        self.tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_folder.cleanup)
        root = self.tmp_folder.name
        self.origin, self.main, self.wt = f"{root}/origin.git", f"{root}/main", f"{root}/wt"
        _git(root, "init", "-q", "--bare", "-b", "main", self.origin)
        for file_path in (self.main, self.wt):
            _git(root, "clone", "-q", self.origin, file_path)
            _git(file_path, "config", "user.email", "t@t")
            _git(file_path, "config", "user.name", "t")
            _git(file_path, "config", "commit.gpgsign", "false")
        self._commit(self.main, "f.txt", "base\n", "base")
        _git(self.main, "push", "-q", "-u", "origin", "main")
        _git(self.wt, "fetch", "-q", "origin")
        _git(self.wt, "checkout", "-q", "-b", "runwright/12-x", "origin/main")

    def _commit(self, cwd, file, content, message):
        with open(f"{cwd}/{file}", "w") as f:
            f.write(content)
        _git(cwd, "add", file)
        _git(cwd, "commit", "-q", "-m", message)

    def test_merge_keeps_the_resolution_of_a_merge_of_main_when_main_moves_again(self):
        # The run's branch changes f.txt and is published (PR open).
        self._commit(self.wt, "f.txt", "branch\n", "feat: branch")
        _git(self.wt, "push", "-q", "-u", "origin", "runwright/12-x")
        # Main changes the same line: the PR is in conflict.
        self._commit(self.main, "f.txt", "main\n", "feat: main")
        _git(self.main, "push", "-q")
        # The developer, sent back to code, merges main into the branch and resolves; publish pushes as a fast-forward.
        _git(self.wt, "fetch", "-q", "origin")
        import subprocess
        subprocess.run(["git", "merge", "-q", "--no-edit", "origin/main"], cwd=self.wt, capture_output=True)  # conflict
        with open(f"{self.wt}/f.txt", "w") as f:
            f.write("main\nbranche\n")
        _git(self.wt, "add", "f.txt")
        _git(self.wt, "commit", "-q", "--no-edit")
        _git(self.wt, "push", "-q", "origin", "runwright/12-x")
        published_one = _git(self.wt, "rev-parse", "HEAD")
        # Another PR (or the release commit) lands on main before the merge action.
        self._commit(self.main, "other.txt", "other\n", "chore: release")
        _git(self.main, "push", "-q")

        ctx = _ctx(context={"repos": {"app": {"pr": 7, "branch": "runwright/12-x", "worktree": self.wt}}})
        r = actions.merge(ctx)

        self.assertEqual("ok", r.result, r.data.get("output", ""))
        self.assertEqual([7], ctx.ports.code_host.merged)
        remote = _git(self.wt, "rev-parse", "origin/runwright/12-x")
        _git(self.wt, "merge-base", "--is-ancestor", published_one, remote)  # the published branch is not rewritten
        _git(self.wt, "merge-base", "--is-ancestor", "origin/main", remote)  # and it is up to date with main
        self.assertEqual("main\nbranche\n", _git(self.wt, "show", f"{remote}:f.txt") + "\n")


class TestCleanupKeepsUnpushedCommits(unittest.TestCase):
    """#110: `cleanup` never removes a worktree with commits that are on no remote."""

    def setUp(self):
        import tempfile
        self.tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_folder.cleanup)
        root = self.tmp_folder.name
        self.origin, self.wt = f"{root}/origin.git", f"{root}/wt"
        _git(root, "init", "-q", "--bare", "-b", "main", self.origin)
        _git(root, "clone", "-q", self.origin, self.wt)
        for key, setting in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.wt, "config", key, setting)
        self._commit("base")
        _git(self.wt, "push", "-q", "-u", "origin", "main")
        _git(self.wt, "checkout", "-q", "-b", "runwright/12-x", "origin/main")
        self.ctx = _ctx(context={"repos": {"app": {"branch": "runwright/12-x", "worktree": self.wt}}})

    def _commit(self, content):
        with open(f"{self.wt}/f.txt", "w") as f:
            f.write(content)
        _git(self.wt, "add", "f.txt")
        _git(self.wt, "commit", "-q", "-m", content)
        return _git(self.wt, "rev-parse", "HEAD")

    def _refused(self, sha):
        r = actions.cleanup(self.ctx)
        self.assertEqual("red", r.result)
        self.assertEqual((self.wt, sha), (r.data["worktree"], r.data["unpushed"].strip()))
        self.assertEqual(f"worktree {self.wt} holds commits on no remote ({sha}): push or drop them, then retry",
                         r.data["reason"])
        self.assertEqual([], self.ctx.ports.worktrees.removed)
        self.assertEqual(self.wt, self.ctx.state.context["repos"]["app"]["worktree"], "a retry must check again")

    def _removed(self):
        self.assertEqual("ok", actions.cleanup(self.ctx).result)
        self.assertEqual([self.wt], self.ctx.ports.worktrees.removed)

    def test_a_commit_ahead_of_its_remote_is_refused(self):
        self._refused(self._commit("contract"))

    def test_a_worktree_without_a_commit_of_its_own_is_removed(self):
        self._removed()

    def test_a_branch_pushed_then_deleted_from_the_remote_is_removed(self):
        """After a squash merge, the remote branch disappears: its commits are on no remote any more."""
        self._commit("feat")
        self.assertEqual("ok", actions.push(self.ctx).result)
        _git(self.origin, "branch", "-q", "-D", "runwright/12-x")
        _git(self.wt, "fetch", "-q", "--prune", "origin")
        self._removed()

    def test_a_worktree_that_is_not_runwrights_is_kept_and_said_so_whatever_it_holds(self):
        """#255, director's decision of 2026-12-22: nothing is removed, so nothing can be lost."""
        self._commit("the director's own work")
        self.ctx.ports.worktrees.foreign.append(self.wt)

        done = actions.cleanup(self.ctx)

        self.assertEqual(("ok", {"removed": None, "kept": self.wt, "reason": "not one of Runwright's worktrees"}),
                         (done.result, done.data))
        self.assertEqual([], self.ctx.ports.worktrees.removed)
        self.assertNotIn("worktree", self.ctx.state.context["repos"]["app"])

    def test_a_worktree_another_live_run_uses_is_kept_with_its_unpushed_commits(self):
        """#255 C2: two launches of one issue at the same instant get the same worktree."""
        self._commit("the other run's work")
        context = {"repos": {"app": {"worktree": self.wt}}}
        self.ctx.ports.store.live = [{"id": id, "status": "running", "context": context} for id in ("r1", "r2")]

        done = actions.cleanup(self.ctx)

        self.assertEqual(("ok", {"removed": None, "kept": self.wt, "reason": "run r2 uses it"}),
                         (done.result, done.data))
        self.assertEqual([], self.ctx.ports.worktrees.removed)

    def test_a_commit_made_after_the_push_is_refused(self):
        self._commit("feat")
        actions.push(self.ctx)
        self._refused(self._commit("contract"))

    def test_a_refused_push_notes_nothing(self):
        self._commit("feat")
        _git(self.wt, "remote", "set-url", "origin", f"{self.tmp_folder.name}/absent.git")
        self.assertEqual("red", actions.push(self.ctx).result)
        self.assertNotIn("pushed", self.ctx.state.context["repos"]["app"])

    def test_a_git_error_is_refused(self):
        import shutil
        shutil.rmtree(f"{self.wt}/.git")
        r = actions.cleanup(self.ctx)
        self.assertEqual("red", r.result)
        self.assertIn("cannot check", r.data["reason"])
        self.assertEqual([], self.ctx.ports.worktrees.removed)

    def test_an_already_gone_folder_is_removed(self):
        import shutil
        shutil.rmtree(self.wt)
        self._removed()


class TestCleanupOfAWorktreeOtherRunsName(unittest.TestCase):
    """#255 C2: the runs of one issue share its branch's worktree; only a live one keeps it from `cleanup`."""

    def cleanup_beside(self, status):
        """`cleanup` of r1, while the database holds r1 and a run r2 of this status, both on the same worktree."""
        store = SqliteStore(":memory:")
        self.addCleanup(store.close)
        ctx = _ctx(context={"repos": {"app": {"worktree": "/gone/wt"}}})
        ctx.ports.store = store
        for run_id, its_status in (("r1", "running"), ("r2", status)):
            store.save_run(asdict(RunState(id=run_id, workflow="build", family="building", project="acme/app", issue=42,
                                           node="cleanup", status=its_status, context=ctx.state.context)))
        return actions.cleanup(ctx).data, ctx.ports.worktrees.removed

    def test_a_failed_or_parked_run_does_not_keep_it(self):
        for status in ("failed", "parked"):
            with self.subTest(status):
                self.assertEqual(({"removed": "/gone/wt"}, ["/gone/wt"]), self.cleanup_beside(status))

    def test_a_live_run_keeps_it(self):
        for status in ("running", "waiting", "escalated"):
            with self.subTest(status):
                self.assertEqual(({"removed": None, "kept": "/gone/wt", "reason": "run r2 uses it"}, []),
                                 self.cleanup_beside(status))


class TestTheWorktreeOfABranchThatHasOne(unittest.TestCase):
    """#255 C2, with git: the branch is never renamed."""

    def test_a_second_run_asking_for_the_branch_of_a_living_worktree_gets_that_worktree(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        _, clone = origin_and_clone(Path(folder.name))
        worktrees = GitWorktrees(Path(folder.name) / "worktrees")
        slots = []
        for _ in range(2):
            ctx = _ctx()
            ctx.repo, ctx.ports.worktrees = {"name": "app", "path": str(clone)}, worktrees
            self.assertEqual("ok", actions.worktree(ctx).result)
            slots.append(ctx.state.context["repos"]["app"])

        first, second = slots
        self.assertTrue(os.path.samefile(first["worktree"], second["worktree"]))
        self.assertEqual(first["branch"], second["branch"])
        self.assertEqual(first["branch"], _git(second["worktree"], "branch", "--show-current"))
        self.assertEqual(first["branch"], _git(clone, "branch", "--list", "chore/42-*", "--format=%(refname:short)"))


class TestPushOfASuffixedBranch(unittest.TestCase):
    """#29: relaunching an issue whose branch already existed; Orca suffixed the worktree's branch (`-3`), the slot kept
    the requested name, and `push` pushed the old local branch of that name instead of the validated HEAD."""

    def setUp(self):
        import tempfile
        self.tmp_folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_folder.cleanup)
        root = self.tmp_folder.name
        self.origin, self.wt = f"{root}/origin.git", f"{root}/wt"
        _git(root, "init", "-q", "--bare", "-b", "main", self.origin)
        _git(root, "clone", "-q", self.origin, self.wt)
        for key, setting in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.wt, "config", key, setting)
        self._commit("f.txt", "base\n", "base")
        _git(self.wt, "push", "-q", "-u", "origin", "main")
        # A first run published the branch (its PR is open): the local branch of that name exists.
        _git(self.wt, "checkout", "-q", "-b", "runwright/16-x")
        self._commit("f.txt", "old\n", "feat: first pass")
        _git(self.wt, "push", "-q", "-u", "origin", "runwright/16-x")
        self.old = _git(self.wt, "rev-parse", "HEAD")
        # The relaunch: the name is taken, the worktree is on `runwright/16-x-3`; the developer works there.
        _git(self.wt, "checkout", "-q", "-b", "runwright/16-x-3")
        self._commit("f.txt", "valid\n", "fix: review notes")
        self.validated = _git(self.wt, "rev-parse", "HEAD")

    def _commit(self, file, content, message):
        with open(f"{self.wt}/{file}", "w") as f:
            f.write(content)
        _git(self.wt, "add", file)
        _git(self.wt, "commit", "-q", "-m", message)

    def test_push_publishes_the_worktree_head_on_the_slot_branch(self):
        ctx = _ctx(context={"repos": {"app": {"branch": "runwright/16-x", "worktree": self.wt}}})

        r = actions.push(ctx)

        self.assertEqual("ok", r.result, r.data.get("output", ""))
        remote = _git(self.origin, "rev-parse", "refs/heads/runwright/16-x")
        self.assertNotEqual(self.old, remote, "push republished the old local branch of the same name")
        self.assertEqual(self.validated, remote)
