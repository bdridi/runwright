"""Tests of interactive shaping outside the engine: `runwright workspace` then `runwright publish`, with fakes."""

import unittest
from unittest import mock

from runwright import actions, publish, workspace
from runwright.adapters.fake_code_host import FakeCodeHost
from runwright.adapters.fake_mail import FakeMail
from runwright.adapters.fake_sessions import FakeSessions
from runwright.adapters.fake_worktrees import FakeWorktrees
from runwright.adapters.sqlite_store import SqliteStore
from runwright.engine import Ports

PROJECT = "acme/app"
DRAFTS = [{"key": "b", "title": "Pay", "body": "Pay.", "spec": "features/pay.md", "size": "small", "blocked_by": ["a"]},
          {"key": "a", "title": "Sign in", "body": "Sign in.", "spec": "features/sign-in.md", "size": "medium"}]


class _Git:
    """Replaces `actions._run`: notes the commands, and makes those it is given fail (once)."""

    def __init__(self):
        self.commands, self.failing, self.late = [], set(), False

    def __call__(self, args, cwd, **_):
        self.commands.append(args)
        if args[:2] in [list(f) for f in self.failing]:
            return 1, "boom"
        if args[:2] == ["git", "merge-base"]:
            return (1 if self.late else 0), ""  # behind the default branch, or up to date
        return 0, ""

    def count(self, *start):
        return sum(1 for command in self.commands if command[:len(start)] == list(start))


TRUST = {"default": "review", "full": {"*": "skip"}, "review": {"*": "park"}, "supervised": {"*": "ask"}}


class TestPublish(unittest.TestCase):
    def setUp(self):
        self.host, self.store = FakeCodeHost(), SqliteStore(":memory:")
        self.config = {"project": PROJECT, "project_dir": "/repo", "repos": [{"name": "app", "path": "/repo"}]}
        self.ports = Ports(self.host, mail := FakeMail(), FakeWorktrees(), FakeSessions(mail), self.store, self.config)
        self.addCleanup(self.store.close)
        self.git = _Git()
        patcher = mock.patch.object(actions, "_run", self.git)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _open(self, subject="Let users sign in"):
        return workspace.open_workspace(self.ports, self.config, subject)

    def test_workspace_registers_an_interactive_run_without_a_process(self):
        state = self._open()
        saved = self.store.runs(PROJECT, live_only=True)[0]
        self.assertEqual((saved["id"], saved["trust"], saved["status"]), (state.id, "interactive", "running"))
        self.assertIsNone(saved.get("pid"))
        self.assertRegex(state.context["repos"]["app"]["branch"], r"^shape/[0-9a-f]{4}-let-users-sign-in$")
        self.assertIn(state.context["repos"]["app"]["worktree"], self.ports.worktrees.worktrees)

    def test_workspace_refuses_without_a_project(self):
        with self.assertRaisesRegex(workspace.WorkspaceError, "no `project`"):
            workspace.open_workspace(self.ports, {**self.config, "project": ""}, "x")

    def test_happy_publish_chains_the_actions_and_ends_done(self):
        state = self._open()
        published = publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(set(published), {"a", "b"})
        self.assertEqual(self.store.load_run(state.id)["status"], "done")
        self.assertEqual(self.git.count("git", "push"), 1)
        self.assertEqual([c[0] for c in self.host.calls if c[0] in ("open_pull_request", "merge")],
                         ["open_pull_request", "merge"])
        self.assertEqual(self.ports.worktrees.worktrees, [])

    def test_c4_an_interactive_publish_closes_the_issues_its_drafts_answer(self):
        self.host.add_issue(PROJECT, 120, "Search", type="Idea")
        self.host.add_issue(PROJECT, 123, "Filters", type="Need")
        pile = [{**DRAFTS[0], "answers": [120]}, {**DRAFTS[1], "answers": [120, 123]}]
        publish.publish(self.ports, self.config, self._open().id, pile)
        self.assertEqual(["closed", "closed"], [self.host.get_issue(PROJECT, n).state for n in (120, 123)])
        self.assertEqual(2, sum(1 for project, n, body in self.host.comments if body.startswith("Shaped into")))

    def test_publish_of_a_space_opened_under_the_folder_name_keeps_its_key(self):
        state = self._open()  # space filed under "app"
        self.config["repos"] = [{"name": "renamed", "path": "/clones/app"}]  # "app": the folder name of the clone
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(list(self.store.load_run(state.id)["context"]["repos"]), ["app"])

    def test_publish_sets_publish_as_in_the_run_context(self):
        state = self._open()
        publish.publish(self.ports, self.config, state.id, DRAFTS, "ready")
        self.assertEqual(self.store.load_run(state.id)["context"]["publish_as"], "ready")

    def _publish_in(self, level, drafts=DRAFTS, director_present=True, state=None):
        state = state or self._open()
        self.config["trust"] = TRUST
        publish.publish(self.ports, self.config, state.id, drafts, "ready", level, director_present)
        return state

    def _trusts(self):
        return {issue.title: issue.fields.get("Runwright Trust") for issue in self.host.all_issues(PROJECT)}

    def _assert_nothing_published(self, state):
        self.assertEqual((0, [], "running"), (self.git.count("git", "push"), self.host.all_issues(PROJECT),
                                              self.store.load_run(state.id)["status"]))
        self.assertNotIn("open_pull_request", [call[0] for call in self.host.calls])

    def test_c2_a_draft_keeps_its_own_level_in_a_batch(self):
        self._publish_in("full", [DRAFTS[0], {**DRAFTS[1], "trust": "review"}])
        self.assertEqual({"Pay": "full", "Sign in": "review"}, self._trusts())

    def test_c2_the_drafts_given_are_not_modified(self):
        drafts = [dict(draft) for draft in DRAFTS]
        self._publish_in("full", drafts)
        self.assertEqual(DRAFTS, drafts)

    def test_c3_without_the_director_a_looser_level_publishes_nothing_and_says_why(self):
        state = self._open()
        with self.assertRaisesRegex(publish.PublishError,
                                    "draft 'b': trust 'full' is looser than .*'review'.*from their own session"):
            self._publish_in("full", director_present=False, state=state)
        self._assert_nothing_published(state)

    def test_c3_without_the_director_a_stricter_level_is_published(self):
        self._publish_in("supervised", director_present=False)
        self.assertEqual({"Pay": "supervised", "Sign in": "supervised"}, self._trusts())

    def test_c3_an_unknown_level_publishes_nothing(self):
        state = self._open()
        with self.assertRaisesRegex(publish.PublishError, "draft 'b': unknown trust level 'blind'"):
            self._publish_in("blind", state=state)
        self._assert_nothing_published(state)

    def test_c3_an_unknown_batch_level_is_refused_even_when_every_draft_has_its_own(self):
        state = self._open()
        with self.assertRaisesRegex(publish.PublishError, "--trust: unknown trust level 'blind'"):
            self._publish_in("blind", [{**draft, "trust": "review"} for draft in DRAFTS], state=state)
        self._assert_nothing_published(state)

    def test_c1_a_replay_keeps_the_level_of_the_batch(self):
        state = self._open()
        with mock.patch.object(self.host, "merge", side_effect=RuntimeError("not mergeable")):
            with self.assertRaises(publish.PublishError):
                self._publish_in("full", state=state)
        self._publish_in(None, state=state)
        self.assertEqual({"Pay": "full", "Sign in": "full"}, self._trusts())

    def test_c4_without_a_level_the_trust_is_never_written(self):
        self._publish_in(None)
        self.assertEqual({"Pay": None, "Sign in": None}, self._trusts())

    def test_publish_journals_like_a_run(self):
        state = self._open()
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        kinds = [e["kind"] for e in self.store.events(state.id)]
        for kind in ("run_started", "node_started", "action_done", "node_result", "run_finished"):
            self.assertIn(kind, kinds)
        done = [e["data"]["key"] for e in self.store.events(state.id, "action_done")]
        self.assertIn(f"{state.id}:publish_issues:1", done)

    def test_publish_resumes_after_a_failed_merge_without_pushing_or_reopening_the_pr(self):
        state = self._open()
        with mock.patch.object(self.host, "merge", side_effect=RuntimeError("not mergeable")):
            with self.assertRaisesRegex(publish.PublishError, "merge failed .*not mergeable.*runwright publish"):
                publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(self.store.load_run(state.id)["status"], "failed")
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(self.store.load_run(state.id)["status"], "done")
        self.assertEqual(self.git.count("git", "push"), 1)
        self.assertEqual(len([c for c in self.host.calls if c[0] == "open_pull_request"]), 1)
        self.assertEqual(len([c for c in self.host.calls if c[0] == "merge"]), 1)

    def test_a_publish_conflict_stops_with_the_reason(self):
        state = self._open()
        self.git.late, self.git.failing = True, {("git", "merge")}
        with self.assertRaisesRegex(publish.PublishError, "conflict"):
            publish.publish(self.ports, self.config, state.id, DRAFTS)
        self.assertEqual(self.store.load_run(state.id)["status"], "failed")

    def test_publish_refuses_a_run_that_is_not_interactive_or_already_finished(self):
        state = self._open()
        publish.publish(self.ports, self.config, state.id, DRAFTS)
        with self.assertRaisesRegex(publish.PublishError, "already done"):
            publish.publish(self.ports, self.config, state.id, DRAFTS)
        with self.assertRaisesRegex(publish.PublishError, "unknown run"):
            publish.publish(self.ports, self.config, "nope", DRAFTS)

    def test_two_parallel_workspaces_each_have_their_branch_and_worktree(self):
        first, second = self._open("Sign in"), self._open("Pay by card")
        paths = {s.context["repos"]["app"]["worktree"] for s in (first, second)}
        self.assertEqual(len(paths), 2)
        self.assertEqual(len(self.store.runs(PROJECT, live_only=True)), 2)
        publish.publish(self.ports, self.config, first.id, DRAFTS[1:])
        self.assertEqual(self.store.load_run(second.id)["status"], "running")
        self.assertEqual(len(self.ports.worktrees.worktrees), 1)


if __name__ == "__main__":
    unittest.main()
